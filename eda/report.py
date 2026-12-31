"""Block requirements, their margins and a markdown report that ranks each margin's inputs by sensitivity.

    python -m eda.report <Block>     writes out/report/<Block>.md; one line per requirement, then PASS or FAIL
    python -m eda.report <Block> --design <key>=<value> ...
                                     what-if: the same margins with topology.toml [design] values replaced (TOML
                                     values: 48.0, [5.0, 85.0]) in a temporary copy of the block; writes nothing

The what-if run is how a block is tried on another board: the analysis reads [design] from its own folder, so the copy
is evaluated exactly as the block would be with those values. A key that is not in [design] is an error. A NOTE line names
each part number the changed values no longer describe; without --design such a disagreement (eda.roles) is a FAIL.

blocks/<Block>/requirements.toml holds [[req]] rows: id, statement, limit, unit and the engineer's `reviewed` mark.
`limit` is a number in `unit`, a library row "<Value>:<key>.<min|typ|max>" (then `unit` is the row's SI unit and the
number lives only in the part), or "design:<key>", a value of the block's topology.toml [design] in SI. blocks/<Block>/analysis.py has one function per requirement, named req_<id> (id lower
case, "-" -> "_"), that returns the margin as a Param from eda.wca: min is the worst margin, >= 0 passes.

A row without `kind` is a requirement: without it the block's user fails their need; the engineer reviews each one. A row with
`kind = "check"` holds a part within its own datasheet rating or a datasheet's design guidance; `kind = "spec"` is a specification,
what the finished design turns out to be, published for the user. Checks and specifications are computed, reported and gated exactly
like requirements (a FAIL stops the gates), but take no review mark: the rows they read are reviewed in their parts (docs/BLOCK_ANALYSIS.md).
"""

import importlib.util
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

from . import part, roles
from .part import ROOT, read_toml
from .units import eng, to_si
from .wca import sensitivity, worst_corner


def _row_limit(text, root=ROOT):
    value, key = text.split(":", 1)
    key, field = key.rsplit(".", 1)
    p = part.load(value, root).param(key)
    return getattr(p, field), p.unit


KINDS = ("requirement", "check", "spec")
WORDS = {"requirement": "requirements", "check": "checks", "spec": "specifications"}


def kind(r):
    """'requirement', 'check' or 'spec' of a [[req]] row (ValueError for any other kind)."""
    k = r.get("kind", "requirement")
    if k not in KINDS:
        raise ValueError(f"{r.get('id')}: kind {k!r} is not one of {', '.join(KINDS)}")
    return k


def is_check(r):
    """True for a row that takes no review mark: a check or a specification."""
    return kind(r) != "requirement"


def counts(results):
    """'4 of 5 requirements, 12 of 12 checks and 2 of 2 specifications met' for evaluated rows."""
    out = [f"{sum(r['margin'].min >= 0 for r in rows)} of {len(rows)} {WORDS[k]}"
           for k in KINDS if (rows := [r for r in results if kind(r) == k]) or k == "requirement"]
    return (", ".join(out[:-1]) + " and " + out[-1] if len(out) > 1 else out[0]) + " met"


def requirements(block_dir, root=ROOT, only=None):
    """[[req]] rows of a block (`only` one id, when given), each with `limit_si` (float) and `unit_si` added."""
    out = []
    for r in read_toml(Path(block_dir) / "requirements.toml").get("req", []):
        if only is not None and r["id"] != only:
            continue
        if isinstance(r["limit"], str) and r["limit"].startswith("design:"):
            lim, unit = read_toml(Path(block_dir) / "topology.toml")["design"][r["limit"][7:]], r["unit"]
        elif isinstance(r["limit"], str):
            lim, unit = _row_limit(r["limit"], root)
        else:
            lim, unit = to_si(r["limit"], r["unit"])
        out.append({**r, "limit_si": lim, "unit_si": unit})
    return out


def limit(block_dir, rid, root=ROOT):
    """The SI limit of one requirement: what analysis.py compares against."""
    return next(r["limit_si"] for r in requirements(block_dir, root, only=rid))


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


def markdown(block, results, wrong=()):
    lines = [f"# {block}: requirements and margins", "",
             "Generated by `python -m eda.report`. Margin: the worst case over every min/max corner (eda.wca); "
             ">= 0 passes. Inputs are ranked by sensitivity: how far the margin moves when that one input goes from its "
             "min to its max with the others at the worst corner.", "",
             *(["**These margins are not for the parts of the block:**", "", *(f"- {p}" for p in wrong), ""] if wrong else []),
             "| Requirement | Limit | Worst margin | Result | Reviewed |", "|---|---|---|---|---|"]
    for r in results:
        rev = f"{kind(r)}: no mark" if is_check(r) else part.mark_state(r.get("reviewed"), part.row_hash(r_row(r)))
        lines.append(f"| {r['id']}: {r['statement']} | {show(r, r['limit_si'])} | "
                     f"{show(r, r['margin'].min)} | {_status(r['margin'])} | {rev} |")
    for r in results:
        lines += ["", f"## {r['id']}", "", r["statement"], "",
                  f"Margin {show(r, r['margin'].min)} (worst) to {show(r, r['margin'].max)}.", "",
                  "| Input | Span of the margin | Library row | Review |", "|---|---|---|---|"]
        lines += [f"| {i['name']} | {show(r, i['span'])} | {i['ref'] or 'design value'} | "
                  f"{i['review'] or '-'} |" for i in r["inputs"]]
    reads = results[0]["reads"] if results else {}
    lines += ["", "## Library rows read", "", f"{len(reads)} rows; not reviewed: "
              + (", ".join(sorted(k for k, s in reads.items() if s != "reviewed")) or "none") + "."]
    return "\n".join(lines) + "\n"


def r_row(r):
    """The requirement row as written (without the computed keys), for its review hash."""
    return {k: v for k, v in r.items() if k not in ("limit_si", "unit_si", "margin", "inputs", "reads")}


def with_design(text, changes):
    """topology.toml text with [design] values replaced: {key: TOML value text}. KeyError for a key not in [design],
    ValueError for a value that is not TOML."""
    start = re.search(r"(?m)^\[design\]\s*$", text)
    if not start:
        raise KeyError("topology.toml has no [design] table")
    nxt = re.search(r"(?m)^\[", text[start.end():])
    end = start.end() + nxt.start() if nxt else len(text)
    body = text[start.end():end]
    for key, value in changes.items():
        try:
            tomllib.loads(f"x = {value}")
        except tomllib.TOMLDecodeError:
            raise ValueError(f"{key}: {value} is not a TOML value") from None
        body, n = re.subn(rf"(?m)^{re.escape(key)}\s*=.*$", lambda m: f"{key} = {value}", body, count=1)
        if not n:
            raise KeyError(f"{key} is not in topology.toml [design]")
    return text[:start.end()] + body + text[end:]


def what_if(block_dir, changes, root=ROOT):
    """evaluate() on a temporary copy of the block whose [design] has `changes` applied."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / Path(block_dir).name
        shutil.copytree(block_dir, copy, ignore=shutil.ignore_patterns("__pycache__"))
        topo = copy / "topology.toml"
        topo.write_text(with_design(topo.read_text(), changes))
        return evaluate(copy, root)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args or not (ROOT / "blocks" / args[0] / "analysis.py").exists() or \
            (len(args) > 1 and (args[1] != "--design" or len(args) < 3 or any("=" not in a for a in args[2:]))):
        print(__doc__)
        return 2
    block = args[0]
    if len(args) > 1:
        changes = dict(a.split("=", 1) for a in args[2:])
        try:
            results = what_if(ROOT / "blocks" / block, changes)
        except (KeyError, ValueError) as e:
            print(f"FAIL: {e.args[0]}")
            return 1
        for r in results:
            print(f"  {_status(r['margin'])} {r['id']}{f' ({kind(r)})' if is_check(r) else ''}: margin {show(r, r['margin'].min)}")
        fails = [r["id"] for r in results if r["margin"].min < 0]
        for p in roles.check(ROOT / "blocks" / block, changes={k: tomllib.loads(f"x = {v}")["x"] for k, v in changes.items()})[1]:
            print(f"  NOTE {p}")
        what = ", ".join(f"{k} = {v}" for k, v in changes.items())
        print(f"{'FAIL' if fails else 'PASS'}: {block} what-if ({what}): {counts(results)}; nothing written")
        return 1 if fails else 0
    results = evaluate(ROOT / "blocks" / block)
    wrong = roles.check(ROOT / "blocks" / block)[1]
    out = ROOT / "out" / "report" / f"{block}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown(block, results, wrong), encoding="utf-8")
    for r in results:
        print(f"  {_status(r['margin'])} {r['id']}{f' ({kind(r)})' if is_check(r) else ''}: margin {show(r, r['margin'].min)}")
    fails = [r["id"] for r in results if r["margin"].min < 0]
    for p in wrong:
        print(f"  FAIL parts: {p}")
    print(f"{'FAIL' if fails or wrong else 'PASS'}: {block} {counts(results)}"
          + (f", but the margins are not for the parts of the block ({len(wrong)} problems)" if wrong else "") + f"; {out}")
    return 1 if fails or wrong else 0


if __name__ == "__main__":
    sys.exit(main())
