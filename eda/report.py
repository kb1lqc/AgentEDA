"""Block requirements, their margins and a markdown report that ranks each margin's inputs by sensitivity.

    python -m eda.report <Block>     writes out/report/<Block>.md; one line per requirement, then PASS or FAIL

blocks/<Block>/requirements.toml holds [[req]] rows: id, statement, limit, unit and the engineer's `reviewed` mark,
plus `ambient = ["design:<min key>", "design:<max key>"]` on every requirement whose margin depends on the block's
operating ambient (the range lives once, in topology.toml [design], with its basis).
`limit` is a number in `unit`, a library row "<Value>:<key>.<min|typ|max>" (then `unit` is the row's SI unit and the
number lives only in the part), or "design:<key>", a value of the block's topology.toml [design] in SI. blocks/<Block>/analysis.py has one function per requirement, named req_<id> (id lower
case, "-" -> "_"), that returns the margin as a Param from eda.wca: min is the worst margin, >= 0 passes.
"""

import importlib.util
import sys
from pathlib import Path

from . import part
from .part import ROOT, read_toml
from .units import eng, to_si
from .wca import sensitivity, worst_corner


def _row_limit(text, root=ROOT):
    value, key = text.split(":", 1)
    key, field = key.rsplit(".", 1)
    p = part.load(value, root).param(key)
    return getattr(p, field), p.unit


def requirements(block_dir, root=ROOT):
    """[[req]] rows of a block, each with `limit_si` (float) and `unit_si` added."""
    out = []
    for r in read_toml(Path(block_dir) / "requirements.toml").get("req", []):
        if isinstance(r["limit"], str) and r["limit"].startswith("design:"):
            lim, unit = read_toml(Path(block_dir) / "topology.toml")["design"][r["limit"][7:]], r["unit"]
        elif isinstance(r["limit"], str):
            lim, unit = _row_limit(r["limit"], root)
        else:
            lim, unit = to_si(r["limit"], r["unit"])
        out.append({**r, "limit_si": lim, "unit_si": unit, "ambient_c": ambient(block_dir, r)})
    return out


def ambient(block_dir, r):
    """(min, max, [(key, value, basis)]) of a requirement's `ambient` field, a pair of [design] refs
    ["design:<min key>", "design:<max key>"] naming the block's operating ambient in degC; None without the field.
    ValueError when a ref does not name a [design] value."""
    refs = r.get("ambient")
    if refs is None:
        return None
    topo = read_toml(Path(block_dir) / "topology.toml")
    design, basis = topo.get("design", {}), topo.get("basis", {})
    if not (isinstance(refs, list) and len(refs) == 2 and all(isinstance(x, str) and x.startswith("design:")
                                                              for x in refs)):
        raise ValueError(f"{r.get('id')}: ambient must be [\"design:<min key>\", \"design:<max key>\"], not {refs!r}")
    out = []
    for ref in refs:
        key = ref[7:]
        if not isinstance(design.get(key), (int, float)):
            raise ValueError(f"{r.get('id')}: ambient {ref} names no numeric [design] value")
        out.append((key, float(design[key]), basis.get(key, "no basis recorded")))
    return out[0][1], out[1][1], out


def ambient_dependent(block_dir, keys=None, root=ROOT):
    """Ids of the requirements whose worst margin moves when the block's ambient moves: the analysis is run again on a
    scratch copy of the block with each ambient [design] value pushed 1 degC outward (min down, max up). keys: the
    [design] keys of the ambient, default those the requirements' `ambient` fields name, else ta_min_c and
    ta_max_c. This is how a requirement that silently depends on ambient is found (tests/test_ambient.py)."""
    import re
    import shutil
    import tempfile
    block_dir = Path(block_dir)
    if keys is None:
        keys = sorted({x[7:] for r in requirements(block_dir, root) for x in (r.get("ambient") or [])}) \
            or ["ta_min_c", "ta_max_c"]
    base = {r["id"]: (r["margin"].min, r["margin"].max) for r in evaluate(block_dir, root)}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / block_dir.name
        shutil.copytree(block_dir, d, ignore=shutil.ignore_patterns("__pycache__"))
        topo = d / "topology.toml"
        text = topo.read_text(encoding="utf-8")
        lo = {r.get("ambient", [None])[0] for r in requirements(block_dir, root) if r.get("ambient")}
        for k in keys:
            step = -1.0 if f"design:{k}" in lo or k.endswith("min_c") else 1.0
            text, n = re.subn(rf"^({re.escape(k)}\s*=\s*)(-?[\d.]+)", lambda m: f"{m[1]}{float(m[2]) + step}", text,
                              count=1, flags=re.M)
            if not n:
                raise ValueError(f"{block_dir.name}: no [design] {k} to move")
        topo.write_text(text, encoding="utf-8")
        moved = {r["id"]: (r["margin"].min, r["margin"].max) for r in evaluate(d, root)}
    return {rid for rid in base if base[rid] != moved[rid]}


def limit(block_dir, rid, root=ROOT):
    """The SI limit of one requirement: what analysis.py compares against."""
    return next(r["limit_si"] for r in requirements(block_dir, root) if r["id"] == rid)


def fn_name(rid):
    return "req_" + rid.lower().replace("-", "_")


def load_analysis(block_dir):
    """Import blocks/<Block>/analysis.py afresh (module-level library reads are recorded in eda.part.USED)."""
    block_dir = Path(block_dir)
    name = f"analysis_{block_dir.name}"
    spec = importlib.util.spec_from_file_location(name, block_dir / "analysis.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def evaluate(block_dir, root=ROOT):
    """One dict per requirement: the row, `margin` (Param), `inputs` ranked by sensitivity ([{name, ref, review, span,
    score}], score = span / |limit|, span alone for a zero limit; each input swung with the others at the worst corner,
    so a margin built on |error| still ranks the terms that make the error) and `reads` ({ref: review state} of every library row
    the block's analysis read)."""
    part.reset_used()
    mod = load_analysis(block_dir)
    results = []
    for r in requirements(block_dir, root):
        m = getattr(mod, fn_name(r["id"]))()
        spans = sensitivity(m.fn, at=worst_corner(m.fn, **m.inputs), **m.inputs)
        scale = abs(r["limit_si"]) or 1.0
        inputs = [{"name": k, "ref": getattr(m.inputs[k], "ref", None), "review": getattr(m.inputs[k], "review", None),
                   "span": s, "score": s / scale} for k, s in spans.items()]
        results.append({**r, "margin": m, "inputs": inputs})
    reads = dict(part.USED)
    for r in results:
        r["reads"] = reads
    return results


def show(r, x):
    """A value in the requirement's printed unit (a numeric limit's unit, else the library row's SI unit)."""
    if isinstance(r["limit"], str):
        return eng(x, r["unit_si"])
    return f"{x / to_si(1.0, r['unit'])[0]:.4g} {r['unit']}"


def _status(m):
    return "PASS" if m.min >= 0 else "FAIL"


def markdown(block, results):
    lines = [f"# {block}: requirements and margins", "",
             "Generated by `python -m eda.report`. Margin: the worst case over every min/max corner (eda.wca); "
             ">= 0 passes. Inputs are ranked by sensitivity: how far the margin moves when that one input goes from its "
             "min to its max with the others at the worst corner.", "",
             "| Requirement | Limit | Worst margin | Result | Reviewed |", "|---|---|---|---|---|"]
    for r in results:
        rev = part.mark_state(r.get("reviewed"), part.row_hash(r_row(r)))
        lines.append(f"| {r['id']}: {r['statement']} | {show(r, r['limit_si'])} | "
                     f"{show(r, r['margin'].min)} | {_status(r['margin'])} | {rev} |")
    for r in results:
        amb = r.get("ambient_c")
        lines += ["", f"## {r['id']}", "", r["statement"], ""]
        if amb:
            lines += [f"Ambient {amb[0]:g} to {amb[1]:g} degC ("
                      + "; ".join(f"{k}: {b}" for k, _, b in amb[2]) + ").", ""]
        lines += [f"Margin {show(r, r['margin'].min)} (worst) to {show(r, r['margin'].max)}.", "",
                  "| Input | Span of the margin | Library row | Review |", "|---|---|---|---|"]
        lines += [f"| {i['name']} | {show(r, i['span'])} | {i['ref'] or 'design value'} | "
                  f"{i['review'] or '-'} |" for i in r["inputs"]]
    reads = results[0]["reads"] if results else {}
    lines += ["", "## Library rows read", "", f"{len(reads)} rows; not reviewed: "
              + (", ".join(sorted(k for k, s in reads.items() if s != "reviewed")) or "none") + "."]
    return "\n".join(lines) + "\n"


def r_row(r):
    """The requirement row as written (without the computed keys), for its review hash."""
    return {k: v for k, v in r.items() if k not in ("limit_si", "unit_si", "ambient_c", "margin", "inputs", "reads")}


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or not (ROOT / "blocks" / args[0] / "analysis.py").exists():
        print(__doc__)
        return 2
    block = args[0]
    results = evaluate(ROOT / "blocks" / block)
    out = ROOT / "out" / "report" / f"{block}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown(block, results), encoding="utf-8")
    for r in results:
        print(f"  {_status(r['margin'])} {r['id']}: margin {show(r, r['margin'].min)}")
    fails = [r["id"] for r in results if r["margin"].min < 0]
    print(f"{'FAIL' if fails else 'PASS'}: {block} {len(results) - len(fails)} of {len(results)} requirements met; {out}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
