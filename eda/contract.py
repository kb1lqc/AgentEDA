"""Do connected blocks keep each other's assumptions? What one block promises at a port against what the next one was analyzed for.

    python -m eda.contract                    the library's blocks with each other, joined where their ports have the same name
    python -m eda.contract <board folder>     a board's blocks, joined by its nets (board.toml), every copy of a repeated block counted

blocks/<Block>/contract.toml says what the block `[[gives]]` and `[[needs]]` at a port: `port`, `what` (voltage, current, clock frequency, ...),
`unit`, and `low` / `high`, or `nominal` with `tol`, a fraction. Each value names a [design] key ("design:<key>"): no number is written here.
A promise with `up_to` holds while the blocks it feeds draw no more than that together, all of it taken as one step; the tightest promise that
covers them counts. `current` is added up over a net and all its copies. Each line starts with

    OK           the promise is inside what the other block was analyzed for
    EDGE         outside it, but inside the other block's own breaking point (eda.breakpoints): it still passes, and its analysis does not say so
    FAIL         past the breaking point, or more current than promised (exit 1)
    NOT STATED   a block does not say: a question for the engineer, never a guess
    SOURCE       nothing on the board gives it: what the outside has to stay within so that every block on the net is served
"""

import sys
from pathlib import Path

from . import breakpoints
from .part import ROOT, read_toml
from .units import eng

FIELDS = ("low", "high", "nominal", "tol", "up_to")


def read(block, root=ROOT):
    """(gives, needs) of a block with their values looked up: each entry gains `lo` and `hi` (None: not stated), `block` and the keys."""
    d = Path(root) / "blocks" / block
    f = d / "contract.toml"
    if not f.is_file():
        return [], []
    design = read_toml(d / "topology.toml")["design"]
    out = []
    for t in (read_toml(f).get(k, []) for k in ("gives", "needs")):
        rows = []
        for r in t:
            v = {}
            for k in FIELDS:
                if k in r:
                    if not str(r[k]).startswith("design:") or r[k][7:] not in design:
                        raise ValueError(f"{block}: contract.toml {r['port']} {r['what']}: {k} = {r[k]} names no [design] value")
                    v[k] = design[r[k][7:]]
            lo, hi = v.get("low"), v.get("high")
            if "nominal" in v:
                lo, hi = v["nominal"] * (1 - v.get("tol", 0.0)), v["nominal"] * (1 + v.get("tol", 0.0))
            rows.append(r | {"lo": lo, "hi": hi, "cap": v.get("up_to"), "values": v, "block": block})
        out.append(rows)
    return tuple(out)


def _inside(g, lo, hi):
    slack = 1e-9
    return (lo is None or g["lo"] is None or g["lo"] >= lo - abs(lo) * slack) and (hi is None or g["hi"] is None or g["hi"] <= hi + abs(hi) * slack)


def edges(n, root=ROOT):
    """(lo, hi) at which the needing block breaks, from its breakpoints.json; None on a side with no edge found."""
    data = breakpoints.load(Path(root) / "blocks" / n["block"])
    rows = {b["id"]: b for b in (data or {"assumptions": []})["assumptions"]}

    def edge(field, side):
        b = rows.get(str(n.get(field, ""))[7:])
        return b and ((b[side] or {}).get("edge", b["value"] * (breakpoints.RANGE if side == "above" else 1 / breakpoints.RANGE)))

    if "tol" in n:
        t = edge("tol", "above")
        return (None, None) if t is None else (n["values"]["nominal"] * (1 - t), n["values"]["nominal"] * (1 + t))
    return edge("low", "below"), edge("high", "above")


def span(lo, hi, unit):
    if lo is None and hi is None:
        return "not stated"
    return f"at most {eng(hi, unit)}" if lo is None else f"at least {eng(lo, unit)}" if hi is None else f"{eng(lo, unit)} to {eng(hi, unit)}"


def check(nets, root=ROOT):
    """[(status, net, what, text)] for {net: [(label, block, port, copies)]}."""
    out = []
    for net, ends in nets.items():
        gives, needs = [], []
        for label, block, port, copies in ends:
            g, n = read(block, root)
            gives += [r | {"label": label, "copies": copies} for r in g if r["port"] == port]
            needs += [r | {"label": label, "copies": copies} for r in n if r["port"] == port]
        load = [r for r in needs if r["what"] == "current"]
        silent = [r["label"] for r in load if r["hi"] is None]
        total = sum(r["hi"] * r["copies"] for r in load if r["hi"] is not None)
        if load:
            out += [("NOT STATED", net, "current", f"{x} does not say how much it draws") for x in silent]
            have = [g["hi"] for g in gives if g["what"] == "current" and g["hi"] is not None]
            stated = f"{eng(total, 'A')} for {', '.join(r['label'] + (f' x{r['copies']}' if r['copies'] > 1 else '') for r in load if r['hi'] is not None) or 'no block'}"
            if have:
                out.append(("OK" if total <= sum(have) else "FAIL", net, "current", f"{stated}, {eng(sum(have), 'A')} given" + (" (without the blocks that do not say)" if silent else "")))
            elif total:
                out.append(("SOURCE", net, "current", f"nothing here gives it: {stated}"))
        for what in dict.fromkeys(r["what"] for r in needs if r["what"] != "current"):
            want = [r for r in needs if r["what"] == what]
            have = [r for r in gives if r["what"] == what]
            if not have:
                lo, hi = [r["lo"] for r in want if r["lo"] is not None], [r["hi"] for r in want if r["hi"] is not None]
                lo, hi = max(lo, default=None), min(hi, default=None)
                empty = lo is not None and hi is not None and lo > hi
                out.append(("FAIL" if empty else "SOURCE", net, what, "no one source serves every block on this net" if empty else
                            f"the source must stay within {span(lo, hi, want[0]['unit'])}, for {', '.join(r['label'] for r in want)}"))
            for who in dict.fromkeys(g["label"] for g in have):
                tiers = sorted((g for g in have if g["label"] == who), key=lambda g: g["cap"] if g["cap"] is not None else float("inf"))
                covers = [g for g in tiers if g["cap"] is None or total <= g["cap"]]
                if not covers:
                    out.append(("FAIL", net, what, f"{who} promises nothing for a step of {eng(total, 'A')}: its last promise ends at {eng(tiers[-1]['cap'], 'A')}"))
                    continue
                for g in covers if silent else covers[:1]:  # an unknown load may be any of the steps
                    when = f" up to a {eng(g['cap'], 'A')} step" if g["cap"] is not None else ""
                    for n in want:
                        state = "OK"
                        text = f"{who} gives {span(g['lo'], g['hi'], g['unit'])}{when}; {n['label']} was analyzed for {span(n['lo'], n['hi'], n['unit'])}"
                        if n["lo"] is None and n["hi"] is None or g["lo"] is None and g["hi"] is None:
                            state = "NOT STATED"
                        elif not _inside(g, n["lo"], n["hi"]):
                            lo, hi = edges(n, root)
                            known = not (lo is None and hi is None)
                            state = "EDGE" if known and _inside(g, lo, hi) else "FAIL"
                            text += f" and breaks outside {span(lo, hi, n['unit'])}" if known else " and its breaking point is not worked out"
                            if g is not covers[0]:  # only the blocks that do not say could bring the load this far
                                state, text = "NOT STATED", f"above a {eng(covers[0]['cap'], 'A')} step, which only {', '.join(silent)} could cause: {text}"
                        out.append((state, net, what, text))
    return out


def library_nets(root=ROOT):
    """{port: every block with that port in its contract}, one copy each."""
    nets = {}
    for f in sorted((Path(root) / "blocks").glob("*/contract.toml")):
        g, n = read(f.parent.name, root)
        for port in dict.fromkeys(r["port"] for r in [*g, *n]):
            nets.setdefault(port, []).append((f.parent.name, f.parent.name, port, 1))
    return nets


def board_nets(folder, root=ROOT):
    """The same for a board: its nets, the name of each sheet, and how many copies share the net."""
    nets = {}
    for b in read_toml(Path(folder) / "board.toml")["block"]:
        lo, hi = b.get("repeat", (0, 0))
        g, n = read(b["name"], root)
        for port in dict.fromkeys(r["port"] for r in [*g, *n]):
            own = port in b.get("each", [])
            nets.setdefault(b.get("nets", {}).get(port, port), []).append((b["as"], b["name"], port, 1 if own else hi - lo + 1))
    return nets


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    if len(args) > 1 or (args and not (Path(args[0]) / "board.toml").is_file()):
        print(__doc__)
        return 2
    rows = check(board_nets(args[0], root) if args else library_nets(root), root)
    for r in rows:
        print(" | ".join(r))
    n = {s: sum(r[0] == s for r in rows) for s in ("FAIL", "EDGE", "NOT STATED")}
    print(f"{'FAIL' if n['FAIL'] else 'PASS'}: {len(rows)} lines, {n['FAIL']} fail, {n['EDGE']} at the edge, {n['NOT STATED']} not stated")
    return int(bool(n["FAIL"]))


if __name__ == "__main__":
    sys.exit(main())
