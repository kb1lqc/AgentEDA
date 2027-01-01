"""Independent review of a block or a board's README by an agent that did not write it: the brief, the record, and the gate.

    python -m eda.peer brief <Block> <design|page>    writes out/peer/<Block>-<scope>.md, everything a fresh reviewer needs
    python -m eda.peer record <Block> <report.json>   records a clean report in blocks/<Block>/peer.toml
    python -m eda.peer brief <folder> board           the same for a board drawn by eda.board, in its own folder: its README against the board
    python -m eda.peer record <folder> <report.json>  records it in <folder>/peer.toml (eda.board check says when it is due)
    python -m eda.peer --check                        every block with a schematic has a current clean record of both scopes

Scope `design` is the requirements, topology, analysis, tests and schematic; `page` is README.in.md, ANALYSIS.in.md, their
numbers and figures.toml. A record holds the sha256 of each file the reviewer saw, so any later change makes it out of date, and the next
brief lists only what changed. The review marks of eda.review and requirement marks are the engineer's; this is neither, and says nothing about them.

`record` refuses a report on other content than the block has now, and one with a finding left: fix it and have the change reviewed, or,
when the engineer has to decide, write it under Open Risks and name words of that entry in the finding's `risk`. What a report must hold is
in the brief.
"""

import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

from . import figures
from .lc import _no_marks
from .part import ROOT, file_hash, find, read_toml

SCOPES = {"design": ("requirements.toml", "topology.toml", "analysis.py", "test_{}.py", "{}.kicad_sch"),
          "page": ("README.in.md", "ANALYSIS.in.md", "readme_values.py", "figures/figures.toml")}
BOARD = {"board": ("README.in.md", "readme_values.py", "board.toml", "{}.kicad_sch")}  # a board has one scope: its page against the board
CHECKS = {
    "board": """- Each statement is true for THIS board: export its netlist (`kicad-cli sch export netlist --format kicadsexpr`) and compare connectors, pins and nets.
- Each statement about a block agrees with that block's README, ANALYSIS and topology.toml. What a block leaves to the board, warns about or asks of
  firmware (its ports, "what the board must provide", firmware steps, Open Risks) is on this page when it applies here.
- Every order in which supplies can come, go, dip and return: what do the chips' rating rows allow, what turns on by itself, what does firmware see?
- `readme_values.py`: right rows, right corners, sums over all copies, ratings quoted with their conditions. A limit is not rounded to the safe-looking side.
- What only a board can get wrong: current through a shared connector below every trip, return and shield paths, live plugging, swapped or reversed
  plugs, connector orientation, board thickness the connectors need, how firmware is loaded.
- Would each first-board test fail if the thing it tests were broken?
- Is an assumption of a block's analysis (cable, source, cooling) different on this board?""",
    "design": """- Each requirement is the right one for its hazard, its limit is the right row, and `analysis.py` checks the corner the statement names.
- Re-derive each equation from the datasheet. Hunt unit and sign errors, a typical value used as a bound, a formula used outside its conditions.
- Every fitted part that affects a result is counted, in the minimum as in the maximum. One left out "on the safe side" is a finding.
- A number nobody guarantees (guessed, estimated, read off a typical curve) says ASSUMPTION or ESTIMATE in its basis: without the word `eda.breakpoints` cannot see it, and
  the engineer is never asked. One hidden in `analysis.py`, or called a design choice, is a finding. `contract.toml` names every port another block relies on.
- What can damage a part or surprise the user that no requirement covers: start-up, each fault, recovery and automatic restart, power removal.
- Every pin of every main part: is it wired as its datasheet asks, and are the support parts what the datasheet asks for (value after DC bias,
  dielectric, count, place)?
- Notes on the schematic agree with the requirements and the analysis.""",
    "page": """- Theory and How It Works: is each cause and effect what the datasheet says for this configuration? Check it on the page image, not from memory.
- Each equation is the one `analysis.py` runs, with the right quantities in it, and each number stands for what the text says it is.
- Each bold instruction: would following it to the letter do what the text promises? Are the firmware steps complete and in the right order?
- What would make someone wire, program, lay out or trust the block wrongly, and is missing or softened?
- Each unmet requirement, estimate and missing datasheet limit is stated as such.
- Could a reader who has never seen the circuit follow it?"""}


def name_of(d):
    """A block's folder name; a board's name is in its board.toml, because its repository can have any folder name."""
    f = d / "board.toml"
    return read_toml(f).get("name", d.name) if f.is_file() else d.name


def _no_kind(t):
    """requirements.toml without the `kind` of its rows: whether a row is a requirement or a check is the engineer's review decision,
    like a mark, and changes nothing the reviewer checks."""
    return {**t, "req": [{k: v for k, v in r.items() if k != "kind"} for r in t.get("req", [])]} if "req" in t else t


def files(block_dir, scope):
    """{name: sha256} of a scope's files. requirements.toml counts without the engineer's marks and without `kind`."""
    out = {}
    for n in (n.format(name_of(block_dir)) for n in (SCOPES | BOARD)[scope]):
        f = block_dir / n
        if f.is_file():
            out[n] = file_hash(f) if n != "requirements.toml" else \
                hashlib.sha256(json.dumps(_no_kind(_no_marks(read_toml(f))), sort_keys=True).encode()).hexdigest()
    return out


def digest(hashes):
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()[:16]


def changed(block_dir, scope):
    """Files that differ from the last record of a scope; None when it has none."""
    f = block_dir / "peer.toml"
    old = read_toml(f).get(scope) if f.is_file() else None
    if old is None:
        return None
    now = files(block_dir, scope)
    return sorted(n for n in now.keys() | old["files"].keys() if now.get(n) != old["files"].get(n))


def _report_form(name, scope, now, root):
    return f"""## Report
Write `{Path(root) / 'out' / 'peer' / f'{name}-{scope}.json'}`, then answer with its findings only. `severity` is "must" (wrong, unsafe or misleading) or
"should" (a gap that matters). An empty list is a good answer when nothing is wrong. `checked` says what you compared with which page.

```json
{{"block": "{name}", "scope": "{scope}", "sha": "{digest(now)}", "reviewer": "fresh read-only agent",
 "checked": ["<claim or equation>: <datasheet> p.<n>"],
 "findings": [{{"severity": "must", "where": "<file:line>", "problem": "...", "evidence": "...", "fix": "..."}}]}}
```
"""


def brief(block_dir, scope, root=ROOT):
    """The reviewer's brief as markdown."""
    name, now, diff = block_dir.name, files(block_dir, scope), changed(block_dir, scope)
    sheet = block_dir / f"{name}.kicad_sch"
    where = {r: ref for ref, (r, _) in figures.symbols(sheet.read_text(encoding="utf-8")).items() if r} if sheet.is_file() else {}
    rows, seen = [], {}
    for role, spec in read_toml(block_dir / "topology.toml").get("role", {}).items():
        folder = find(spec["part"], root)[0]
        info = read_toml(folder / "component.toml").get("part", {})
        rows.append(f"| {where.get(role, '?')} | {role} | {spec.get('mpn', '')} | {info.get('description', '')} |")
        seen[folder] = info.get("datasheet_file", "")
    sheets = [f"- {f.name}: `{Path(root) / d}`" for f, d in seen.items() if d]
    todo = "No record yet: review everything." if diff is None else \
        f"Reviewed before. Changed since: {', '.join(diff) or 'nothing'}. Review those changes and whatever rests on them (`git diff HEAD` and `git log -p` show them)."
    return f"""# Independent review: {name}, {scope}

You did not write this block. Find what is wrong with it. Change no file of the repository; write only the report. Schematic phase: no layout work.
Read `CLAUDE.md` first, then in `{block_dir}`:
{chr(10).join(f'- `{n}`' for n in now)}
- for context: the rendered `README.md` and `ANALYSIS.md`, `requirements.toml`, `topology.toml`

{todo}

## Check
{CHECKS[scope]}

A finding needs evidence: a datasheet page you looked at (render it: `pdftoppm -r 110 -png -f <n> -l <n> <pdf> <prefix>`), a line of code, or the output of a run
(`.venv/bin/python -m eda.report {name}`). Never compute in prose. Leave out taste, wording and comfortable margins.

## Parts
| Designator | Role | MPN | Part |
|---|---|---|---|
{chr(10).join(rows)}

Datasheets:
{chr(10).join(sheets)}

{_report_form(name, scope, now, root)}"""


def board_brief(d, root=ROOT):
    """The brief for a board's README."""
    name, now, diff = name_of(d), files(d, "board"), changed(d, "board")
    blocks = sorted({b["name"] for b in read_toml(d / "board.toml")["block"]})
    parts = sorted({p["part"] for p in read_toml(d / "board.toml").get("part", []) if "part" in p})
    todo = "No record yet: review everything." if diff is None else \
        f"Reviewed before. Changed since: {', '.join(diff) or 'nothing'}. Review those changes and whatever rests on them (`git log -p` in the board's repository)."
    return f"""# Independent review: {name}, board README

You did not write this page. Find what is wrong with it. Change no file of either repository; write only the report. Schematic phase: no layout work.
Read `{Path(root) / 'CLAUDE.md'}` first, then in `{d}`:
{chr(10).join(f'- `{n}`' for n in now)}
- the rendered `README.md` and `figures/`

The blocks: {', '.join(f'`{Path(root) / "blocks" / b}`' for b in blocks)}
The board's own parts: {', '.join(f'`{find(p, root)[0] / "component.toml"}`' for p in parts) or 'none from the library'}

{todo}

The header of `board.toml` holds the engineer's decisions. They are not findings; what follows from them and is not on the page is.

## Check
{CHECKS["board"]}

A finding needs evidence: a file and line, a datasheet row, or the output of a run. Never compute in prose. Leave out taste and wording.

{_report_form(name, "board", now, root)}"""


def refusals(block_dir, rep):
    """Why a report cannot be recorded ([] when it can)."""
    scope = rep.get("scope")
    if rep.get("block") != name_of(block_dir) or scope not in (BOARD if (block_dir / "board.toml").is_file() else SCOPES):
        return [f"the report is for {rep.get('block')} {scope}"]
    bad = []
    if rep.get("sha") != digest(files(block_dir, scope)):
        bad.append(f"the {scope} files changed after this review: brief a reviewer again")
    if not rep.get("reviewer") or not rep.get("checked"):
        bad.append("the report does not say who reviewed, or what was compared with what")
    pages = [f for f in (block_dir / "README.in.md", block_dir / "README.md") if f.is_file()]  # a reviewer quotes the rendered page, numbers filled in
    risks = "\n".join(" ".join(f.read_text(encoding="utf-8").partition("## Open Risks")[2].split()) for f in pages)
    bad += [f"open finding: {f.get('severity')} | {f.get('where')} | {f.get('problem')}" for f in rep.get("findings", [])
            if len(f.get("risk", "")) < 15 or f["risk"] not in risks]
    return bad


def record(block_dir, rep):
    """Write a clean report into peer.toml, keeping the other scope."""
    f = block_dir / "peer.toml"
    all_ = read_toml(f) if f.is_file() else {}
    all_[rep["scope"]] = {"date": datetime.date.today().isoformat(), "reviewer": rep["reviewer"], "checked": rep["checked"],
                          "risks": [x["risk"] for x in rep["findings"]], "files": files(block_dir, rep["scope"])}
    out = [f"# Independent reviews of {name_of(block_dir)} (python -m eda.peer record). Not an engineer's review mark."]
    for scope in (s for s in SCOPES | BOARD if s in all_):
        r = all_[scope]
        out += ["", f"[{scope}]", *(f"{k} = {json.dumps(r[k], ensure_ascii=False)}" for k in ("date", "reviewer")),
                *(f"{k} = [" + "".join(f"\n    {json.dumps(x, ensure_ascii=False)}," for x in r[k]) + ("\n]" if r[k] else "]") for k in ("checked", "risks")),
                "", f"[{scope}.files]", *(f"{json.dumps(n)} = {json.dumps(h)}" for n, h in r["files"].items())]
    f.write_text("\n".join(out) + "\n", encoding="utf-8")


def problems(block_dir):
    """What a block lacks of its two independent reviews."""
    out = []
    for scope in SCOPES:
        diff = changed(block_dir, scope)
        if diff is None:
            out.append(f"{block_dir.name}: no independent {scope} review")
        elif diff:
            out.append(f"{block_dir.name}: changed since the independent {scope} review: {', '.join(diff)}")
    return out


def check(root=ROOT):
    dirs = [f.parent for f in sorted((Path(root) / "blocks").glob("*/*.kicad_sch")) if f.stem == f.parent.name]
    return len(dirs), [p for d in dirs for p in problems(d)]


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    if args == ["--check"]:
        n, bad = check(root)
        print("\n".join([*bad, f"{'FAIL' if bad else 'PASS'}: {n} blocks, {len(bad)} independent reviews due"]))
        return int(bool(bad))
    board = Path(args[1]).resolve() if len(args) == 3 and (Path(args[1]) / "board.toml").is_file() else None
    if board and args[0] == "brief" and args[2] == "board":
        out = Path(root) / "out" / "peer" / f"{name_of(board)}-board.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(board_brief(board, root), encoding="utf-8")
        print(f"PASS: wrote {out.relative_to(root)}: give it to a fresh agent that wrote none of the page")
        return 0
    if len(args) != 3 or args[0] not in ("brief", "record") or not board and not (Path(root) / "blocks" / args[1] / "topology.toml").is_file() \
            or args[0] == "brief" and (board or args[2] not in SCOPES):
        print(__doc__)
        return 2
    d = board or Path(root) / "blocks" / args[1]
    if args[0] == "brief":
        out = Path(root) / "out" / "peer" / f"{d.name}-{args[2]}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(brief(d, args[2], root), encoding="utf-8")
        print(f"PASS: wrote {out.relative_to(root)}: give it to a fresh agent that wrote none of the block")
        return 0
    rep = json.loads(Path(args[2]).read_text(encoding="utf-8"))
    if bad := refusals(d, rep):
        print("\n".join([*bad, "FAIL: not recorded"]))
        return 1
    record(d, rep)
    print(f"PASS: recorded the {rep['scope']} review of {name_of(d)}; {len(rep['findings'])} findings are open risks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
