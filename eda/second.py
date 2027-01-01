"""A second analysis of a block, written from scratch by an agent that never saw the first, and compared by script.

A test proves that the code still gives yesterday's answer; a review reads the first author's equations and tends to accept them. Neither finds a
wrong model. Two analyses made apart from the same requirements and datasheets do: where they differ, one of them is wrong.

    python -m eda.second brief <Block>                 writes out/second/<Block>/: the task and copies of all it may read, no result in it
    python -m eda.second compare <Block> <report.json> one line per requirement, and records it in blocks/<Block>/second.toml
    python -m eda.second resolve <Block> <id> --text "<which was wrong, and why>"
                                                       closes one difference, after the analysis was corrected or the second one shown wrong
    python -m eda.second status [<Block>]              what is not compared yet, out of date or still open (exit 1 when any is)

AGREE: the margins differ by at most TOL of the limit (of our margin when the limit is 0) and by at most CLOSE of our margin, so that a small margin is held
to a small difference, and both are on the same side of zero. LOWER, HIGHER: the second
margin is below or above ours. OPPOSITE: one passes and the other fails. NONE: the second analyst could not derive it, and says why. All but AGREE are open
until resolved. A record goes out of date, one requirement at a time, when our margin has moved since. eda.lc will not release a block with one open.
"""

import datetime
import json
import shutil
import sys
from pathlib import Path

from . import report
from .part import ROOT, block_parts, find, read_toml

TOL, CLOSE, MOVED = 0.05, 0.25, 0.01
TASK = """# Second analysis of {block}

You are the second analyst. Someone has already analyzed this circuit; you must not know what they found. Work only from the files in this folder and
the datasheet PDFs listed below. Do not open the repository's `blocks/` folder, any README, ANALYSIS, report, test, or git history, and do not run
the repository's analysis. If you have seen a result of this block, say so in the report.

For each requirement in `requirements.json`: decide yourself what physics decides it, take the numbers from the datasheet rows in `parts/` (check the
ones that matter on the page) and from `design.toml`, find the worst corner, and work out the margin: how far the result is on the passing side of the
limit, negative when it fails, in the unit given. Write a script for it in this folder and run it: compute nothing in your head.

- Limits are worst case. A typical value is not a bound: where the datasheet gives nothing better, use it, and say so in `note`.
- Count tolerance, temperature, voltage dependence, leakage and every fitted part that matters.
- `basis` in `design.toml` says where a value comes from. Where you think it is wrong, use it all the same and say so in `note`.
- When you cannot derive one, give `null` and say what is missing. A guess is worse than nothing.

Datasheets:
{pdfs}

Write `report.json` in this folder:

    {{"block": "{block}", "reviewer": "<who>", "results": [
      {{"id": "<id>", "margin": <number or null>, "equation": "<the one that decides>", "corner": "<worst corner>", "note": "<what you doubt>"}}]}}
"""


def _file(block, root):
    return Path(root) / "blocks" / block / "second.toml"


def brief(block, root=ROOT):
    """Write the clean room; returns its folder."""
    d, out = Path(root) / "blocks" / block, Path(root) / "out" / "second" / block
    if out.exists():
        shutil.rmtree(out)
    (out / "parts").mkdir(parents=True)
    topo = read_toml(d / "topology.toml")
    rows = [{"id": r["id"], "statement": r["statement"], "limit": r["limit_si"], "unit": r["unit_si"]} for r in report.requirements(d, root)]
    (out / "requirements.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    keep, text = False, []
    for ln in (d / "topology.toml").read_text(encoding="utf-8").splitlines():
        if ln.startswith("["):
            keep = ln.strip("[] ").split(".")[0] in ("role", "connect", "design", "basis", "external")
        if keep and not ln.lstrip().startswith("#"):
            text.append(ln)
    (out / "design.toml").write_text("\n".join(text) + "\n", encoding="utf-8")
    pdfs = set()
    for name in sorted(block_parts(topo)):
        folder = find(name, root)[0]
        to = out / "parts" / folder.name
        to.mkdir(exist_ok=True)
        for f in ("component.toml", "variants.toml", "catalog.csv", "simsurfing.csv"):
            if (folder / f).is_file():
                shutil.copy(folder / f, to / f)
        info = read_toml(folder / "component.toml")
        for pdf in [info["part"].get("datasheet_file"), *info.get("sources", {})]:
            if pdf:
                path = Path(root) / "docs" / "datasheets" / Path(pdf).name
                pdfs.add(f"- {folder.name}: {path}" + ("" if path.is_file() else " (not on this machine: eda.fetch)"))
    (out / "TASK.md").write_text(TASK.format(block=block, pdfs="\n".join(sorted(pdfs)) or "- none"), encoding="utf-8")
    return out


def _scale(limit, ours):
    return abs(limit) or abs(ours) or 1.0


def verdict(ours, second, limit):
    if second is None:
        return "NONE"
    if (ours >= 0) != (second >= 0) and abs(ours - second) > 1e-12:
        return "OPPOSITE"
    if abs(ours - second) <= min(TOL * _scale(limit, ours), CLOSE * abs(ours) or float("inf")):
        return "AGREE"
    return "LOWER" if second < ours else "HIGHER"


def now(block, root=ROOT):
    """{id: (our margin, limit, unit)}."""
    return {r["id"]: (r["margin"].min, r["limit_si"], r["unit_si"]) for r in report.evaluate(Path(root) / "blocks" / block, root)}


def compare(block, rep, root=ROOT):
    """Rows of second.toml from a report; ValueError for a report that does not fit the block."""
    if rep.get("block") != block or not rep.get("reviewer"):
        raise ValueError(f"the report is not one of {block}, or names no reviewer")
    got, ours = {r["id"]: r for r in rep["results"]}, now(block, root)
    if set(got) != set(ours):
        raise ValueError(f"missing: {', '.join(sorted(set(ours) - set(got))) or 'none'}; unknown: {', '.join(sorted(set(got) - set(ours))) or 'none'}")
    out, f = [], _file(block, root)
    had = {r["id"]: r for r in read_toml(f).get("result", [])} if f.is_file() else {}
    for rid, (m, lim, unit) in ours.items():
        r, old = got[rid], had.get(rid, {})
        out.append({"id": rid, "ours": float(f"{m:.6g}"), **({} if r["margin"] is None else {"second": float(f"{r['margin']:.6g}")}), "unit": unit,
                    "state": verdict(m, r["margin"], lim), "equation": r.get("equation", ""), "corner": r.get("corner", ""), "note": r.get("note", "")})
        if out[-1]["state"] != "AGREE" and all(old.get(k) == out[-1].get(k) for k in ("ours", "second")):
            out[-1]["resolved"] = old.get("resolved", "")  # the same two numbers: the answer stands
    return out


def write(block, head, rows, root=ROOT):
    out = [f"# Second analysis of {block}, made without seeing the first (python -m eda.second). Not an engineer's review mark."]
    out += [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in head.items()]
    for r in rows:
        out += ["", "[[result]]", *(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in r.items() if v != "")]
    _file(block, root).write_text("\n".join(out) + "\n", encoding="utf-8")


def problems(block, root=ROOT):
    """What is missing, out of date or open."""
    f = _file(block, root)
    if not f.is_file():
        return ["no second analysis: eda.second brief, then a fresh agent"]
    ours, had, out = now(block, root), {r["id"]: r for r in read_toml(f).get("result", [])}, []
    for rid, (m, lim, _) in ours.items():
        r = had.get(rid)
        if r is None:
            out.append(f"{rid}: not in the second analysis")
        elif abs(m - r["ours"]) > MOVED * _scale(lim, m) or ("second" in r and (m >= 0) != (r["ours"] >= 0)):
            if "second" not in r or verdict(m, r["second"], lim) != "AGREE":  # a correction that now agrees closes it
                out.append(f"{rid}: our margin has moved since it was compared")
        elif r["state"] != "AGREE" and not r.get("resolved"):
            out.append(f"{rid}: {r['state']}, not resolved")
    return out


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["status"] and len(args) < 3:
        names = args[1:] or [f.parent.name for f in sorted((Path(root) / "blocks").glob("*/analysis.py"))]
        bad = [f"{b}: {p}" for b in names for p in problems(b, root)]
        print("\n".join([*bad, f"{'FAIL' if bad else 'PASS'}: second analysis of {len(names)} blocks, {len(bad)} open"]))
        return int(bool(bad))
    if len(args) < 2 or args[0] not in ("brief", "compare", "resolve") or not (Path(root) / "blocks" / args[1] / "analysis.py").is_file():
        print(__doc__)
        return 2
    block = args[1]
    if args[0] == "brief" and len(args) == 2:
        out = brief(block, root)
        print(f"PASS: wrote {out.relative_to(root)}: give its TASK.md to a fresh agent, and nothing else")
        return 0
    if args[0] == "compare" and len(args) == 3:
        rep = json.loads(Path(args[2]).read_text(encoding="utf-8"))
        try:
            rows = compare(block, rep, root)
        except (ValueError, KeyError) as e:
            print(f"FAIL: {e}")
            return 1
        write(block, {"date": datetime.date.today().isoformat(), "reviewer": rep["reviewer"]}, rows, root)
        for r in rows:
            print(f"{r['state']} | {r['id']} | ours {r['ours']:.4g} | second {r['second'] if 'second' in r else 'none'} {r['unit']} | {r['note']}")
        n = sum(r["state"] == "AGREE" for r in rows)
        print(f"{block}: {n} of {len(rows)} agree, {len(rows) - n} to settle")
        return 0
    if args[0] == "resolve" and len(args) == 5 and args[3] == "--text" and len(args[4].split()) > 4:
        data = read_toml(_file(block, root))
        row = next((r for r in data["result"] if r["id"] == args[2]), None)
        if row is None:
            print(f"FAIL: {args[2]} is not in the second analysis")
            return 1
        m, lim, _ = now(block, root)[args[2]]
        row |= {"ours": float(f"{m:.6g}"), "state": verdict(m, row.get("second"), lim), "resolved": args[4]}
        write(block, {k: v for k, v in data.items() if k != "result"}, data["result"], root)
        print(f"PASS: {block} {args[2]} resolved")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
