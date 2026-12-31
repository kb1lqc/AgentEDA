"""Where a block breaks: for every number nobody guarantees, how far off it may be before a requirement fails, and which fails first.

A margin answers "does it pass if my assumptions are right?". This asks the other way round: the script finds the value at which the
design fails, and the engineer judges whether the real world can get there. That needs no guess of the value itself.

    python -m eda.breakpoints <Block>          works them out (only when something they rest on changed), writes breakpoints.json and
                                               BREAKPOINTS.md, and prints the questions that are open
    python -m eda.breakpoints judge <Block> <about> <below|above> <holds|measure> --edge <edge> --why "<text>" --who <login>
                                               the engineer's answer: `holds`, the real value cannot pass the edge; `measure`, nobody
                                               knows, so it becomes a test on the first board
    python -m eda.breakpoints measured <Block> <about> <below|above> <value> --how "<text>" --who <login>
                                               what the test gave, in SI: from then on it is compared with the edge
    python -m eda.breakpoints --check          every block's file is current and no measurement contradicts its block (a gate)

What counts as an assumption is found by script, never listed by hand:
  - a [design] number whose [basis] says ASSUMPTION or ESTIMATE;
  - a datasheet row the analysis reads that prints a typical value and no limit: the maker guarantees nothing. The rows of one graph
    move together. A nominal value whose tolerance is a row of its own, and the size of a converter's step, are no assumption.
A number contract.toml names (eda.contract) is worked out too, but asks nothing.

Each is moved alone, from a RANGE-th to RANGE times its value, with everything else at its worst corner as always. The edge is the last value
that still passes. One that fails nothing in that range needs no attention, and the page says so. One whose edge is nearer than a factor of NEAR is a
question; the others are listed. `together` moves them all at once, each in its bad direction, by one common factor.

An answer is about the world and not about the design, so it outlives a design change: it is reopened only when the edge has moved past
the one that was judged. eda.lc will not release a block with a question open. The search samples the range (SAMPLES) and assumes no
narrow failure hides between two samples.
"""

import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import part, report
from .coverage import family
from .part import ROOT, read_toml
from .units import eng

RANGE, NEAR, SAMPLES, STEPS = 5.0, 2.0, (1.25, 2.0, 5.0), 7
SIDES = ("below", "above")
UNSURE = re.compile(r"\b(ASSUMPTION|ESTIMATE)\b")
UNITS = {"v": "V", "a": "A", "c": "degC", "hz": "Hz", "ohm": "ohm", "f": "F", "s": "s"}
OPEN = ("question", "reopened", "to measure", "BROKEN")  # what keeps a block from release


# ---------------------------------------------------------------- the block at other values

def margins(block_dir, design=None, scale=None, only=None, root=ROOT):
    """{requirement: worst margin, or the text of what stops its analysis} with [design] values replaced and
    typical rows scaled."""
    block_dir = Path(block_dir)
    part.reset_used()
    part.SCALE.clear()
    part.SCALE.update(scale or {})
    out = {}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            d = block_dir
            if design:
                d = Path(tmp) / block_dir.name
                shutil.copytree(block_dir, d, ignore=shutil.ignore_patterns("__pycache__", "figures", "*.kicad_sch", "*.md"))
                (d / "topology.toml").write_text(report.with_design((d / "topology.toml").read_text(encoding="utf-8"), design), encoding="utf-8")
            rows = [r["id"] for r in read_toml(d / "requirements.toml").get("req", []) if only is None or r["id"] in only]
            try:
                mod = report.load_analysis(d)
            except Exception as e:  # the block's own code, at values it was not written for: no result is no pass
                return {r: _why(e) for r in rows}
            for r in rows:
                try:
                    out[r] = getattr(mod, report.fn_name(r))().min
                except Exception as e:  # the block's own code, at values it was not written for: no result is no pass
                    out[r] = _why(e)
    finally:
        part.SCALE.clear()
    return out


def _why(e):
    return f"the analysis stops: {e}" if isinstance(e, (ValueError, AssertionError)) and str(e) else "the analysis gives no result there"


def failed(m):
    return [k for k, v in m.items() if isinstance(v, str) or not v >= 0]


# ---------------------------------------------------------------- what is assumed

def _nominal(ref, refs):
    owner, key = ref.rsplit(":", 1)
    key = key.rsplit(".", 1)[-1]
    return key in ("capacitance", "f_nom") or key.startswith("lsb_") or \
        any(r.split("[")[0].split(":")[0] == owner.split("[")[0] and re.split(r"[:.]", r)[-1] == f"{key}_tol" for r in refs)


def _numbers(v):
    return [v] if isinstance(v, float) and v else v if isinstance(v, list) and v and all(isinstance(x, float) for x in v) else None


def assumptions(block_dir, typical, used):
    """[{id, kind, what, value, unit, keys}] of a block; `typical` and `used` are part.TYPICAL and part.USED after a run."""
    topo = read_toml(Path(block_dir) / "topology.toml")
    basis, out = topo.get("basis", {}), []
    linked = interface_keys(block_dir)
    for key, v in topo.get("design", {}).items():
        unsure = bool(UNSURE.search(basis.get(key, "")))
        if not (unsure or key in linked) or isinstance(v, (bool, str)) or not (v if isinstance(v, list) else [v])[0]:
            continue
        v = float(v) if not isinstance(v, list) else [float(x) for x in v]
        if _numbers(v):
            out.append({"id": key, "kind": "design" if unsure else "interface", "what": basis.get(key, ""), "value": v,
                        "unit": UNITS.get(key.rsplit("_", 1)[-1], ""), "keys": [key]})
    groups = {}
    for ref, p in sorted(typical.items()):
        if not _nominal(ref, used):
            owner, key = ref.rsplit(":", 1)
            head, dot, tail = key.rpartition(".")
            groups.setdefault(f"{owner}:{head}{dot}{family(tail)}_*" if p.curve else ref, []).append((ref, p))
    for name, rows in groups.items():
        ref, p = rows[0]
        one = len(rows) == 1
        out.append({"id": ref if one else name, "kind": "typical", "what": f"{p.name or ref.rsplit(':', 1)[1]} ({p.cite or 'no cite'})",
                    "value": (p.typ_spread or p.typ) if one else None, "unit": p.unit if one else "", "keys": [r for r, _ in rows]})
    return out


def interface_keys(block_dir):
    f = Path(block_dir) / "contract.toml"
    t = read_toml(f) if f.is_file() else {}
    return {v[7:] for r in [*t.get("gives", []), *t.get("needs", [])] for v in r.values() if isinstance(v, str) and v.startswith("design:")}


def moved(b, k):
    """The (design, scale) of one assumption at `k` times its value."""
    if b["kind"] == "typical":
        return {}, {ref: k for ref in b["keys"]}
    v = b["value"]
    return {b["keys"][0]: repr([x * k for x in v] if isinstance(v, list) else v * k)}, {}


# ---------------------------------------------------------------- the search

def search(job):
    """(id, side, factor of the last passing value or None, {requirement: why}) for one assumption in one direction."""
    block_dir, b, side, known, base, root = job
    sign = 1 if side == "above" else -1

    def fails(k, only):
        d, s = moved(b, k ** sign)
        m = margins(block_dir, d, s, only, root)
        return {r: m[r] if isinstance(m[r], str) else None for r in failed(m) if r not in known}, m

    bad, m = fails(SAMPLES[-1], None)
    depends = [r for r, v in m.items() if v != base[r] and r not in known]
    if not depends:
        return b["id"], side, None, {}, False
    lo, hi = 1.0, None
    for k in SAMPLES[:-1]:
        now, _ = fails(k, depends)
        if now:
            hi, bad = k, now
            break
        lo = k
    if hi is None:
        if not bad:
            return b["id"], side, None, {}, True
        hi = SAMPLES[-1]
    for _ in range(STEPS):
        mid = (lo * hi) ** 0.5
        now, _ = fails(mid, list(bad))
        lo, hi, bad = (lo, mid, now) if now else (mid, hi, bad)
    return b["id"], side, lo ** sign, bad, True


def together(job):
    """(common factor the assumptions with an edge may all be off by at once, what fails beyond it)."""
    block_dir, items, known, root = job  # items: [(assumption, sign, factor of its own edge)]
    if not items:
        return None, {}
    lo, hi, bad = 1.0, min(k for *_, k in items), {}

    def fails(k):
        design, scale = {}, {}
        for b, sign, _ in items:
            d, s = moved(b, k ** sign)
            design |= d
            scale |= s
        m = margins(block_dir, design, scale, None, root)
        return {r: m[r] if isinstance(m[r], str) else None for r in failed(m) if r not in known}

    hi *= 1.02
    bad = fails(hi)
    for _ in range(STEPS):
        mid = (lo * hi) ** 0.5
        now = fails(mid)
        lo, hi, bad = (lo, mid, now) if now else (mid, hi, bad)
    return lo, bad


def _round(x):
    return [float(f"{v:.4g}") for v in x] if isinstance(x, list) else float(f"{x:.4g}")


def compute(block_dir, root=ROOT, workers=None):
    """The content of breakpoints.json."""
    block_dir = Path(block_dir)
    base = margins(block_dir, root=root)
    typical, used = dict(part.TYPICAL), dict(part.USED)
    known, found = failed(base), assumptions(block_dir, typical, used)
    jobs = [(block_dir, b, side, known, base, root) for b in found for side in SIDES]
    with ProcessPoolExecutor(workers or min(4, os.cpu_count() or 1)) as pool:
        edges = {(i, side): (k, bad, dep) for i, side, k, bad, dep in pool.map(search, jobs)}
        items = []
        for b in found:
            near = [(max(k, 1 / k), 1 if side == "above" else -1) for side in SIDES if (k := edges[b["id"], side][0])]
            if near and b["kind"] != "interface":
                f, sign = min(near)
                items.append((b, sign, f))
        all_, bad_all = pool.submit(together, (block_dir, items, known, root)).result()
    out = []
    for b in found:
        row = {k: b[k] for k in ("id", "kind", "what", "unit")} | {"value": None if b["value"] is None else _round(b["value"]), "rows": len(b["keys"])}
        for side in SIDES:
            k, bad, _ = edges[b["id"], side]
            row[side] = k and {"factor": _round(k), "edge": None if b["value"] is None else _round([v * k for v in b["value"]] if isinstance(b["value"], list) else b["value"] * k),
                               "fails": sorted(bad), "why": sorted({w for w in bad.values() if w})}
        row["matters"] = any(edges[b["id"], s][2] for s in SIDES)
        out.append(row)
    return {"inputs": inputs_hash(block_dir), "rows": {r: row_value_hash(r, root) for r in sorted(used)}, "assumptions": out,
            "together": {"factor": all_ and _round(all_), "fails": sorted(bad_all), "count": len(items)}}


# ---------------------------------------------------------------- is it current

def inputs_hash(block_dir):
    """What of the block the result rests on: its analysis, design values, their basis, and each requirement's limit."""
    d = Path(block_dir)
    topo = read_toml(d / "topology.toml")
    blob = {"analysis": hashlib.sha256((d / "analysis.py").read_bytes()).hexdigest(), "design": topo.get("design", {}), "basis": topo.get("basis", {}),
            "req": [[r["id"], r["limit"], r["unit"]] for r in read_toml(d / "requirements.toml").get("req", [])], "linked": sorted(interface_keys(d)),
            "method": [RANGE, SAMPLES, STEPS]}
    return hashlib.sha256(json.dumps(blob, sort_keys=True).encode()).hexdigest()[:16]


NUMBER_FIELDS = ("min", "typ", "max", "unit", "tol_pct", "sym", "typ_pm", "min_ref", "max_ref", "typ_ref", "curve", "name", "cite")


def row_value_hash(ref, root=ROOT):
    """Hash of the numbers of one library row an analysis read, and of its part's calc.py: a note or a mark changes nothing here."""
    owner, key = ref.rsplit(":", 1)
    name, _, sel = owner.partition("[")
    folder = part.find(name, root)[0]
    if sel:
        lines = [ln for f in ("catalog.csv", "simsurfing.csv") if (folder / f).is_file()
                 for ln in (folder / f).read_text(encoding="utf-8").splitlines() if sel.rstrip("]") in ln]
        blob = "\n".join(lines)
    else:
        if key.startswith("variant."):
            v, k = key[8:].rsplit(".", 1)
            t = part.variants_of(folder).get(v, {}).get("param", {}).get(k, {})
        else:
            t = read_toml(folder / "component.toml").get("param", {}).get(key, {})
        blob = json.dumps({k: t[k] for k in NUMBER_FIELDS if k in t}, sort_keys=True)
    calc = folder / "calc.py"
    return hashlib.sha256((blob + (part.file_hash(calc) if calc.is_file() else "")).encode()).hexdigest()[:12]


def stale(block_dir, root=ROOT):
    """Why breakpoints.json is not what the block gives now, or None."""
    f = Path(block_dir) / "breakpoints.json"
    if not f.is_file():
        return "never worked out"
    data = json.loads(f.read_text(encoding="utf-8"))
    if data["inputs"] != inputs_hash(block_dir):
        return "the block changed since"
    for ref, h in data["rows"].items():
        try:
            same = row_value_hash(ref, root) == h
        except FileNotFoundError:
            same = False
        if not same:
            return f"{ref} changed since"
    return None


# ---------------------------------------------------------------- the engineer's answers

def answers(block_dir):
    f = Path(block_dir) / "judgement.toml"
    return {(a["about"], a["side"]): a for a in (read_toml(f).get("judged", []) if f.is_file() else [])}


def _passes(factor, edge_factor, side):
    """True when `factor` is on the passing side of an edge, both as multiples of the assumed value."""
    return factor <= edge_factor * 1.01 if side == "above" else factor >= edge_factor / 1.01


def edge_of(b, side):
    """The edge of an assumption as one number: the value, or the factor where several numbers move together."""
    e = b[side]
    return e["edge"] if isinstance(e["edge"], float) else e["factor"]


def state(b, side, said):
    """'question', 'reopened', 'to measure', 'BROKEN', 'holds', 'measured', 'far' (no question) of one edge, or None without an edge."""
    if not b[side]:
        return None
    a, edge = said.get((b["id"], side)), edge_of(b, side)
    if a and a["verdict"] == "measured":
        return "measured" if _passes(a["value"], edge, side) else "BROKEN"
    if a:  # judged at a["edge"]: still true while the design has not come nearer than that
        if not _passes(a["edge"], edge, side):
            return "reopened"
        return "holds" if a["verdict"] == "holds" else "to measure"
    f = b[side]["factor"]
    return "question" if b["kind"] != "interface" and max(f, 1 / f) < NEAR else "far"


def load(block_dir):
    f = Path(block_dir) / "breakpoints.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def states(block_dir):
    """[(assumption, side, state)] of every edge, nearest first."""
    data, said = load(block_dir), answers(block_dir)
    rows = [(b, s, state(b, s, said)) for b in (data or {"assumptions": []})["assumptions"] for s in SIDES if b[s]]
    return sorted(rows, key=lambda r: max(r[0][r[1]]["factor"], 1 / r[0][r[1]]["factor"]))


def release_problems(block_dir, root=ROOT):
    """What eda.lc holds against a release."""
    why = stale(block_dir, root)
    return [f"breaking points: {why}"] if why else \
        [f"{b['id']} {s} {show(b, edge_of(b, s))}: {st}" for b, s, st in states(block_dir) if st in OPEN]


def show(b, x):
    if b["value"] is None or isinstance(b["value"], list):
        return f"{x:.3g} times the assumed values"
    return eng(x, b["unit"]) if b["unit"] else f"{x:.4g}"


def assumed(b):
    return f"{b['rows']} values of one graph" if b["value"] is None else \
        ", ".join(f"{v:.4g}" for v in b["value"]) if isinstance(b["value"], list) else show(b, b["value"])


def ask(b, side):
    """The question, in the only form the engineer has to answer."""
    e = b[side]
    word = "lower" if side == "below" else "higher"
    return (f"{b['id']}: can it really be {word} than {show(b, edge_of(b, side))}? Then {', '.join(e['fails'])} fail{'s' if len(e['fails']) == 1 else ''}. "
            f"The analysis takes {assumed(b)}: {b['what']}")


def record(block_dir, about, side, entry):
    """Write one answer into judgement.toml in place of an earlier one."""
    f, all_ = Path(block_dir) / "judgement.toml", answers(block_dir)
    all_[about, side] = {"about": about, "side": side} | entry
    out = [f"# The engineer's answers to the breaking points of {Path(block_dir).name} (python -m eda.breakpoints). Written only on their word.",
           "# An answer is about the real value, so it holds until the design's edge moves past the one judged here."]
    for a in all_.values():
        out += ["", "[[judged]]", *(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in a.items())]
    f.write_text("\n".join(out) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- the page

def _cell(t):
    return t.replace("|", "/").replace("\n", " ")


def page(block_dir):
    """The text of BREAKPOINTS.md."""
    d = Path(block_dir)
    data, said, rows = load(d), answers(d), states(d)
    rows = [r for r in rows if r[0]["kind"] != "interface"]
    idle = [b for b in data["assumptions"] if b["kind"] != "interface" and not any(b[s] for s in SIDES)]
    t, n_q = data["together"], sum(st in OPEN for *_, st in rows)
    out = ["<!-- Generated by python -m eda.breakpoints: never edit it. The engineer's answers are in judgement.toml. -->",
           f"# {d.name}: Breaking Points", "",
           "Nobody guarantees the numbers on this page: they are assumptions, estimates, or datasheet values printed as typical only. The [analysis](ANALYSIS.md) needs them all the same. "
           "For each, a script moved the number until a requirement failed. So the question is never \"is the assumed value right?\", only \"can the real one get past the edge?\".", "",
           f"**{len(rows)} edges, {n_q} open.** {len(idle)} more assumptions fail nothing anywhere from a fifth to five times their value.", ""]
    if t["factor"]:
        out += [f"**All at once:** if every assumption below were off in its bad direction by the same factor, the block would pass up to {t['factor']:.3g} times. "
                f"Beyond that {', '.join(f'`{r}`' for r in t['fails'])} fail{'s' if len(t['fails']) == 1 else ''} first.", ""]
    out += ["## Edges, Nearest First", "", "| Assumption | Taken as | Passes down to / up to | Fails beyond | Answer |", "|---|---|---|---|---|"]
    for b, s, st in rows:
        a, e = said.get((b["id"], s)), b[s]
        answer = {"question": "**open question**", "far": "not asked: more than a factor of two away"}.get(st, st)
        if a:
            answer = f"{'**' + st + '**' if st in OPEN else st}: {a.get('why') or a.get('how')} ({a['who']}, {a['date']}" + (f", {show(b, a['value'])})" if "value" in a else ")")
        why = f" ({'; '.join(e['why'])})" if e["why"] else ""
        out.append(f"| `{b['id']}`: {_cell(b['what'])} | {assumed(b)} | {'down' if s == 'below' else 'up'} to {show(b, edge_of(b, s))} | "
                   f"{', '.join(f'`{r}`' for r in e['fails'])}{_cell(why)} | {_cell(answer)} |")
    tests = [(b, s) for b, s, st in rows if st == "to measure"]
    if tests:
        out += ["", "## To Measure on the First Board", "", *(f"- `{b['id']}`: at {'least' if s == 'below' else 'most'} {show(b, edge_of(b, s))}, or {', '.join(b[s]['fails'])} fails." for b, s in tests)]
    if idle:
        out += ["", "## No Attention Needed", "", "Nothing fails while each of these stays between a fifth and five times its value.", "",
                *(f"- `{b['id']}`: {assumed(b)}" for b in idle)]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- commands

def problems(block_dir, root=ROOT):
    d = Path(block_dir)
    if why := stale(d, root):
        return [f"{d.name}: breaking points: {why}: run python -m eda.breakpoints {d.name}"]
    out = [f"{d.name}: {b['id']} was measured past its edge ({s} {show(b, edge_of(b, s))}): {', '.join(b[s]['fails'])} fails with the real value"
           for b, s, st in states(d) if st == "BROKEN"]
    known = {(b["id"], s) for b in load(d)["assumptions"] for s in SIDES}
    out += [f"{d.name}: judgement.toml answers {a} ({s}), which is no assumption of the block any more" for a, s in answers(d) if (a, s) not in known]
    f = d / "BREAKPOINTS.md"
    if not f.is_file() or f.read_text(encoding="utf-8") != page(d):
        out.append(f"{d.name}: BREAKPOINTS.md is not current: run python -m eda.breakpoints {d.name}")
    return out


def check(root=ROOT):
    """(blocks, problems)."""
    dirs = [f.parent for f in sorted((Path(root) / "blocks").glob("*/analysis.py"))]
    return len(dirs), [p for d in dirs for p in problems(d, root)]


def update(block_dir, root=ROOT):
    """Bring breakpoints.json and BREAKPOINTS.md up to date; True when the edges were worked out again."""
    d = Path(block_dir)
    again = bool(stale(d, root))
    if again:
        (d / "breakpoints.json").write_text(json.dumps(compute(d, root), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (d / "BREAKPOINTS.md").write_text(page(d), encoding="utf-8")
    return again


def _option(args, name):
    return args[args.index(name) + 1] if name in args[:-1] else None


def answer(args, root):
    """judge and measured: (exit code, line)."""
    kind, block, about, side, what = args[:5]
    d = Path(root) / "blocks" / block
    who, text = _option(args, "--who"), _option(args, "--why" if kind == "judge" else "--how")
    data = load(d)
    b = next((x for x in (data or {"assumptions": []})["assumptions"] if x["id"] == about), None)
    if why := stale(d, root):
        return 1, f"FAIL: {why}: run eda.breakpoints {block} and show the new edge first"
    if b is None or side not in SIDES or not b[side]:
        return 1, f"FAIL: {block} has no edge {side} for {about}"
    if not who or not text or len(text.split()) < 3:
        return 1, "FAIL: give --who and the engineer's reason in their words"
    entry = {"who": who, "date": datetime.date.today().isoformat()}
    if kind == "judge":
        edge = _option(args, "--edge")
        if what not in ("holds", "measure"):
            return 1, "FAIL: the answer is holds or measure"
        if edge is None or abs(float(edge) / edge_of(b, side) - 1) > 0.001:
            return 1, f"FAIL: --edge {edge} is not the edge now, {edge_of(b, side):.4g}: show it to the engineer again"
        entry = {"edge": edge_of(b, side), "verdict": what, "why": text} | entry
    else:
        entry = {"edge": edge_of(b, side), "verdict": "measured", "value": float(what), "how": text} | entry
    record(d, about, side, entry)
    (d / "BREAKPOINTS.md").write_text(page(d), encoding="utf-8")
    now = state(b, side, answers(d))
    return int(now == "BROKEN"), f"{'FAIL' if now == 'BROKEN' else 'PASS'}: {block} {about} {side} {show(b, edge_of(b, side))}: {now}"


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    if args == ["--check"]:
        n, bad = check(root)
        print("\n".join([*bad, f"{'FAIL' if bad else 'PASS'}: breaking points of {n} blocks, {len(bad)} problems"]))
        return int(bool(bad))
    if len(args) > 5 and args[0] in ("judge", "measured"):
        code, line = answer(args, root)
        print(line)
        return code
    d = Path(root) / "blocks" / args[0] if len(args) == 1 else None
    if d is None or not (d / "analysis.py").is_file():
        print(__doc__)
        return 2
    again = update(d, root)
    rows = states(d)
    for b, s, st in rows:
        if st in OPEN:
            print(f"{st} | {b['id']} | {s} | edge {edge_of(b, s):.4g} | {ask(b, s)}")
    n = sum(st in OPEN for *_, st in rows)
    print(f"{d.name}: {'worked out' if again else 'current'}; {sum(b['kind'] != 'interface' for b in load(d)['assumptions'])} assumptions, {sum(b['kind'] != 'interface' for b, *_ in rows)} edges, {n} open for the engineer; wrote BREAKPOINTS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
