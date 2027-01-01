"""What each need costs and what you get for free: a block's worst-case safe region, as a page the engineer moves in.

A margin table says that one design meets one set of needs. This asks the questions an engineer trades with: how far can each need go before
something gives way, what gives way first, and which part pays for what. Every answer is a run of the block's own worst-case analysis.

    python -m eda.trade <Block>                  works it all out and writes out/trade/<Block>/trade.json, trade.md and trade.html
    python -m eda.trade <Block> --quick          the tables only, without the map (trade.md)

A need is a [design] number whose [basis] says "Parameter": the engineer may set it for another board. A choice is a count of parts (an integer
[design] value n_...), or a key that trade.toml of the block lists with the values to try. trade.toml also gives the names the page shows, of keys and of requirements:

    [names]
    vin_hi_v = "Highest input voltage"
    IOUT = "More current than the regulator is rated for"
    [choices]
    cbus_f = [0.0002, 0.0004, 0.0006]

Nothing here is a decision or a review mark, and no file of the block is written: the result is not committed, and is as old as the last run.
On the map each point of the grid is one full analysis; between points the page draws straight lines, so an edge there is good to about one cell.
"""

import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

from . import breakpoints, report
from .part import ROOT, read_toml
from .units import eng

GRID, FAR, EASY = 11, 3.0, 0.5  # grid points per axis; how far a need is pushed; how far the map shows the easy side
LOW = re.compile(r"_(lo|min)(_|$)")
TEMPLATE = Path(__file__).with_name("trade.html")


def design(block_dir):
    t, f = read_toml(Path(block_dir) / "topology.toml"), Path(block_dir) / "trade.toml"
    return t["design"], t.get("basis", {}), read_toml(f) if f.is_file() else {}


def needs(block_dir):
    """[{key, name, value, unit, side}]: side is the direction that asks more of the block."""
    d, basis, extra = design(block_dir)
    return [axis(k, v, extra, "need") for k, v in d.items() if re.search(r"\bParameter\b", basis.get(k, "")) and isinstance(v, float) and v > 0]


def axis(key, value, extra, kind):
    return {"key": key, "name": extra.get("names", {}).get(key, key), "value": value, "unit": breakpoints.UNITS.get(key.rsplit("_", 1)[-1], ""),
            "side": "below" if kind == "assumption" or LOW.search(key) else "above", "kind": kind}


def assumed(block_dir):
    """The [design] assumptions whose edge eda.breakpoints found, as axes: what the block rests on belongs on the same map."""
    f, (d, _, extra) = Path(block_dir) / "breakpoints.json", design(block_dir)
    rows = json.loads(f.read_text(encoding="utf-8"))["assumptions"] if f.is_file() else []
    out = []
    for r in rows:
        near = [(max(r[s]["factor"], 1 / r[s]["factor"]), s) for s in breakpoints.SIDES if r[s]] if r["kind"] == "design" else []
        if near and min(near)[0] < breakpoints.NEAR and isinstance(d.get(r["id"]), float):
            out.append(axis(r["id"], d[r["id"]], extra, "assumption") | {"side": min(near)[1]})
    return out


def choices(block_dir):
    """[{key, name, value, tries}]: counts of parts, one more and down to one, and what trade.toml lists."""
    d, basis, extra = design(block_dir)
    out = [(k, v, [n for n in range(max(1, v - 2), v + 2)]) for k, v in d.items() if k.startswith("n_") and type(v) is int and v > 1
           and not re.search(r"\bParameter\b", basis.get(k, ""))]
    out += [(k, d[k], sorted({*tries, d[k]})) for k, tries in extra.get("choices", {}).items()]
    seen = {k: {"key": k, "name": extra.get("names", {}).get(k, k), "value": v, "tries": t} for k, v, t in out}
    return list(seen.values())


def _edge(job):
    """(factor of the last passing value or None, [what fails], pushed as far as) of one axis with `base` design changes in place, `spare` rows left out."""
    block_dir, a, base, spare, root = job
    sign = -1 if a["side"] == "below" else 1

    def fails(k):
        m = breakpoints.margins(block_dir, base | {a["key"]: repr(a["value"] * k ** sign)}, None, None, root)
        return [r for r in breakpoints.failed(m) if r not in spare]

    if bad := fails(1.0):
        return {"factor": 0.0, "fails": sorted(bad)}
    lo, hi, bad = 1.0, None, []
    for k in (1.1, 1.25, 1.5, 2.0, FAR):
        if bad := fails(k):
            hi = k
            break
        lo = k
    if hi is None:
        return {"factor": None, "fails": []}
    for _ in range(6):
        mid = (lo * hi) ** 0.5
        now = fails(mid)
        lo, hi, bad = (lo, mid, now) if now else (mid, hi, bad)
    return {"factor": lo ** sign, "fails": sorted(bad)}


def _point(job):
    block_dir, change, order, root = job
    m = breakpoints.margins(block_dir, change, None, None, root)
    return [None if isinstance(m[r], str) else float(f"{m[r]:.4g}") for r in order]


def span(a, edge):
    """The values of an axis on the map: from the easy side past the edge."""
    sign = -1 if a["side"] == "below" else 1
    k = edge["factor"] or None
    far = min(FAR, max(k ** sign * 1.2, 1.15)) if k else 1.5
    lo, hi = sorted((a["value"] * (EASY if sign > 0 else 1 / EASY), a["value"] * far ** sign))
    if a["value"] == 0:
        lo, hi = 0.0, 1.0
    return [lo + (hi - lo) * i / (GRID - 1) for i in range(GRID)]


def compute(block, quick=False, root=ROOT, workers=None):
    d = Path(root) / "blocks" / block
    kinds = {r["id"]: report.kind(r) for r in report.requirements(d, root)}
    says = {r["id"]: r["statement"] for r in report.requirements(d, root)}
    names = design(d)[2].get("names", {})
    axes, picks = needs(d) + assumed(d), choices(d)
    base = breakpoints.margins(d, root=root)
    out = {"block": block, "axes": axes, "choices": picks, "rows": [{"id": i, "name": names.get(i, i), "kind": kinds[i], "says": says[i]} for i in kinds], "fails": breakpoints.failed(base)}
    cases = [{}] + [{p["key"]: repr(v)} for p in picks for v in p["tries"] if v != p["value"]]
    order = list(kinds)
    with ProcessPoolExecutor(workers or min(4, os.cpu_count() or 1)) as pool:
        points = list(pool.map(_point, [(d, c, order, root) for c in cases]))
        out["cases"] = [{"change": {k: json.loads(v) for k, v in c.items()}, "fails": [i for i, m in zip(order, p) if m is None or m < 0],
                         "judged": not c or p != points[0]} for c, p in zip(cases, points)]
        for c in out["cases"]:  # a check or specification given up with this change does not hide what fails next; a requirement does
            c["spare"] = [i for i in c["fails"] if kinds[i] != "requirement"]
        live = [n for n, c in enumerate(out["cases"]) if c["judged"]]
        found = list(pool.map(_edge, [(d, a, cases[n], out["cases"][n]["spare"], root) for n in live for a in axes]))
        for i, n in enumerate(live):
            out["cases"][n]["edges"] = found[i * len(axes):(i + 1) * len(axes)]
        if not quick:
            for a, e in zip(axes, out["cases"][0]["edges"]):
                a["at"] = span(a, e)
            first = out["cases"][0]["edges"]  # a change that moves no edge gets no map of its own: it would show the same picture
            shown = [n for n in live if out["cases"][n]["fails"] == out["cases"][n]["spare"] and (n == 0 or out["cases"][n]["edges"] != first)]
            out["maps"] = [{"case": n, "x": x, "y": y} for n in shown for x, y in combinations(range(len(axes)), 2)]
            got = list(pool.map(_point, [(d, cases[m["case"]] | {axes[m["x"]]["key"]: repr(vx), axes[m["y"]]["key"]: repr(vy)}, order, root)
                                         for m in out["maps"] for vy in axes[m["y"]]["at"] for vx in axes[m["x"]]["at"]], chunksize=GRID))
            for n, m in enumerate(out["maps"]):
                m["margins"] = got[n * GRID * GRID:(n + 1) * GRID * GRID]
    return out


# ---------------------------------------------------------------- what is printed

def value(a, k):
    return eng(a["value"] * k, a["unit"]) if a["unit"] else f"{a['value'] * k:.3g}"


def reach(a, e):
    """One need's edge in words."""
    if e["factor"] == 0:
        return "not met"
    word = "down to" if a["side"] == "below" else "up to"
    return f"{word} {value(a, e['factor'])}, then {', '.join(e['fails'])}" if e["factor"] else f"past {value(a, 1 / FAR if a['side'] == 'below' else FAR)}"


def label(t, c):
    if not c["change"]:
        return "as designed"
    k, v = next(iter(c["change"].items()))
    p = next(p for p in t["choices"] if p["key"] == k)
    return f"{p['name']}: {eng(v, breakpoints.UNITS.get(k.rsplit('_', 1)[-1], '')) if isinstance(v, float) else v} (now {eng(p['value'], breakpoints.UNITS.get(k.rsplit('_', 1)[-1], '')) if isinstance(v, float) else p['value']})"


def markdown(t):
    kinds, base = {r["id"]: r["kind"] for r in t["rows"]}, t["cases"][0]
    out = [f"# {t['block']}: what each need costs", "", "From the block's worst-case analysis (`eda.trade`). Every need is moved alone; everything else stays at its worst.", "",
           "| Need or assumption | Now | Goes |", "|---|---|---|"]
    out += [f"| {a['name']}{' (assumed)' if a['kind'] == 'assumption' else ''} | {value(a, 1)} | {reach(a, e)} |" for a, e in zip(t["axes"], base["edges"])]
    out += ["", "## What each part pays for", "", "| Change | Gives way at today's needs | What moves |", "|---|---|---|"]
    for c in t["cases"][1:]:
        if not c["judged"]:
            out.append(f"| {label(t, c)} | **not judged**: no result of the analysis depends on this count | |")
            continue
        gone = [f"{i} ({kinds[i]})" for i in c["fails"] if i not in base["fails"]]
        if c["fails"] != c["spare"]:
            out.append(f"| {label(t, c)} | **{', '.join(gone)}** | does not meet the requirements |")
            continue
        moves = [f"{a['name']}: {reach(a, now)} (was {reach(a, was)})" for a, now, was in zip(t["axes"], c["edges"], base["edges"])
                 if abs((now["factor"] or 99) / (was["factor"] or 99) - 1) > 0.02]
        out.append(f"| {label(t, c)} | {', '.join(gone) or 'nothing'} | {'; '.join(moves) or 'nothing'} |")
    return "\n".join(out) + "\n\nWhere a change gives up a check or specification, \"What moves\" leaves that one out.\n"


def _tied(axes, m):
    """How much the two needs of a map take from each other: grid points that fail although neither need is past its edge alone."""
    ok = [all(v is not None and v >= 0 for v in p) for p in m["margins"]]
    near = [min(range(GRID), key=lambda i: abs(axes[k]["at"][i] - axes[k]["value"])) for k in (m["x"], m["y"])]
    return sum(not ok[j * GRID + i] and ok[near[1] * GRID + i] and ok[j * GRID + near[0]] for j in range(GRID) for i in range(GRID))


def page(t):
    """The map as one HTML file: only the rows that fail somewhere on it, and a start on the two needs with the nearest edges."""
    ids, base = [r["id"] for r in t["rows"]], t["cases"][0]
    keep = [i for i in range(len(ids)) if any(p[i] is None or p[i] < 0 for m in t["maps"] for p in m["margins"])
            or any(ids[i] in [*c["fails"], *(f for e in c.get("edges", []) for f in e["fails"])] for c in t["cases"])]
    start = max((m for m in t["maps"] if m["case"] == 0), key=lambda m: _tied(t["axes"], m), default={"x": 0, "y": 1})
    data = {"axes": t["axes"], "rows": [t["rows"][i] for i in keep], "cases": t["cases"], "labels": ["As designed", *(label(t, c) for c in t["cases"][1:])],
            "shown": sorted({m["case"] for m in t["maps"]}), "start": [start["x"], start["y"]],
            "flat": [label(t, c) for i, c in enumerate(t["cases"]) if c["judged"] and c["fails"] == c["spare"] and not any(m["case"] == i for m in t["maps"])],
            "never": [label(t, c) for c in t["cases"] if c["fails"] != c["spare"]],
            "maps": [m | {"margins": [[p[i] for i in keep] for p in m["margins"]]} for m in t["maps"]]}
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    return TEMPLATE.read_text(encoding="utf-8").replace("{{block}}", t["block"]).replace("/*DATA*/null", text)


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    quick = "--quick" in args
    args = [a for a in args if a != "--quick"]
    if len(args) != 1 or not (Path(root) / "blocks" / args[0] / "analysis.py").is_file():
        print(__doc__)
        return 2
    t = compute(args[0], quick, root)
    if len(t["axes"]) < 2 and not quick:
        print(f"FAIL: fewer than two [basis] texts of {args[0]} say Parameter, so there is no map to draw")
        return 1
    out = Path(root) / "out" / "trade" / args[0]
    out.mkdir(parents=True, exist_ok=True)
    (out / "trade.json").write_text(json.dumps(t, indent=1), encoding="utf-8")
    (out / "trade.md").write_text(markdown(t), encoding="utf-8")
    if not quick:
        (out / "trade.html").write_text(page(t), encoding="utf-8")
    print(markdown(t))
    print(f"PASS: {args[0]}: {len(t['axes'])} needs and assumptions, {len(t['cases']) - 1} changes tried"
          + ("" if quick else f", {len(t['maps'])} maps of {GRID} by {GRID} runs") + f"; wrote {out.relative_to(root)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
