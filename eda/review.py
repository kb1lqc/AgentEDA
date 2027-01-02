"""What needs review, the evidence for one row, and the engineer's review marks.

    python -m eda.review list [--block <Block> | --board <Board>] [--unused] [--all]
        Rows due for release (no current mark), ranked: each part's pins and footprint first, then the rows a block
        analysis uses (largest sensitivity first). Rows no analysis uses are not needed for release: one summary line
        per part (rank 2); --unused lists them row by row. --all lists every row, reviewed ones too.
        --block / --board limit it to the parts those use. A block's requirements come first
        (`R | <Block>:<REQ-ID> | <state> | - | requirement: <statement>`): releasing a block needs each reviewed.
    python -m eda.review next
        The next review batch in the order of docs/review_queue.toml: the first item with anything due (a part's pins,
        footprint, then rows an analysis uses; a block's parts, then its requirements five at a time), the command that
        shows the batch, the item's `raise` lines, the `who` login and what is left in the queue.
    python -m eda.review preflight [<Value>|<Block> ...]
        Before a session (no argument: the queue's parts and blocks): fetch each part's PDFs, build the sheets of its
        due rows and sort each into READY, LOOK (something for the engineer's eye, with the reason) or TOOL (a script
        could not do it), and check a block's requirements and eda.counted. Full result in out/review/preflight.md.
        Exit 1 on any TOOL, NEEDS UPLOAD or FAIL.
    python -m eda.review tables <Value> [<Value> ...]
        A part's parameter rows grouped by the datasheet table their cite names (a "(continued)" page joins its
        table): rows, review states, rows an analysis uses, the table_xcheck counts, how many rows a table mark
        would cover, and the table hash a table mark needs. Needs the datasheet on this machine for the counts.
    python -m eda.review pdfs [<Value> ...]
        Which parts have their datasheet PDF on this machine (datasheet_file in [part]), and the URL to get it from:
        `show` has no page evidence without it. One line per part: `<Value> | present|missing (why) | <file> | <url>`.
    python -m eda.review attach <Value> <pdf> [--source <file>.pdf]
        Copy a datasheet PDF from any path (e.g. one dragged into Claude Code) to the part's datasheet_file, so `show`
        has page evidence. FAIL when the file is not a PDF or a different file of that name exists. With --source, a
        second sheet: <file>.pdf must have a line in the part's [sources] table (its URL), the copy goes to
        docs/datasheets/<file>.pdf, and a recorded sha256 must match.
    python -m eda.review show <Ref> [<Ref> ...]
        Per row: the TOML table as written, its review state, the cited page resolved in the local datasheet
        (docs/datasheets/, never committed), the eda.extract.table_xcheck verdict, the text-layer lines holding the
        row's symbol, and a PNG crop of the cited table (out/review/<Dir>/<key>.png).
    python -m eda.review show <Value> --table <title>
        One datasheet table at once: its hash, one line per row (key, state, symbol, conditions, min/typ/max unit,
        table_xcheck verdict; rows a table mark would leave out first, with the reason) and one crop per cited page
        (out/review/<Dir>/table-<slug>-p<n>.png, e.g. table-29-peripheral-...-p104.png). <title> is the title `tables` prints, or a unique start of it
        ("Table 29").
    python -m eda.review sheet <Ref> [<Ref> ...] [--name <name>]
        One labelled picture of several rows for the engineer to look at (in a cloud session Claude shows it inline):
        per row a label (number, Ref, state, the stored min / typ / max unit and conditions, the cite and the
        table_xcheck verdict) over a tight crop of the cited page: the table's column header and the row's own line,
        outlined in red. The row's line is found from its symbol and stored numbers; when no line is found once, the
        label says so and the crop is the whole cited table (or page). Rows go 6 to a picture:
        out/review/sheet-<name>-<n>.png (name: the first Ref's part). One line per row: `<n> | <Ref> | <how found> |
        <cite>`, then the picture paths. `<Value>:pins` shows the stored pins over the cited pin table page(s);
        `<Value>:footprint` a drawing of the footprint's pads (numbered, rounded corners, 1 mm scale bar) dimensioned
        in mm from the file with the dimensions and letters of the maker's own land drawing, a table of each beside its [land]
        row, the land check and, with a [land] map, a close-up of the maker's drawing (its numbers outlined), the cited page
        and a table of every dimension that drawing prints, as printed, beside our value (OK, DIFF or not compared).
        A picture is made only of something to compare with a page: a Ref with no page image is listed as NO PICTURE and
        left out, and a block requirement is refused (`reqs` prints its table).
    python -m eda.review reqs <Block> | <Block>:<REQ-ID> ...
        Block requirements as one Markdown table for the chat: id, statement, limit, where the limit comes from (cite and
        review state, or the design value's basis), worst margin and PASS or FAIL. A bare <Block> gives those not reviewed.
        Then per requirement what the margin is made of (eda.buildup): every datasheet row and design value the analysis reads for it,
        with cite, review state and basis, and its math from ANALYSIS.md.
    python -m eda.review mark <Ref>@<hash12> [<Ref>@<hash12> ...] [--who <login>]
        The engineer's decision: run only for rows they named OK in chat (the permission prompt is their approval). <hash12> is the row's hash
        as `sheet`, `show`, `reqs` or `next` printed it. FAIL, writing nothing for any Ref, when one has no hash or the row's hash is now
        another (it changed since it was shown). Writes `reviewed = "<who> <YYYY-MM-DD> <hash12>"` into each row.
        who: --who, else $AGENTEDA_WHO.
    python -m eda.review mark <Value> --table <title> --hash <hash12> [--who <login>]
        The engineer's decision on a whole table they named OK in chat, after `show --table`: marks each row of it,
        with that row's own hash (an edit still makes only that row stale), except rows already reviewed, rows a
        block analysis uses, rows table_xcheck DISAGREEs with and rows whose cited page is not found once; those
        are listed SKIPPED, for row-by-row review. FAIL, writing nothing, when the table hash differs from --hash
        (the table changed since `show`) or the datasheet is not on this machine.

A Ref is "<Dir>:<key>": the part directory name (or a family's variant Value), and a [param] key, `pins` or
`footprint` (a variant's own row: "<Variant>:<key>" or "<Dir>:variant.<Variant>.<key>"). "<Block>:<REQ-ID>" is a
block requirement: `reqs` and `show` give the row, its limit resolved and its worst margin from the block's analysis;
`mark` writes the mark into that [[req]] row of blocks/<Block>/requirements.toml.
"""

import datetime
import hashlib
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import fetch as F
from .extract import ds_index as D
from .extract import grid as G
from .extract import pin_grid as PG
from .extract import table_xcheck as T
from .part import ROOT, block_parts, find, part_dirs, read_toml, review_rows, set_marks, variants_of

CITE_RE = re.compile(r"^DS (PDF )?p\.(\d+)(?:-\d+)? ?(?:\(([^()]+\.pdf)\))?,")


def resolve(ref):
    """(part dir, review key) of a Ref; KeyError if the row does not exist."""
    name, _, key = ref.partition(":")
    folder, variant = find(name)
    if variant and key in variants_of(folder)[variant].get("param", {}):
        key = f"variant.{variant}.{key}"
    if key not in review_rows(folder):
        raise KeyError(f"{ref}: no such row (a [param] key, pins or footprint)")
    return folder, key


# ---------------------------------------------------------------- list

def parts_used_by(block=None, board=None):
    """Part directories a block's topology (its [external] parts too) or a board's lockfile names (all parts when neither is given)."""
    if not (block or board):
        return part_dirs()
    if block:
        names = block_parts(read_toml(ROOT / "blocks" / block / "topology.toml"))
    else:
        lock = ROOT / "boards" / board / "parts.lock"
        names = {ln.split("@")[0] for ln in lock.read_text().split() if "@" in ln}
    return sorted({find(n)[0] for n in names})


def used_scores(blocks=None):
    """{ref: score} of every row a block analysis reads, score = largest sensitivity of a margin to it, as a
    fraction of that requirement's limit (eda.report.evaluate)."""
    if blocks is None:
        blocks = sorted(p.parent for p in (ROOT / "blocks").glob("*/analysis.py"))
    if not blocks:
        return {}
    try:
        from . import report
    except ImportError:
        return {}  # eda.report missing: no sensitivity scores
    scores = {}
    for b in blocks:
        for ref, score in block_scores(Path(b), report).items():
            scores[ref] = max(scores.get(ref, 0.0), score)
    return scores


_MARK_LINE = re.compile(rb"^[ \t]*reviewed[ \t]*=.*\n?", re.M)


def _unmarked(f):
    """A file's bytes without its review-mark lines: a mark changes no number, so it must not empty the score cache."""
    data = f.read_bytes()
    return _MARK_LINE.sub(b"", data) if f.suffix == ".toml" else data


def block_scores(block_dir, report):
    """{ref: score} of one block. Kept in out/cache/scores/ under a hash of everything the analysis can read (the
    blocks, the parts and eda itself), so a change to any of them evaluates it again. Only this ranking is cached:
    eda.report, the block tests and eda.lc always evaluate afresh."""
    import json
    if block_dir.resolve().parent != (ROOT / "blocks").resolve():
        cache = None
    else:
        h = hashlib.sha256(sys.version.encode())
        for top, pats in (("eda", ("*.py",)), ("blocks", ("*.py", "*.toml")), ("parts", ("*.toml", "*.py", "*.csv"))):
            for f in sorted(f for p in pats for f in (ROOT / top).rglob(p)):
                h.update(f"{f.relative_to(ROOT)}\0".encode() + hashlib.sha256(_unmarked(f)).digest())
        cache = ROOT / "out" / "cache" / "scores" / f"{block_dir.name}-{h.hexdigest()[:24]}.json"
        try:
            return json.loads(cache.read_text())
        except (OSError, ValueError):
            pass
    scores = {}
    for r in report.evaluate(block_dir):
        for i in r["inputs"]:
            if i["ref"]:
                scores[i["ref"]] = max(scores.get(i["ref"], 0.0), i["score"])
        for ref in r["reads"]:
            scores.setdefault(ref, 0.0)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        for old in cache.parent.glob(f"{block_dir.name}-*.json"):
            old.unlink()
        tmp = cache.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(scores))
        tmp.replace(cache)
    return scores


def ranked(folders, scores, everything=False):
    """[(rank, ref, state, cite, score)], rank 0 pins/footprint, 1 used, 2 the rest; reviewed rows only with
    everything=True. Within rank 0, the pins and footprints of parts an analysis uses come first."""
    used_parts = {ref.split(":")[0].split("[")[0] for ref in scores}
    out = []
    for d in folders:
        for key, r in review_rows(d).items():
            if r["state"] == "reviewed" and not everything:
                continue
            ref = f"{d.name}:{key}"
            rank = 0 if r["kind"] != "row" else 1 if ref in scores else 2
            score = scores.get(ref)
            if rank == 0 and score is None and d.name in used_parts:
                score = 1.0
            out.append((rank, ref, r["state"], r["cite"], score))
    return sorted(out, key=lambda x: (x[0], -(x[4] or 0), x[1]))


def cmd_list(args):
    block = args[args.index("--block") + 1] if "--block" in args else None
    board = args[args.index("--board") + 1] if "--board" in args else None
    for kind, name in (("blocks", block), ("boards", board)):
        if name and not (ROOT / kind / name).is_dir():
            print(f"FAIL: no {kind}/{name} in this repository. "
                  "List all rows by leaving out --block and --board.")
            return 2
    blocks = [ROOT / "blocks" / block] if block else None
    everything = "--all" in args
    unused = everything or "--unused" in args
    folders = parts_used_by(block, board)
    rows = ranked(folders, used_scores(blocks), everything)
    reqs = [] if board else req_list_rows(block, everything)
    for ref, state, statement in reqs:
        print(f"R | {ref} | {state} | - | requirement: {statement}")
    corr = corroborated_refs(folders)
    per_part, per_corr = {}, {}
    for rank, ref, state, cite, score in rows:
        shown = f"{state} (corroborated)" if ref in corr and state != "reviewed" else state
        if rank < 2 or unused:
            print(f"{rank} | {ref} | {shown} | {'-' if score is None else f'{score:.3g}'} | {cite}")
        else:
            name = ref.split(":")[0]
            per_part[name] = per_part.get(name, 0) + 1
            per_corr[name] = per_corr.get(name, 0) + (ref in corr)
    for name, k in sorted(per_part.items(), key=lambda x: (-x[1], x[0])):
        c = f"; {per_corr[name]} corroborated" if per_corr[name] else ""
        print(f"2 | {name} | {k} row{"s" if k != 1 else ""} | - | not used by any analysis: not needed for release{c}")
    n = [sum(r[0] == k for r in rows) for k in range(3)]
    c2 = sum(1 for r in rows if r[0] == 2 and r[1] in corr and r[2] != "reviewed")
    tail = f"; {c2} of them corroborated" if c2 else ""
    nr = len(reqs)
    rq = f"{nr} block requirements, " if nr else ""
    if everything:
        print(f"{len(rows) + nr} rows: {rq}{n[0]} pins/footprint, {n[1]} used by an analysis, {n[2]} other{tail}")
    else:
        print(f"{nr + n[0] + n[1]} rows due for release: {rq}{n[0]} pins/footprint, {n[1]} used by an analysis; "
              f"{n[2]} other rows, not used by any analysis, not needed for release{tail}")
    return 0


def corroborated_refs(folders):
    """Refs of rows eda.audit corroborates (blind image and text reads equal the row): accepted for the library
    when no analysis reads them; never a review mark."""
    from .audit import corroborated
    return {f"{d.name}:{k}" for d in folders for k in corroborated(d)}


# ---------------------------------------------------------------- block requirements

def block_dirs():
    """blocks/<Block>/ directories that hold a requirements.toml."""
    return sorted(p.parent for p in (ROOT / "blocks").glob("*/requirements.toml"))


def req_rows(block_dir):
    """{id: {"state", "mark", "hash", "row"}} for a block's [[req]] rows that take a review mark; the hash is eda.part.row_hash of
    the row as written (what eda.lc checks before a block is Released). A check (kind = "check", eda.report) takes no mark and is
    not here."""
    from .part import mark_state, row_hash
    from .report import is_check
    out = {}
    for r in read_toml(Path(block_dir) / "requirements.toml").get("req", []):
        if is_check(r):
            continue
        h = row_hash(r)
        out[r["id"]] = {"state": mark_state(r.get("reviewed"), h), "mark": r.get("reviewed"), "hash": h, "row": r}
    return out


def req_ref(ref):
    """(block dir, requirement id) when ref is "<Block>:<REQ-ID>" naming a block's requirement, else None. KeyError
    for a block that has no such requirement."""
    name, _, rid = ref.partition(":")
    d = ROOT / "blocks" / name
    if not name or not (d / "requirements.toml").is_file():
        return None
    if rid not in req_rows(d) and any(r.get("id") == rid for r in read_toml(d / "requirements.toml").get("req", [])):
        raise KeyError(f"{ref} is a check or specification (kind): it takes no review mark; the rows it reads are reviewed in their parts")
    if rid not in req_rows(d):
        raise KeyError(f"{ref}: no such requirement (ids: {', '.join(req_rows(d))})")
    return d, rid


_EVAL = {}  # block dir -> eda.report.evaluate results, once per process


def evaluated(block_dir):
    """eda.report.evaluate(block_dir), once per process; the exception when the analysis cannot run (evidence too)."""
    from . import report
    if block_dir not in _EVAL:
        try:
            _EVAL[block_dir] = report.evaluate(block_dir)
        except Exception as e:
            _EVAL[block_dir] = e
    return _EVAL[block_dir]


def req_evidence(block_dir, rid):
    """Lines of evidence for one requirement: the limit resolved (its library row and that row's review state, or
    the [design] value and its basis), the worst margin from the block's analysis, the inputs ranked by
    sensitivity with their review states, and the library rows the analysis reads that are not reviewed."""
    from . import report
    block_dir = Path(block_dir)
    r = req_rows(block_dir)[rid]["row"]
    lines = []
    lim = r["limit"]
    if isinstance(lim, str) and lim.startswith("design:"):
        key = lim[7:]
        topo = read_toml(block_dir / "topology.toml")
        basis = topo.get("basis", {}).get(key, "no basis recorded")
        lines.append(f"limit: design value {key} = {topo.get('design', {}).get(key)} (topology.toml [design]); "
                     f"basis: {basis}")
    elif isinstance(lim, str):
        value, rest = lim.split(":", 1)
        key = rest.rsplit(".", 1)[0]
        try:
            folder, rkey = resolve(f"{value}:{key}")
            row = review_rows(folder)[rkey]
            lines.append(f"limit: library row {lim} ({row['state']}); cite: {row['cite']}")
        except KeyError as e:
            lines.append(f"limit: library row {lim}: {e.args[0]}")
    else:
        lines.append(f"limit: {lim} {r.get('unit', '')} (a number written in requirements.toml)")
    if not (block_dir / "analysis.py").is_file():
        return lines + ["analysis: no analysis.py: no margin"]
    res = evaluated(block_dir)
    if isinstance(res, Exception):
        return lines + [f"analysis: FAILS to run: {type(res).__name__}: {res}"]
    x = next((q for q in res if q["id"] == rid), None)
    if x is None:
        return lines + [f"analysis: no {report.fn_name(rid)}() result"]
    m = x["margin"]
    lines.append(f"limit value: {report.show(x, x['limit_si'])}   worst margin: {report.show(x, m.min)} "
                 f"(best {report.show(x, m.max)})   {'PASS' if m.min >= 0 else 'FAIL'}   "
                 f"analysis: {report.fn_name(rid)}() in analysis.py")
    if x["inputs"]:
        lines.append("inputs by sensitivity (input | its min / typ / max | span of the margin | library row | review):")
        ins = m.inputs or {}

        def rng(name):
            q = ins.get(name)
            return " / ".join(q.fmt(f) for f in ("min", "typ", "max")) if hasattr(q, "fmt") else repr(q)
        lines += [f"  {i['name']} | {rng(i['name'])} | {report.show(x, i['span'])} | {i['ref'] or 'design value'} | "
                  f"{i['review'] or '-'}" for i in sorted(x["inputs"], key=lambda i: -i["span"])[:12]]
    open_rows = sorted(k for k, st in x["reads"].items() if st != "reviewed")
    lines.append(f"library rows this block's analysis reads that are not reviewed: "
                 f"{', '.join(open_rows) if open_rows else 'none'}")
    return lines


def req_cells(block_dir, rid):
    """[id, statement, limit, limit source, worst margin, result] of one requirement, for the review table."""
    from . import report
    r = req_rows(block_dir)[rid]["row"]
    lim, unit = r["limit"], r.get("unit", "")
    value = f"{lim} {unit}"
    if isinstance(lim, str) and lim.startswith("design:"):
        topo = read_toml(block_dir / "topology.toml")
        value = f"{topo.get('design', {}).get(lim[7:])} {unit}"
        source = f"design value: {topo.get('basis', {}).get(lim[7:], 'no basis recorded')}"
    elif isinstance(lim, str):
        try:
            folder, key = resolve(lim.rsplit(".", 1)[0])
            row = review_rows(folder)[key]
            source = f"{folder.name}, {row['cite']} ({row['state']})"
        except KeyError as e:
            source = f"NOT FOUND: {e.args[0]}"
    else:
        source = "a number in requirements.toml"
    margin, result = "-", "no analysis"
    if (block_dir / "analysis.py").is_file():
        res = evaluated(block_dir)
        x = None if isinstance(res, Exception) else next((q for q in res if q["id"] == rid), None)
        if x:
            value, margin = report.show(x, x["limit_si"]), report.show(x, x["margin"].min)
            result = "PASS" if x["margin"].min >= 0 else "**FAIL**"
        else:
            result = f"analysis FAILS to run: {res}" if isinstance(res, Exception) else "no result"
    return [rid, r.get("statement", ""), value, source, margin, result]


def cmd_reqs(refs):
    todo = []
    for ref in refs:
        d = ROOT / "blocks" / ref
        try:
            if ":" not in ref and (d / "requirements.toml").is_file():
                todo += [(d, rid) for rid, r in req_rows(d).items() if r["state"] != "reviewed"]
                continue
            rq = req_ref(ref)
        except KeyError as e:
            print(f"FAIL: {e.args[0]}")
            return 2
        if not rq:
            print(f"FAIL: {ref} is not a block or a block requirement")
            return 2
        todo.append(rq)
    if not todo:
        print("every requirement is reviewed")
        return 0
    print("| # | Requirement | What it checks | Limit | Limit from | Worst margin | Result | hash |")
    print("|" + "---|" * 8)
    for n, (d, rid) in enumerate(todo, 1):
        cells = [n, *req_cells(d, rid), req_rows(d)[rid]["hash"][:12]]
        print("| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |")
    shown = set()
    for d, rid in todo:
        print("\n".join(req_buildup(d, rid, shown)))
    return 0


def _short(conditions):
    """A row's own conditions, without the table-wide header sentences a sheet repeats on every row."""
    head = re.split(r";? (?:Limits apply|Unless otherwise|Typical values|Minimum and [Mm]aximum)", conditions)[0].strip("; ")
    return head if len(head) <= 100 else head[:97] + "..."


def req_buildup(block_dir, rid, shown):
    """Lines: what a requirement's margin is made of (eda.buildup): its math, each datasheet row and each design value. `shown` holds the
    ANALYSIS.md sections already printed."""
    from . import buildup, report
    f = block_dir / "analysis.py"
    if not f.is_file():
        return []
    try:
        rows, design, parts, written = buildup.inputs(report.load_analysis(block_dir), f.read_text(), report.fn_name(rid))
    except Exception as e:  # an analysis that cannot run
        return ["", f"## {rid}", f"analysis FAILS to run: {type(e).__name__}: {e}"]
    topo = read_toml(block_dir / "topology.toml")
    out = ["", f"## {rid}", "| Input | Value | Where it comes from |", "|---|---|---|"]
    cells = [(f"{p.name} ({p.ref})", buildup.values(p) + (f"; {_short(p.conditions)}" if p.conditions else ""), f"{p.cite} ({p.review})")
             for p in rows.values()]
    cells += [(k, topo.get("design", {}).get(k), f"design value: {topo.get('basis', {}).get(k, 'no basis recorded')}") for k in design]
    cells += [(p, "-", "a part read by a shared function: its rows are in component.toml") for p in parts]
    cells += [(f"`{w}`", "-", "read while the code runs: look it up in analysis.py") for w in written]
    out += ["| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in row) + " |" for row in cells]
    _, _, limit, _, margin, result = req_cells(block_dir, rid)
    out.append(f"total: worst margin {margin} against the limit {limit}: {result}")
    open_rows = [p.ref for p in rows.values() if p.review != "reviewed"]
    lim = req_rows(block_dir)[rid]["row"]["limit"]
    if isinstance(lim, str) and not lim.startswith("design:"):
        ref = lim.rsplit(".", 1)[0]
        try:
            folder, key = resolve(ref)
            if review_rows(folder)[key]["state"] != "reviewed" and ref not in open_rows:
                open_rows.append(f"{ref} (the limit)")
        except KeyError:
            open_rows.append(f"{ref} (the limit, not found)")
    also = "; rows read only while the code runs, or through a shared function, are not counted here" if written or parts else ""
    out.append(("datasheet rows not reviewed: " + ", ".join(open_rows) if open_rows else
                f"every datasheet row above is reviewed ({len(rows)} of {len(rows)}), and so is a limit taken from a datasheet") + also)
    section = buildup.math(block_dir, rid)
    if not section:
        out.append("math: no section in ANALYSIS.md; read the function in analysis.py")
    elif section[0] in shown:
        out.append(f"math: section {section[0]}, above")
    else:
        shown.add(section[0])
        out += [f"math (ANALYSIS.md, {section[0]}):", section[1]]
    return out


def req_text(block_dir, rid):
    """The [[req]] row as written, as TOML lines."""
    r = req_rows(block_dir)[rid]["row"]
    return "\n".join(["[[req]]"] + [f"{k} = {_toml_value(v)}" for k, v in r.items()])


def _toml_value(v):
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return repr(v) if not isinstance(v, bool) else str(v).lower()


def set_req_marks(block_dir, marks):
    """Write `reviewed = "<mark>"` into each named [[req]] row of requirements.toml ({id: mark}), replacing an
    earlier mark, as a text edit (comments and layout stay). The result is re-read and must differ only in those
    marks, else nothing is written."""
    f = Path(block_dir) / "requirements.toml"
    before = read_toml(f).get("req", [])
    lines = f.read_text(encoding="utf-8").split("\n")
    starts = [i for i, ln in enumerate(lines) if ln.strip() == "[[req]]"]
    bounds = list(zip(starts, starts[1:] + [len(lines)]))
    edits = {}
    for rid, mark in marks.items():
        seg = [(a, b) for a, b in bounds
               if any(re.fullmatch(r'\s*id\s*=\s*"' + re.escape(rid) + r'"\s*', lines[j]) for j in range(a, b))]
        if len(seg) != 1:
            raise KeyError(f"{f}: [[req]] id {rid!r} found {len(seg)} times")
        a, b = seg[0]
        # a row ends at the next table header, even one that is not [[req]]
        b = next((j for j in range(a + 1, b) if lines[j].lstrip().startswith("[")), b)
        old = [j for j in range(a + 1, b) if re.match(r"\s*reviewed\s*=", lines[j])]
        idl = next(j for j in range(a + 1, b) if re.match(r"\s*id\s*=", lines[j]))
        edits[old[0] if old else idl] = (bool(old), f'reviewed = "{mark}"')
    out = []
    for i, ln in enumerate(lines):
        replace, text = edits.get(i, (None, None))
        if replace:
            out.append(text)
            continue
        out.append(ln)
        if replace is False:
            out.append(text)
    text = "\n".join(out)
    import tomllib
    after = tomllib.loads(text).get("req", [])
    strip = lambda rows: [{k: v for k, v in r.items() if not (k == "reviewed" and r["id"] in marks)} for r in rows]
    if strip(after) != strip(before):
        raise ValueError(f"{f}: writing the marks for {', '.join(marks)} would change more than the marks")
    f.write_text(text, encoding="utf-8")


def req_list_rows(block=None, everything=False):
    """[(ref, state, statement)] of block requirements (one block, or all); reviewed ones only with everything."""
    dirs = [ROOT / "blocks" / block] if block else block_dirs()
    out = []
    for d in dirs:
        if not (d / "requirements.toml").is_file():
            continue
        for rid, r in req_rows(d).items():
            if r["state"] != "reviewed" or everything:
                out.append((f"{d.name}:{rid}", r["state"], r["row"].get("statement", "")))
    return out


# ---------------------------------------------------------------- tables

TITLE_RE = re.compile(r"^DS (?:PDF )?p\.\d+(?:-\d+)? ?(?:\(([^()]+\.pdf)\))?, ((?:[^,(]|\([^()]*\))+)")


def table_title(cite):
    """The datasheet table a cite names ('DS p.106, Table 29. Peripheral ..., <row>' -> 'Table 29. Peripheral ...'),
    without a trailing '(continued)'; a cite into another PDF keeps that file name in brackets. None: no table."""
    m = TITLE_RE.match(cite or "")
    if not m:
        return None
    title = re.sub(r"\s*\(continued\)$", "", " ".join(m[2].split()), flags=re.I)
    return f"{title} ({m[1]})" if m[1] else title


def tables_of(folder, rows=None):
    """{title: [key, ...]} of a part's parameter rows (variant rows too) by the table their cite names, in file
    order. Rows whose cite names no table are not in any."""
    out = {}
    for key, r in (rows or review_rows(folder)).items():
        title = table_title(r["cite"]) if r["kind"] == "row" else None
        if title:
            out.setdefault(title, []).append(key)
    return out


def table_hash(keys, rows):
    """12 hex digits over the table's row keys and each row's own hash: any edit, added or removed row changes it."""
    text = "\n".join(f"{k} {rows[k]['hash']}" for k in sorted(keys))
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def pick_table(folder, name, rows=None):
    """(title, keys) of the table named exactly, or by a unique start of its title that ends at a word boundary
    ('Table 29' finds 'Table 29. ...' but not 'Table 290 ...'). KeyError otherwise."""
    tables = tables_of(folder, rows)
    want = " ".join(name.split())
    if want in tables:
        return want, tables[want]
    hits = [t for t in tables if t.lower().startswith(want.lower()) and not t[len(want)].isalnum()]
    if len(hits) == 1:
        return hits[0], tables[hits[0]]
    why = f"{len(hits)} tables start with it: " + "; ".join(hits) if hits else "no such table"
    raise KeyError(f"{folder.name}: table {name!r}: {why} (see eda.review tables {folder.name})")


def table_context(folder):
    """What a table review needs from the part's datasheet, read once: {"checks": {key: (status, why)} from one
    table_xcheck run, "pdf", "pages", "printed": {pdf page: printed page}, "why": None, or why there is no
    evidence}."""
    ctx = {"checks": {}, "pdf": None, "pages": [], "printed": {}, "why": None}
    file = read_toml(folder / "component.toml")["part"].get("datasheet_file", "")
    why = D.check_file(str(ROOT / file)) if file else "no datasheet_file"
    if why:
        ctx["why"] = f"datasheet {file or '-'} not on this machine ({why})"
        return ctx
    ctx["pdf"] = ROOT / file
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", str(ctx["pdf"]), "-"])
    if rc != 0:
        ctx["why"] = "pdftotext failed"
        return ctx
    ctx["pages"] = D.parse_bbox(xhtml)
    ctx["printed"], _ = D.printed_pages(ctx["pages"])
    rows, fatal = T.check_rows(str(ctx["pdf"]), str(folder / "component.toml"))
    ctx["checks"] = {k: (st, w) for k, st, w in rows}
    if fatal:
        ctx["checks"] = {}
        ctx["xcheck_why"] = fatal
    return ctx


def cited_page(cite, ctx):
    """(PDF page, printed page text) of a cite in the part's own datasheet, or None when it does not resolve to
    one page (or names another PDF)."""
    m = CITE_RE.match(cite or "")
    if not m or m[3]:
        return None
    hits = [int(m[2])] if m[1] else [p for p, n in ctx["printed"].items() if n == int(m[2])]
    return (hits[0], m[2]) if len(hits) == 1 and 1 <= hits[0] <= len(ctx["pages"]) else None


def verdict_of(key, ctx):
    if key.startswith("variant."):
        return "UNSURE", "family variant row: table_xcheck does not read variants.toml"
    if "xcheck_why" in ctx:
        return "UNSURE", f"table_xcheck did not run: {ctx['xcheck_why']}"
    return ctx["checks"].get(key, ("UNSURE", "not checked"))


def used_keys(folder, scores):
    """Keys of this part's rows a block analysis reads (scores from used_scores)."""
    out = set()
    for ref in scores:
        name, _, key = ref.partition(":")
        try:
            if find(name.split("[")[0])[0] == folder:
                out.add(key)
        except (KeyError, LookupError, ValueError):
            continue
    return out


def table_plan(keys, rows, ctx, used):
    """[(key, why or None)]: why a table mark leaves a row out (None: it would mark the row). Left out: rows
    already reviewed, rows a block analysis uses (they move a margin: row by row), rows table_xcheck DISAGREEs with,
    and rows whose cited page is not found once in the datasheet (no page evidence). UNSURE rows are in: the
    script could not read them, the engineer reads the page."""
    out = []
    for key in keys:
        status, why = verdict_of(key, ctx)
        if rows[key]["state"] == "reviewed":
            out.append((key, "already reviewed"))
        elif key in used:
            out.append((key, "used by a block analysis: review it row by row"))
        elif status == "DISAGREE":
            out.append((key, f"table_xcheck DISAGREE: {why}"))
        elif ctx["why"] or not cited_page(rows[key]["cite"], ctx):
            out.append((key, "cited page not found once in the datasheet: no page evidence"))
        else:
            out.append((key, None))
    return out


def cmd_tables(names):
    scores = used_scores()
    for name in names:
        folder, _ = find(name)
        rows = review_rows(folder)
        ctx = table_context(folder)
        used = used_keys(folder, scores)
        tables = tables_of(folder, rows)
        total = 0
        for title, keys in tables.items():
            states = [rows[k]["state"] for k in keys]
            verdicts = [verdict_of(k, ctx)[0] for k in keys]
            plan = table_plan(keys, rows, ctx, used)
            n = sum(w is None for _, w in plan)
            total += n
            xc = "-" if ctx["why"] else (f"AGREE {verdicts.count('AGREE')} DISAGREE {verdicts.count('DISAGREE')} "
                                         f"UNSURE {verdicts.count('UNSURE')}")
            print(f"{folder.name} | {title} | {len(keys)} rows | reviewed {states.count('reviewed')} stale "
                  f"{states.count('stale')} unreviewed {states.count('unreviewed')} | used {len(used & set(keys))} | "
                  f"xcheck {xc} | table mark covers {n} | hash {table_hash(keys, rows)}")
        loose = sum(1 for k, r in rows.items() if r["kind"] == "row" and not table_title(r["cite"]))
        print(f"{folder.name}: {len(tables)} tables, {sum(map(len, tables.values()))} rows"
              + (f", {loose} rows whose cite names no table" if loose else "")
              + f"; table marks would cover {total} rows"
              + (f" ({ctx['why']}: no page evidence, so no table mark)" if ctx["why"] else ""))
    return 0


# ---------------------------------------------------------------- pdfs

def cmd_pdfs(names):
    folders = sorted({find(n)[0] for n in names}) if names else part_dirs()
    missing = 0
    for d in folders:
        info = read_toml(d / "component.toml")["part"]
        file = info.get("datasheet_file", "")
        why = D.check_file(str(ROOT / file)) if file else "no datasheet_file"
        missing += bool(why)
        print(f"{d.name} | {'missing (' + why + ')' if why else 'present'} | {file or '-'} | "
              f"{info.get('datasheet_url') or '-'}")
    print(f"{len(folders)} parts, {missing} datasheets missing")
    return 0


def cmd_attach(args):
    """Copy a datasheet PDF (any path, e.g. one dragged into Claude Code) to the part's datasheet_file, or with
    --source <file>.pdf to docs/datasheets/<file>.pdf for a second sheet named in the part's [sources] table (its URL
    recorded first; a recorded sha256 must match)."""
    source, flagged = option(args, "--source"), "--source" in args
    args = [a for i, a in enumerate(args) if a != "--source" and (i == 0 or args[i - 1] != "--source")]
    if len(args) != 2 or (flagged and not source):
        print("usage: python -m eda.review attach <Value> <pdf> [--source <file>.pdf]")
        return 2
    folder, _ = find(args[0])
    data = read_toml(folder / "component.toml")
    src = Path(args[1]).expanduser()
    if source is not None:
        entry = (data.get("sources") or {}).get(source)
        if entry is None:
            print(f"FAIL: {folder.name} has no [sources] line for {source!r}; record its URL there first")
            return 1
        file = f"docs/datasheets/{source}"
    else:
        file = data["part"].get("datasheet_file", "")
    if not re.fullmatch(r"docs/datasheets/[A-Za-z0-9_.+-]+(/[A-Za-z0-9_.+-]+)?\.pdf", file):
        print(f"FAIL: {folder.name} has no usable datasheet_file ({file!r}); set it to docs/datasheets/<name>.pdf")
        return 1
    why = D.check_file(str(src))
    if why:
        print(f"FAIL: {src}: {why}")
        return 1
    if source is not None:
        want = entry.get("sha256", "") if isinstance(entry, dict) else ""
        got = hashlib.sha256(src.read_bytes()).hexdigest()
        if want and want != got:
            print(f"FAIL: {src}: sha256 {got[:12]} differs from the one recorded for {source} ({want[:12]})")
            return 1
    dest = ROOT / file
    if dest.exists() and dest.read_bytes() != src.read_bytes():
        print(f"FAIL: {file} already exists with different content")
        return 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(src.read_bytes())
    print(f"PASS: {folder.name} {'second sheet' if source else 'datasheet'} at {file}")
    return 0


# ---------------------------------------------------------------- show

def table_text(folder, key):
    """The TOML table of a key, as written in the file."""
    if key == "footprint":
        return f"(footprint: {read_toml(folder / 'component.toml')['part'].get('kicad_footprint')})"
    if key == "pins":
        return "\n".join(f"{p['number']:>4} {p['name']:<14} {p['type']:<14} {p.get('cite', '')}"
                         for p in read_toml(folder / "component.toml").get("pin", []))
    file, header = folder / "component.toml", f"[param.{key}]"
    if key.startswith("variant."):
        _, v, k = key.split(".", 2)
        file, header = folder / "variants.toml", f"[variant.{v}.param.{k}]"
    lines = file.read_text(encoding="utf-8").split("\n")
    if header not in lines and key.startswith("variant."):
        header = f'[variant."{v}".param.{k}]'               # a variant name with a dash is quoted in TOML
    i = lines.index(header)
    end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("[")), len(lines))
    return "\n".join(lines[i:end]).rstrip()


def evidence(folder, key, row, out_dir):
    """Lines describing the datasheet evidence of one [param] row; writes the crop PNG when it can."""
    info = read_toml(folder / "component.toml")["part"]
    m = CITE_RE.match(row.get("cite", ""))
    if not m:
        return ["cite: not 'DS p.<n>, ...'; no page to show"]
    pdf = ROOT / "docs" / "datasheets" / m[3] if m[3] else ROOT / info.get("datasheet_file", "docs/datasheets/-")
    if D.check_file(str(pdf)):
        return [f"datasheet: {pdf.relative_to(ROOT)} not on this machine ({D.check_file(str(pdf))}); open item"]
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", str(pdf), "-"])
    pages = D.parse_bbox(xhtml) if rc == 0 else []
    printed, _ = D.printed_pages(pages)
    if m[1]:
        pn = int(m[2])
    else:
        hits = [p for p, n in printed.items() if n == int(m[2])]
        pn = hits[0] if len(hits) == 1 else None
    if not pn or not 1 <= pn <= len(pages):
        return [f"page: cited p.{m[2]} not found once in {pdf.name} (UNSURE)"]
    out = [f"page: {pdf.name} PDF p.{pn}" + (f" (printed p.{printed[pn]})" if pn in printed else "")]
    if not m[3]:
        rows, fatal = T.check_rows(str(pdf), str(folder / "component.toml"))
        verdict = next(((s, why) for k, s, why in rows if k == key), ("UNSURE", fatal or "not checked"))
        out.append(f"table_xcheck: {verdict[0]} {verdict[1]}")
    sym = row.get("symbol", "")
    lines = [ln["text"] for ln in pages[pn - 1]["lines"] if sym and sym in ln["text"].split()]
    out.append(f"text layer: {len(lines)} line(s) with symbol {sym!r}" + ("" if len(lines) == 1 else " (UNSURE)"))
    out += [f"  | {t}" for t in lines[:5]]
    out_dir.mkdir(parents=True, exist_ok=True)
    doc, _ = D.build(str(pdf), str(out_dir), False, False)
    out.append(crop(pdf, pages, doc, pn, row.get("cite", ""), out_dir / f"{key}.png"))
    return out


def crop(pdf, pages, doc, pn, cite, png):
    """Render the table the cite names on PDF page pn (the full page when its title is not found once) to png;
    returns the `crop: ...` evidence line. doc is the ds_index build of the PDF."""
    want = re.sub(r"\s+", " ", cite.lower())
    boxes = [h for it in doc.get("items", []) for h in it["hits"]
             if h["pdf_page"] == pn and re.sub(r"\s+", " ", h["title"].lower()) in want]
    pg = pages[pn - 1]
    box, dpi = (boxes[0]["table_bbox"], boxes[0]["dpi"]) if len(boxes) == 1 else ([0, 0, pg["w"], pg["h"]], 150)
    s = dpi / 72
    png.unlink(missing_ok=True)
    subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(pn), "-l", str(pn), "-x", str(int(box[0] * s)),
                    "-y", str(int(box[1] * s)), "-W", str(int((box[2] - box[0]) * s) + 1),
                    "-H", str(int((box[3] - box[1]) * s) + 1), "-png", "-singlefile", str(pdf), str(png)[:-4]],
                   capture_output=True)
    shown = f"table '{boxes[0]['title']}'" if len(boxes) == 1 else "full page (cited table title not found once)"
    return f"crop: {png.relative_to(ROOT)} ({shown})" if png.exists() else "crop: pdftoppm failed"


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def fmt_values(t):
    """The stored limit as a person reads it: 'min / typ / max unit', a number stated against another pin with that pin ('VDD -0.4'),
    and a limit stored as text ('0.7 x VDD', unit V) as that text."""
    def one(k):
        return "-" if t.get(k) is None else f"{t[k + '_ref']} {t[k]:+g}" if t.get(k + "_ref") else str(t[k])
    if t.get("text") and all(t.get(k) is None for k in ("min", "typ", "max")):
        return f"{t['text']}" + (f"   (unit {t['unit']})" if t.get("unit") else "")
    vals = " / ".join(one(k) for k in ("min", "typ", "max"))
    return f"{vals} {t.get('unit', '')}".strip() + (f"   {t['text']}" if t.get("text") else "")


def cmd_show_table(name, title):
    folder, _ = find(name)
    rows = review_rows(folder)
    title, keys = pick_table(folder, title, rows)
    ctx = table_context(folder)
    plan = dict(table_plan(keys, rows, ctx, used_keys(folder, used_scores())))
    data = read_toml(folder / "component.toml")
    print(f"== {folder.name} table \"{title}\"  {len(keys)} rows  hash {table_hash(keys, rows)}  "
          f"table mark covers {sum(w is None for w in plan.values())}")
    if ctx["why"]:
        print(f"datasheet: {ctx['why']}; no page evidence, so no table mark")
    print("key | state | symbol | conditions | min / typ / max unit | table_xcheck | table mark")
    for key in sorted(keys, key=lambda k: plan[k] is None):
        if key.startswith("variant."):
            _, v, k = key.split(".", 2)
            t = variants_of(folder)[v]["param"][k]
        else:
            t = data["param"][key]
        print(f"{key} | {rows[key]['state']} | {t.get('symbol', '')} | {t.get('conditions', '')} | "
              f"{fmt_values(t)} | {'-' if ctx['why'] else verdict_of(key, ctx)[0]} | "
              f"{'MARK' if plan[key] is None else 'SKIP: ' + plan[key]}")
    if ctx["why"]:
        return 0
    out_dir = ROOT / "out" / "review" / folder.name
    out_dir.mkdir(parents=True, exist_ok=True)
    doc, _ = D.build(str(ctx["pdf"]), str(out_dir), False, False)
    done = set()
    for key in keys:
        page = cited_page(rows[key]["cite"], ctx)
        if page and page[0] not in done:
            done.add(page[0])
            png = out_dir / f"table-{slug(re.sub(r'^table\s+', '', title, flags=re.I))}-p{page[1]}.png"
            print(f"page p.{page[1]} (PDF p.{page[0]}): "
                  + crop(ctx["pdf"], ctx["pages"], doc, page[0], rows[key]["cite"], png))
    return 0


def cmd_show(refs):
    if "--table" in refs:
        i = refs.index("--table")
        if i != 1 or len(refs) != 3:
            print('usage: python -m eda.review show <Value> --table "<title>"')
            return 2
        return cmd_show_table(refs[0], refs[2])
    for ref in refs:
        try:
            rq = req_ref(ref)
            if rq:
                d, rid = rq
                r = req_rows(d)[rid]
                print(f"== {d.name}:{rid}  {r['state']}  hash {r['hash'][:12]}  mark {r['mark'] or '-'}")
                print(req_text(d, rid))
                print("\n".join(req_evidence(d, rid)))
                print()
                continue
            folder, key = resolve(ref)
        except KeyError as e:
            print(f"FAIL: {e.args[0]}")
            return 2
        r = review_rows(folder)[key]
        print(f"== {folder.name}:{key}  {r['state']}  hash {r['hash'][:12]}  mark {r['mark'] or '-'}")
        print(table_text(folder, key))
        if r["kind"] == "row":
            data = read_toml(folder / "component.toml")
            row = data.get("param", {}).get(key) or {}
            if key.startswith("variant."):
                _, v, k = key.split(".", 2)
                row = variants_of(folder)[v]["param"][k]
            print("\n".join(evidence(folder, key, row, ROOT / "out" / "review" / folder.name)))
        print()
    return 0


# ---------------------------------------------------------------- sheet

PER_SHEET = 6
_PDFS = {}  # pdf path -> {"pages", "printed", "doc"}, read once per process
_CHECKS = {}  # (pdf, toml) -> {key: (status, why)}


def pdf_info(pdf):
    if pdf not in _PDFS:
        rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", str(pdf), "-"])
        pages = D.parse_bbox(xhtml) if rc == 0 else []
        out_dir = ROOT / "out" / "review" / "_index" / Path(pdf).stem
        out_dir.mkdir(parents=True, exist_ok=True)
        _PDFS[pdf] = {"pages": pages, "printed": D.printed_pages(pages)[0] if pages else {},
                      "doc": D.build(str(pdf), str(out_dir), False, False)[0] if pages else {}}
    return _PDFS[pdf]


def row_page(folder, row):
    """(pdf, PDF page number, printed page or None) of a row's cite, or (None, None, why)."""
    info = read_toml(folder / "component.toml")["part"]
    m = CITE_RE.match(row.get("cite", ""))
    if not m:
        return None, None, "cite is not 'DS p.<n>, ...'"
    pdf = ROOT / "docs" / "datasheets" / m[3] if m[3] else ROOT / info.get("datasheet_file", "docs/datasheets/-")
    if D.check_file(str(pdf)):
        return None, None, f"datasheet {pdf.relative_to(ROOT)} not on this machine (run eda.fetch)"
    pi = pdf_info(pdf)
    if m[1]:
        pn = int(m[2])
    else:
        hits = [p for p, n in pi["printed"].items() if n == int(m[2])]
        pn = hits[0] if len(hits) == 1 else None
        if not pi["printed"]:  # a sheet that prints no page numbers: its page n is PDF page n
            pn = int(m[2])
        offsets = {p - n for p, n in pi["printed"].items()}
        if not hits and len(offsets) == 1 and int(m[2]) + min(offsets) not in pi["printed"]:
            pn = int(m[2]) + offsets.pop()  # a page that prints no number (TI's package pages) counts on from the numbered ones
    if not pn or not 1 <= pn <= len(pi["pages"]):
        return None, None, f"cited p.{m[2]} not found once in {pdf.name}"
    return pdf, pn, pi["printed"].get(pn)


def _num_tokens(v):
    """Ways a stored number can be printed."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return set()
    out = {f"{v:g}", str(v), f"{abs(v):g}", f"\u00b1{abs(v):g}", f"+/-{abs(v):g}"}
    if float(v).is_integer():
        out.add(str(int(v)))
    for s in list(out):
        if s.startswith("0."):
            out.add(s[1:])
    return out


def find_row_lines(lines, row):
    """The visual lines (T.y_lines of a page) that hold a row: [(index, line)] of the best score (ties kept), []
    when none scores enough. A line scores 3 for the row's symbol (2 for the row's name instead), 3 for a part number the
    cite names (a table with one line per part: "XAL6060-682ME_") and 2 for each stored number it prints; it needs 3, or 2
    with two words of the cite's last part or the row's name."""
    sym = re.sub(r"\s+", "", T.norm_minus(row.get("symbol", ""))).lower()
    nums = set().union(*(_num_tokens(row.get(k)) for k in ("min", "typ", "max")))
    name = re.sub(r"\s+", " ", row.get("name", "").lower())
    hint = {x for x in re.split(r"[\s,()]+", (row.get("cite", "").split(",")[-1] + " " + name).lower()) if len(x) > 2}
    parts = {w.strip("_").lower() for w in re.split(r"[\s,()]+", row.get("cite", ""))
             if len(w) >= 6 and "-" in w and re.search(r"[A-Za-z]", w) and re.search(r"\d", w)}
    # "SMBJ43A row": the part number the cite names by its row, with or without a hyphen
    parts |= {m.lower() for m in re.findall(r"\b([A-Za-z]+\d[\w.-]*)\s+row\b", row.get("cite", "")) if len(m) >= 5}
    scored = []
    for i, ln in enumerate(lines):
        toks = [T.norm_minus(w[4].replace("\u2010", "-").replace("\u2011", "-")).strip(",;:") for w in ln["words"]]
        joined = "".join(toks).lower()
        s = 0
        if len(sym) >= 2 and (sym in (t.lower() for t in toks) or joined.startswith(sym) or (len(sym) >= 4 and sym in joined)):
            s += 3
        elif name and len(name) >= 8 and name.split(",")[0] in " ".join(toks).lower():
            s += 2
        named = bool(parts) and any(t.strip("_").lower() in parts for t in toks)
        if named:
            s += 3
        s += 2 * len({t for t in toks if t in nums or t.lstrip("+-") in nums})
        common = len({x.lower() for x in toks} & hint)
        if s >= 3 or (s >= 2 and common >= 2):  # words of the cite's last part and the row's name break ties
            s = max(s, 3) + 0.1 * min(5, common)
            scored.append((s + (100 if named else 0), i, ln))  # the line of the part the cite names beats any other
    if not scored:
        return []
    best = max(s for s, _, _ in scored)
    return [(i, ln) for s, i, ln in scored if s == best]


HEADER_WORDS = {"min", "min.", "typ", "typ.", "max", "max.", "unit", "units", "symbol", "parameter", "parameters",
                "value", "values", "conditions", "condition", "rating", "ratings", "char.", "item", "test"}


def header_line(lines, i):
    """Index of the nearest line above line i that reads as a table's column header (two header words), or None."""
    for j in range(i - 1, max(-1, i - 40), -1):
        if len({w[4].lower().strip(":") for w in lines[j]["words"]} & HEADER_WORDS) >= 2:
            return j
    return None


TALL = 200  # points: a label cell taller than this (one symbol over half a page) does not set how much of the table is shown


def cell_crop(pdf, pn, row):
    """(image, how, hit) of a row in a fully ruled table: the header, then whole rows as far as the row's label cells reach, its value cells
    outlined thick and its label cells thin; None when eda.extract.grid does not find the row's cells. hit: see row_crop."""
    from . import sheet as S
    pages = pdf_info(pdf)["pages"]
    page = pages[pn - 1]
    rules = G.page_rules(str(pdf), pn)
    at = rules and G.locate(row, [w for ln in page["lines"] for w in ln["words"]], page["lines"], rules, pages[pn - 2]["lines"] if pn > 1 else None)
    if not at:
        return None
    x0, top, x1, _ = at["table"]["bbox"]
    short = [c["box"] for c in at["values"] + at["labels"] if c["box"][3] - c["box"][1] <= TALL] or [c["box"] for c in at["values"]]
    y0, y1 = min(b[1] for b in short), max(b[3] for b in short)
    dpi, s, parts = 150, 150 / 72, []
    if y0 - at["head"] <= 40:
        y0 = top - 18                                          # the header is close: one piece, with the table's title
    else:
        parts.append(S.render(pdf, pn, (x0 - 4, top - 18, x1 + 4, at["head"] + 1), dpi))
    img = S.render(pdf, pn, (x0 - 4, y0 - 1, x1 + 4, y1 + 1), dpi)
    if not img:
        return None
    for cs, t in ((at["labels"], 1), (at["values"], 4)):
        for c in cs:
            b = c["box"]
            S.outline(img, ((b[0] - x0 + 5) * s, (b[1] - y0 + 2) * s, (b[2] - x0 + 3) * s, (b[3] - y0) * s), t=t)
    text = " / ".join(c["text"] for c in at["values"])
    how = f"cell found: '{text}'" + (f"; DIFFERS from the stored {', '.join(at['differs'])}" if at["differs"] else "")
    return S.stack(parts + [img], gap=3), how, {"found": "exact cell", "text": text, "differs": at["differs"], "more": False}


FIGURE_PT = 290  # points below a figure's title line that hold the graph and its caption


def figure_title(cite):
    """The figure label a curve row's cite names ("Diagram 9", "Figure 6-3"), or None."""
    m = re.search(r"\b((?:Diagram|Figure|Fig\.)\s*[\w.-]*\d)", str(cite))
    return m.group(1) if m else None


def figure_line(lines, label):
    """Index of the one page line holding the figure label as a whole word ("Diagram 9" not "Diagram 90"), else None."""
    want = re.compile(re.escape(label).replace(r"\ ", r"\s*") + r"(?![\w.])", re.I)
    hits = [i for i, ln in enumerate(lines) if want.search(" ".join(w[4] for w in ln["words"]))]
    return hits[0] if len(hits) == 1 else None


def curve_x(conditions):
    """The x of a curve row: the number of the last "<name> = <number>" in its conditions ("...; VDS = 12 V" gives 12), or None."""
    hits = re.findall(r"=\s*(-?\d+(?:\.\d+)?)", str(conditions))
    return float(hits[-1]) if hits else None


def curve_point(pdf, pn, label, row):
    """(x, y) in page points where the row's stored value stands on its cited graph (x from its conditions, y its typ, min or max),
    or None when the graph, its scales or the numbers are not found."""
    from .extract import curves as C
    x = curve_x(row.get("conditions", ""))
    y = next((row[k] for k in ("typ", "min", "max") if isinstance(row.get(k), (int, float))), None)
    if x is None or y is None:
        return None
    want = re.compile(re.escape(label).replace(r"\ ", r"\s*") + r"(?![\w.])", re.I)
    gs = [g for g in C.graphs(str(pdf), pn) if want.search(g["caption"]) and g["x"] and g["y"]]
    if len(gs) != 1 or (gs[0]["y"][2] and y <= 0) or (gs[0]["x"][2] and x <= 0):
        return None
    px, py = C.place(gs[0]["x"], x), C.place(gs[0]["y"], y)
    x0, y0, x1, y1 = gs[0]["frame"]
    return (px, py) if x0 <= px <= x1 and y0 <= py <= y1 else None  # off its graph: a caption put on the wrong graph, or axes the other way


def figure_crop(pdf, pn, row):
    """(image, how, hit) of a curve row: its cited figure from the title line down through the graph, the title outlined, full width
    (a page prints figures side by side); the whole page when the title is not found once. A curve's numbers are not on the page as
    text, so hit["found"] is "figure" and the row is compared by eye."""
    from . import sheet as S
    page = pdf_info(pdf)["pages"][pn - 1]
    lines = T.y_lines(page)
    label = figure_title(row.get("cite", ""))
    i = figure_line(lines, label) if label else None
    if i is None:
        img = S.render(pdf, pn, [0, 0, page["w"], page["h"]], dpi=130)
        return img, "curve: figure title not found; the whole page shown", {"found": "not found", "text": "", "differs": [], "more": False}
    ln = lines[i]
    y0, dpi = max(0, ln["y0"] - 4), 150
    img = S.render(pdf, pn, (0, y0, page["w"], min(page["h"], ln["y0"] + FIGURE_PT)), dpi)
    if img:
        s = dpi / 72
        # outline the cited figure's title: from its label to the next figure label on the line, or the line's end
        ws = ln["words"]
        start = next((k for k, w in enumerate(ws) if label.split()[0].lower() in w[4].lower()
                      and re.search(re.escape(label.split()[-1]) + r"\b", " ".join(x[4] for x in ws[k:k + 2]))), 0)
        end = next((k for k in range(start + 2, len(ws)) if ws[k][4].lower().startswith(label.split()[0].lower())), len(ws))
        S.outline(img, ((ws[start][0] - 3) * s, (ln["y0"] - y0 - 2) * s, (ws[end - 1][2] + 3) * s, (ln["y1"] - y0 + 2) * s))
        pt = curve_point(pdf, pn, label, row)
        if pt and ln["y1"] < pt[1] < ln["y0"] + FIGURE_PT:  # the graph under this title, not one above it
            S.circle(img, pt[0] * s, (pt[1] - y0) * s, 9, t=2)
    return img, f"curve: figure '{label}' shown; compare the reading by eye", {"found": "figure", "text": label, "differs": [], "more": False}


def row_crop(pdf, pn, row):
    """(image, how, hit) for one row: its cells in a ruled table, else header strip and the row's line outlined, or the whole table / page.
    hit: {"found": exact cell / line / whole page / not found, "text": the cell or line, "differs": [keys a cell prints otherwise], "more"}."""
    from . import sheet as S
    if row.get("curve"):
        return figure_crop(pdf, pn, row)
    found = cell_crop(pdf, pn, row)
    if found:
        return found
    pi = pdf_info(pdf)
    page = pi["pages"][pn - 1]
    want = re.sub(r"\s+", " ", row.get("cite", "").lower())
    boxes = [h for it in pi["doc"].get("items", []) for h in it["hits"]
             if h["pdf_page"] == pn and re.sub(r"\s+", " ", h["title"].lower()) in want]
    table = boxes[0]["table_bbox"] if len(boxes) == 1 else None
    xs = [ln["x0"] for ln in page["lines"]], [ln["x1"] for ln in page["lines"]]
    x0, x1 = (table[0], table[2]) if table else (max(0, min(xs[0]) - 6), min(page["w"], max(xs[1]) + 6))
    lines = T.y_lines(page)
    hits = find_row_lines(lines, row)
    if not hits or len(hits) > 3:
        box = [x0, table[1], x1, min(page["h"], table[1] + 420)] if table else [0, 0, page["w"], page["h"]]
        img = S.render(pdf, pn, box, dpi=150 if table else 130)
        why = "row line not found" if not hits else f"{len(hits)} lines match equally"
        found = "not found" if not hits else "whole page"
        return img, f"{why}; {'the table' if table else 'the whole page'} shown", {"found": found, "text": "", "differs": [], "more": bool(hits)}
    ids = [i for i, _ in hits]
    lh = max(ln["y1"] - ln["y0"] for _, ln in hits)
    # one whole visual line of context above and below, never a line cut in half
    ry0 = lines[min(ids) - 1]["y0"] - 2 if min(ids) > 0 else hits[0][1]["y0"] - lh
    ry1 = lines[max(ids) + 1]["y1"] + 2 if max(ids) + 1 < len(lines) else hits[-1][1]["y1"] + lh
    head = T.head_for(T.find_headers(page), hits[0][1]["ymid"])
    word_head = header_line(lines, min(ids))
    if head:
        hy0, hy1 = head["y0"] - 1.4 * lh, head["y1"] + 0.3 * lh
    elif word_head is not None:
        hy0 = lines[max(0, word_head - 1)]["y0"] - 2
        hy1 = lines[word_head]["y1"] + 2
    elif table:
        hy0, hy1 = table[1], table[1] + 4 * lh
    else:
        hy0 = hy1 = None
    dpi, s = 150, 150 / 72
    parts = []
    if hy0 is not None and ry0 - hy1 <= 6 * lh:  # header close above: one continuous crop
        ry0 = min(ry0, hy0)
    elif hy0 is not None and hy1 < ry0:
        parts.append(S.render(pdf, pn, (x0, hy0, x1, hy1), dpi))
    img = S.render(pdf, pn, (x0, ry0, x1, ry1), dpi)
    if img:
        for _, ln in hits:
            S.outline(img, ((ln["words"][0][0] - x0 - 3) * s, (ln["y0"] - ry0 - 2) * s,
                            (max(w[2] for w in ln["words"]) - x0 + 3) * s, (ln["y1"] - ry0 + 2) * s))
    parts.append(img)
    text = " ".join(w[4] for w in hits[0][1]["words"])
    how = f"line found: '{text[:70]}'" + (f" (and {len(hits) - 1} more)" if len(hits) > 1 else "")
    cols = column_check(lines[word_head]["words"], hits[0][1]["words"], row) if word_head is not None and len(hits) == 1 else None
    return S.stack(parts, gap=3), how, {"found": "line", "text": text, "differs": [], "more": len(hits) > 1, "cols": cols}


_COLUMN = {"min": ("min", "minimum"), "typ": ("typ", "typical", "nom", "nominal"), "max": ("max", "maximum")}


def column_check(header, words, row):
    """"OK (columns)" or "DIFF (columns: <keys>)" of a row's stored min, typ and max against the numbers on its line, each number put in
    the MIN, TYP (or NOM) or MAX column whose header word its centre stands nearest, by the words' places on the page; None when the
    header does not print all three, a number stands outside the columns' reach, or a stored value is not a plain number. A number
    left of the MIN column by more than half a column step (a condition column) is not read."""
    at = {}
    for w in header:
        t = w[4].lower().strip(":.,()")
        for k, names in _COLUMN.items():
            if t in names and k not in at:
                at[k] = (w[0] + w[2]) / 2
    if len(at) != 3 or not at["min"] < at["typ"] < at["max"]:
        return None
    if any(row.get(k + "_ref") or (row.get(k) is not None and not isinstance(row.get(k), (int, float))) for k in _COLUMN):
        return None
    step = min(at["typ"] - at["min"], at["max"] - at["typ"])
    got = {}
    for w in words:
        v = _printed_numbers(w[4])
        if len(v) != 1 or not re.fullmatch(r"[-+\u2212\u2013]?\d*\.?\d+", T.norm_minus(w[4]).replace(",", "")):
            continue
        c = (w[0] + w[2]) / 2
        if c < at["min"] - step / 2 or c > at["max"] + step / 2:
            continue                                        # a condition or unit column, not a limit
        k = min(at, key=lambda k: abs(at[k] - c))
        if k in got:
            return None                                     # two numbers under one header: not a plain limit line
        got[k] = v[0]
    same = lambda a, b: abs(a - b) <= 1e-9 * max(1.0, abs(a))  # noqa: E731
    bad = [k for k in _COLUMN if (row.get(k) is None) != (k not in got) or (k in got and not same(float(row[k]), got[k]))]
    return f"DIFF (columns: {', '.join(bad)})" if bad else "OK (columns)"


# a number that states a test condition: after "=", "<", ">" or "at" ("VIN = 12 V", "at 25 degC", "TA = -40 to 125 degC")
_COND = re.compile(r"(?:[=<>\u2264\u2265]|(?<![A-Za-z])at(?![A-Za-z]))\s*(?:\u00b1\s*|[-+])?\d*\.?\d+"
                   r"(?:\s*[A-Za-z\u00b0\u00b5\u03bc\u2126\u03a9\u2103]{0,4}\s*(?:to|\.\.)\s*[-+]?\d*\.?\d+)?", re.I)


def _number_tokens(text):
    """[(values, is in a test condition)] of the numbers a datasheet line or cell prints, in printed order: "1,000" is 1000, "4,04" is
    4.04, a hyphen after a digit is a range and no sign, and a plus-minus number counts with both signs (the minus first)."""
    t = T.norm_minus(text).replace("\u2010", "-").replace("\u2011", "-").replace("+/-", "\u00b1")
    t = re.sub(r"(\d),(\d{3})(?!\d)", r"\1\2", t)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    spans = [m.span() for m in _COND.finditer(t)]
    out = []
    for m in re.finditer(r"(?<![A-Za-z_\d.])(\u00b1\s*|[-+])?(\d*\.?\d+)", t):
        sign, v = (m[1] or "").strip(), float(m[2])
        values = [-v, v] if sign == "\u00b1" else [-v if sign == "-" else v]
        out.append((values, any(a <= m.start(2) < b for a, b in spans)))
    return out


def _printed_numbers(text):
    """The numbers a datasheet line or cell prints, in printed order (_number_tokens)."""
    return [v for values, _ in _number_tokens(text) for v in values]


def _value_numbers(text, conditions):
    """The printed numbers of a line without those that are test conditions: the ones in a condition pattern, and for each number of the
    row's own conditions text the leftmost occurrence on the line not already taken."""
    tokens = _number_tokens(text)
    keep = [not cond for _, cond in tokens]
    taken = [values for values, cond in tokens if cond]
    for values, _ in _number_tokens(conditions):
        had = next((x for x in taken if set(x) & set(values)), None)
        if had is not None:
            taken.remove(had)
            continue
        i = next((i for i, (x, _) in enumerate(tokens) if keep[i] and set(x) & set(values)), None)
        if i is not None:
            keep[i] = False
    return [v for (values, _), k in zip(tokens, keep) if k for v in values]


def _two_rows(symbol, text):
    """True when the line prints the row's symbol twice as a label (not as a condition, "VIN = 12 V"): two rows share the line."""
    sym = re.sub(r"\s+", "", symbol or "")
    if len(sym) < 3:
        return False
    pat = r"(?<![A-Za-z0-9])" + r"\s*".join(map(re.escape, sym)) + r"(?![A-Za-z0-9_(])(?!\s*[=<>\u2264\u2265])"
    return len(re.findall(pat, text, re.I)) > 1


def row_match(row, hit):
    """"OK", "DIFF (<keys>)" or "UNSURE: <why>" of a stored row's numbers against the numbers of what row_crop found, whatever the
    cross-check says. UNSURE only when nothing exact was found, the line does not say which number is which, or it prints a stored
    number only as a test condition."""
    if hit["found"] == "figure":
        return "BY EYE: curve reading"
    if hit["found"] not in ("exact cell", "line"):
        return "UNSURE: row not located"
    if hit["more"]:
        return "UNSURE: several lines match"
    if hit["found"] == "exact cell":
        return f"DIFF ({', '.join(hit['differs'])})" if hit["differs"] else "OK"
    if hit.get("cols"):                                     # each number placed under its column header by position: that decides
        return hit["cols"]
    if any(row.get(k + "_ref") for k in ("min", "typ", "max")):
        return "UNSURE: stated against a pin"
    nums = {k: float(row[k]) for k in ("min", "typ", "max") if isinstance(row.get(k), (int, float))}
    squash = lambda t: re.sub(r"\s+", "", t).lower()  # noqa: E731
    if not nums:
        return "OK" if row.get("text") and squash(row["text"]) in squash(hit["text"]) else "UNSURE: no number to compare"
    seen = _printed_numbers(hit["text"])
    same = lambda a, b: abs(a - b) <= 1e-9 * max(1.0, abs(a))  # noqa: E731
    differs = [k for k, v in nums.items() if not any(same(v, p) for p in seen)]
    if differs:
        return f"DIFF ({', '.join(differs)})"
    seen = _value_numbers(hit["text"], str(row.get("conditions", "")))
    if any(not any(same(v, p) for p in seen) for v in nums.values()):
        return "UNSURE: number also a condition"
    if _two_rows(row.get("symbol"), hit["text"]):
        return "UNSURE: two rows on one line"
    rest = iter(seen)
    if not all(any(same(v, p) for p in rest) for v in nums.values()):
        return "UNSURE: numbers not in min/typ/max order"
    return "OK"


def short_verdict(verdict, why):
    """The xcheck column: AGREE, DISAGREE, UNSURE, "not independent", "not checked" or "-" (no page)."""
    return next((s for s in ("not independent", "not checked") if verdict == "UNSURE" and why.startswith(s)), verdict)


def region_crop(pdf, pn, cite, height=650):
    """The cited table of a page from its title down (height points), or the whole page; (image, how)."""
    from . import sheet as S
    pi = pdf_info(pdf)
    page = pi["pages"][pn - 1]
    want = re.sub(r"\s+", " ", cite.lower())
    boxes = [h for it in pi["doc"].get("items", []) for h in it["hits"]
             if h["pdf_page"] == pn and re.sub(r"\s+", " ", h["title"].lower()) in want]
    if len(boxes) == 1:
        b = boxes[0]["table_bbox"]
        return S.render(pdf, pn, (b[0], b[1], b[2], min(page["h"], b[1] + height)), 150), "table"
    return S.render(pdf, pn, (0, 0, page["w"], page["h"]), 130), "whole page"


def sheet_row(folder, key):
    """(label lines, image, how, summary) of one [param] row; summary is ("row", ours, datasheet, match, xcheck, found)."""
    data = read_toml(folder / "component.toml")
    row = data.get("param", {}).get(key) or {}
    if key.startswith("variant."):
        _, v, k = key.split(".", 2)
        row = variants_of(folder)[v]["param"][k]
    pdf, pn, extra = row_page(folder, row)
    why = ""
    if pdf is None:
        img, how, verdict, hit = None, extra, "-", {"found": "not found", "text": "", "differs": [], "more": False}
    else:
        img, how, hit = row_crop(pdf, pn, row)
        ck = (pdf, folder / "component.toml")
        if ck not in _CHECKS:
            # the PDF the row's cite names (the datasheet or a second sheet): only rows that cite it are looked up here
            _CHECKS[ck] = {k: (s, w) for k, s, w in T.check_rows(str(pdf), str(folder / "component.toml"))[0]}
        verdict, why = _CHECKS[ck].get(key, ("UNSURE", "not checked"))
    label = [f"{folder.name}:{key}   {review_rows(folder)[key]['state']}   {row.get('symbol', '')} {row.get('name', '')}".rstrip(),
             f"stored: {fmt_values(row)}" + (f"   conditions: {row['conditions']}" if row.get("conditions") else ""),
             f"xcheck: {verdict}   {row.get('cite', '')}"]
    if not how.startswith(("line found", "cell found", "curve: figure '")) or "more)" in how or "DIFFERS" in how:
        label.append(("NO CROP: " if not img else "NOTE: ") + how)
    return label, img, how, ("row", ours_text(row), hit["text"] or "-", row_match(row, hit), short_verdict(verdict, why), hit["found"])


def ours_text(row):
    """Our row as the sheet's table shows it: its symbol and conditions first, so a table that prints one symbol twice (T1 under
    SMI and under MII timing) says which line the row is, then the stored values."""
    cond = str(row.get("conditions", "")).strip()
    head = " ".join(x for x in (str(row.get("symbol", "")).strip(), f"({cond[:40]}{'...' if len(cond) > 40 else ''})" if cond else "") if x)
    return f"{head}: {fmt_values(row)}" if head else fmt_values(row)


def pins_summary(total, table, extra=()):
    """One line: the pin table check's result. table is pin_table_check's (rows, differences), or None when it could not run."""
    if table is None:
        return f"{total} pins: pin-table check not run (no cited page): UNSURE, compare by eye"
    unread = [n for n, d in table[1].items() if d == ["row not read on the cited page"]]
    bad = [f"pin {n}: {'; '.join(d)}" for n, d in table[1].items() if n not in unread] + list(extra)
    wrong = {n for n in table[1] if n not in unread}
    if len(unread) == total:
        return f"{total} pins, the script's pin-table check read none of them: UNSURE, compare every pin by eye"
    out = f"{total} pins, {total - len(wrong) - len(unread)} match the pin table"
    if unread:
        out += f", {len(unread)} not read by the script (UNSURE: {', '.join(unread[:12])}{', ...' if len(unread) > 12 else ''})"
    return out + ", mismatches: " + (" | ".join(bad) if bad else "none")


PIN_PAGES = 2  # a pin table over more pages than this is shown by the maker's pinout drawing, a side at a time


def pinout_page(pages, pins):
    """(page number, box of its pins) of the one page that prints every pin's number and name (the pinout drawing of a many-pin
    package), or None when no page or several do: each number at least once, each name at least as often as we store it."""
    names, numbers = Counter(p["name"] for p in pins), {p["number"] for p in pins}
    hits = []
    for n, page in enumerate(pages, 1):
        words = [w for ln in page["lines"] for w in ln["words"]]
        printed = Counter(w[4] for w in words)
        if not (names - printed) and not (numbers - set(printed)):
            at = [w for w in words if w[4] in names]
            hits.append((n, (max(0, min(w[0] for w in at) - 25), max(0, min(w[1] for w in at) - 25),
                             min(page["w"], max(w[2] for w in at) + 25), min(page["h"], max(w[3] for w in at) + 25))))
    return hits[0] if len(hits) == 1 else None


def pin_side(page, box, pins):
    """(turned, box of the strip, [(pin, place along the side, printed name)]) of pins on one side of a pinout drawing, or None when a
    number is not printed once inside the drawing or the pins are not on one side. The printed name is the pin name standing in the
    number's own line, read by position. turned: the side's text runs upwards (top and bottom sides)."""
    words = [w for ln in page["lines"] for w in ln["words"] if box[0] <= w[0] and w[2] <= box[2] and box[1] <= w[1] and w[3] <= box[3]]
    mid = lambda w, i: (w[i] + w[i + 2]) / 2  # noqa: E731
    at = [[w for w in words if w[4] == p["number"]] for p in pins]
    if any(len(a) != 1 for a in at):
        return None
    nums = [a[0] for a in at]
    spread = [max(mid(w, i) for w in nums) - min(mid(w, i) for w in nums) for i in (0, 1)]
    if min(spread) > 8:
        return None
    turned = spread[1] < spread[0]
    i, j = (0, 1) if turned else (1, 0)                       # i runs along the side, j across it
    found, out = [], []
    for p, n in zip(pins, nums):
        line = [w for w in words if w is not n and re.search("[A-Za-z]", w[4]) and abs(mid(w, i) - mid(n, i)) < 2]
        name = min(line, key=lambda w: max(w[j] - n[j + 2], n[j] - w[j + 2]), default=None)
        found += [n] + ([name] if name else [])
        out.append((p, mid(n, i), name[4] if name else "-"))
    pad = 6
    strip = tuple(min(w[k] for w in found) - pad for k in (0, 1)) + tuple(max(w[k] for w in found) + pad for k in (2, 3))
    return turned, strip, out


def pin_sides(folder):
    """(pdf, page number, [side of pin_side]) of a part whose pin table runs over more than PIN_PAGES pages and whose maker draws every pin
    in one pinout drawing, cut where the pins turn a corner; None for any other part."""
    pins = read_toml(folder / "component.toml").get("pin", [])
    where = {row_page(folder, {"cite": p.get("cite", "").split(";")[0]})[:2] for p in pins}
    if len(where) <= PIN_PAGES or len({pdf for pdf, _ in where}) != 1 or None in next(iter(where)):
        return None
    pdf = next(iter(where))[0]
    pages = pdf_info(pdf)["pages"]
    drawing = pinout_page(pages, pins)
    sides, left = [], pins
    while drawing and left:
        page = pages[drawing[0] - 1]
        n = 0
        while n < len(left) and pin_side(page, drawing[1], left[:n + 1]):
            n += 1
        if not n:
            return None
        sides.append(pin_side(page, drawing[1], left[:n]))
        left = left[n:]
    return (pdf, drawing[0], sides) if sides else None


def pin_table_check(folder, pdf):
    """(rows, differences) of eda.extract.pin_grid for every pin of a part, each page's ruling lines read side by side."""
    data, info = read_toml(folder / "component.toml"), pdf_info(pdf)
    page_of = {p["number"]: row_page(folder, {"cite": p.get("cite", "").split(";")[0]})[1] for p in data["pin"]}
    need = sorted({n for n in page_of.values() if n})
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as ex:
        rules = dict(zip(need, ex.map(lambda n: G.page_rules(str(pdf), n), need)))
    return PG.check(data["pin"], data["part"].get("package"), lambda p: page_of[p["number"]],
                    lambda n: [w for ln in info["pages"][n - 1]["lines"] for w in ln["words"]], rules.get)


def sheet_side(folder, pdf, pn, side, table, total):
    """(label lines, image, how) of the pins on one side: the maker's pinout drawing with our pin on the same line, to its right, and the
    type its pin table prints."""
    from . import sheet as S
    turned, strip, rows = side
    read, bad = table
    dpi, along, black = 300, 0 if turned else 1, "0 0 0"
    img = S.render(pdf, pn, strip, dpi)
    img = S.rotate_cw(img) if turned else img
    text = []
    for p, at, _ in rows:
        row = read.get(p["number"])
        text.append((at - strip[along], [(4, f"{p['number']}  {p['name']}", S.DIM_RGB), (72, p["type"], S.DIM_RGB),
                                         (112, f"{row['type']} {(row['structure'] or '').strip('-')}" if row else "not read", black)]))
    ours = S.column_image(text, 170, strip[along + 2] - strip[along], dpi)
    first, last = rows[0][0]["number"], rows[-1][0]["number"]
    names = [f"{p['number']}: {p['name']} / {seen}" for p, _, seen in rows if seen != p["name"]]
    table_bad = [f"pin {p['number']} {p['name']}: {'; '.join(bad[p['number']])}" for p, _, _ in rows if p["number"] in bad]
    label = [f"{folder.name}:pins   {review_rows(folder)['pins']['state']}   pins {first} to {last} of {total}   (red: ours; black: the datasheet)",
             f"names against the pinout drawing, p.{pdf_info(pdf)['printed'].get(pn, pn)}: {', '.join(names) or 'all ' + str(len(rows)) + ' match'}",
             f"by script, name, type, I/O structure and function names against the pin table: {len(rows) - len(table_bad)} of {len(rows)} match"]
    label += ["   differs: " + t for t in table_bad]
    how = f"pins {first}-{last} | pinout drawing: {len(names)} differ | pin table: {len(table_bad)} differ"
    mine = {p["number"] for p, _, _ in rows}
    summary = pins_summary(len(rows), (read, {n: d for n, d in bad.items() if n in mine}), [f"name on the drawing {t}" for t in names])
    return label, S.beside(img, ours), how + "".join(f" | {t}" for t in names + table_bad), ("pins", f"pins {first} to {last}: {summary}")


def sheet_pins(folder):
    """(label lines, image, how, summary) of the pin table: the stored pins over the cited pin table page(s), at most PIN_PAGES of them."""
    from . import sheet as S
    pins = read_toml(folder / "component.toml").get("pin", [])
    cells = [f"{p['number']} {p['name']} ({p['type']})" for p in pins]
    label = [f"{folder.name}:pins   {review_rows(folder)['pins']['state']}   {len(pins)} pins as stored:"]
    label += ["   ".join(cells[i:i + 6]) for i in range(0, len(cells), 6)]
    pages, imgs, hows = {}, [], []
    for p in pins:
        cite = p.get("cite", "").split(";")[0]
        pdf, pn, _ = row_page(folder, {"cite": cite})
        if pdf is not None:
            pages.setdefault((pdf, pn), cite)
    for (pdf, pn), cite in list(pages.items())[:PIN_PAGES]:
        img, how = region_crop(pdf, pn, cite)
        imgs.append(img)
        hows.append(f"p.{pn} {how}")
    if len(pages) > PIN_PAGES:
        label.append(f"NOTE: {PIN_PAGES} of the pin table's {len(pages)} pages shown")
    how = "pin table: " + ", ".join(hows) if hows else "no cited pin table page on this machine"
    if not hows:
        label.append("NO CROP: " + how)
    table = pin_table_check(folder, next(iter(pages))[0]) if pages and len({p for p, _ in pages}) == 1 else None
    return label, S.stack(imgs, gap=3) if imgs else None, how, ("pins", pins_summary(len(pins), table))


def land_area(page, values):
    """(box, word boxes) round the place on a page where these numbers are printed closest together (a land drawing with its
    dimensions), in points, or None: they never stand within half the page, or too few are printed (all but one is enough from four on)."""
    def number(t):
        t = t.strip("()[]").replace(",", ".")
        return float(t) if re.fullmatch(r"\d*\.?\d+", t) else None
    words = [(number(w[4]), w[:4]) for ln in page["lines"] for w in ln["words"]]
    spots = {v: at for v in set(values) if (at := [b for n, b in words if n == v])}
    if len(spots) < 2 or len(set(values)) - len(spots) > (len(set(values)) > 3):
        return None
    away = lambda a, b: abs(a[0] + a[2] - b[0] - b[2]) + abs(a[1] + a[3] - b[1] - b[3])  # noqa: E731
    around = lambda bs: (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))  # noqa: E731
    size = lambda b: b[2] - b[0] + b[3] - b[1]  # noqa: E731
    groups = [[min(ws, key=lambda w: away(w, a)) for ws in spots.values()] for a in min(spots.values(), key=len)]
    best = min(groups, key=lambda g: size(around(g)))
    x0, y0, x1, y1 = around(best)
    if size((x0, y0, x1, y1)) > (page["w"] + page["h"]) / 2:
        return None
    room = max(60, 0.5 * max(x1 - x0, y1 - y0))            # the drawing reaches past its outermost number
    return (max(0, x0 - room), max(0, y0 - room), min(page["w"], x1 + room), min(page["h"], y1 + room)), best


def land_closeup(data, pdf, pn, width=1000):
    """The maker's land drawing enlarged, each of the [land] rows' numbers outlined in red; None when it is not found on the page
    (a drawing with letters has its numbers in a table: the whole page shows both)."""
    from . import kicad, sheet as S
    found = land_area(pdf_info(pdf)["pages"][pn - 1], _land_values(data))
    if not found:
        box = picture_box(pdf, pn) if not pdf_info(pdf)["pages"][pn - 1]["lines"] or not any(
            f"{v:.2f}" in " ".join(w[4] for ln in pdf_info(pdf)["pages"][pn - 1]["lines"] for w in ln["words"]) for v in _land_values(data)) else None
        if not box:
            return None
        found = box, []                                    # a drawing that is a picture: its numbers are not in the text to outline
    (x0, y0, x1, y1), words = found
    dpi = min(400, int(width * 72 / (x1 - x0)))
    img = S.render(pdf, pn, (x0, y0, x1, y1), dpi)
    for w in words if img else ():
        S.outline(img, [(v - o) * dpi / 72 + d for v, o, d in zip(w, (x0, y0, x0, y0), (-6, -6, 6, 6))])
    return img


_CALLOUT = re.compile(r"(?:(\d+)X )?(?:\((R)?(\d*\.?\d+)\)|(R)?((?(1)\d*\.?\d+|(?(4)\d*\.?\d+|\d*\.\d+))))((?: (?:TYP|PKG|MIN|MAX))*)")
_WHAT = {"pad_w": "pad width", "pad_w_wide": "wide pad width", "pad_l": "pad length", "pitch": "pitch", "pad_gap": "gap between pads",
         "row_span": "row centre to row centre", "row_gap": "gap between rows", "row_outer": "outer edges of the rows", "outer_len": "outer length",
         "ep_w": "exposed pad width", "ep_l": "exposed pad length", "ep_x": "exposed pad centre x", "ep_y": "exposed pad centre y",
         "corner_w": "corner pad width", "corner_l": "corner pad length", "corner_leg": "corner pad leg width",
         "corner_x": "corner pad centre x", "corner_y": "corner pad centre y", "col_x": "side column centre x",
         "row_y": "end row centre y", "along_x": "pad centre x in the end rows", "along_y": "pad centre y in the side columns",
         "pad_radius": "lead pad corner radius", "ep_radius": "exposed pad corner radius", "mask_clear": "solder mask opening beyond the copper",
         "paste_ep_w": "paste aperture width", "paste_ep_l": "paste aperture length", "paste_ep_x": "paste aperture centre x",
         "paste_ep_y": "paste aperture centre y", "paste_ep_radius": "paste aperture corner radius"}


def callouts(page, area=None):
    """[(printed text, word box, match)] of the dimensions a drawing prints: the lines of the page's text that are nothing but
    one dimension, "[<count>X ](<number>)" or a number with a count, R or decimal point, then TYP, PKG, MIN or MAX. A bare
    whole number (a pin number) is none. area (x0, y0, x1, y1) keeps those centred inside it. A diameter sign that is not
    in the PDF's text cannot be shown."""
    out = []
    words = [w for ln in page["lines"] for w in ln["words"]]
    for ln in page["lines"]:
        text = " ".join(w[4] for w in ln["words"]).replace("( ", "(").replace(" )", ")")
        if re.fullmatch(r"\d*\.\d+\)", text):                 # '(' (and '4X') stand apart, a sign between: TI's '( 2.1)', '4X ( 0.94)'
            first = ln["words"][0]
            left = [w for w in words if w[4] == "(" and 0 <= first[0] - w[2] < 14 and abs((w[1] + w[3]) / 2 - (first[1] + first[3]) / 2) < 4]
            if left:
                count = [w for w in words if re.fullmatch(r"\d+X", w[4]) and 0 <= left[0][0] - w[2] < 10
                         and abs((w[1] + w[3]) / 2 - (first[1] + first[3]) / 2) < 4]
                text = (f"{count[0][4]} " if count else "") + "(" + text
        if re.fullmatch(r"VIA TYP", text):                      # '(<diameter>0.2) VIA TYP': the number is not in the PDF's text
            ws = [w[:4] for w in ln["words"]]
            box = (min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws))
            if not area or (area[0] <= (box[0] + box[2]) / 2 <= area[2] and area[1] <= (box[1] + box[3]) / 2 <= area[3]):
                out.append(("VIA TYP", box, None))
            continue
        text = re.sub(r"(\d) (?=\.\d)", r"\1", text)               # "0 .000", split by the PDF text
        text = re.sub(r"(\(?R) (?=\.?\d)", r"\1", text)          # "(R 0.05) TYP": TI's R stands apart from its number
        m = _CALLOUT.fullmatch(re.sub(r"(\d),(\d)", r"\1.\2", text))  # a decimal comma (Coilcraft: "4,04") reads as a point
        ws = [w[:4] for w in ln["words"]]
        box = (min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws)) if ws else None
        if m and box and (not area or (area[0] <= (box[0] + box[2]) / 2 <= area[2] and area[1] <= (box[1] + box[3]) / 2 <= area[3])):
            out.append((text, box, m))
    return out


def _ranges(numbers):
    """"1-6, 9, 21" for pad numbers."""
    out = []
    for n in sorted(set(numbers), key=lambda n: (not n.isdigit(), int(n) if n.isdigit() else 0, n)):
        if out and n.isdigit() and out[-1][1].isdigit() and int(n) == int(out[-1][1]) + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(a if a == b else f"{a}-{b}" for a, b in out)


def letter_callouts(data, page, pn, rows, dims):
    """The callout table of a drawing that prints only letters (Murata "a, b, c", numbers in a table): one line per letter, with the
    ranges of its [land] rows and our measured value. [] unless every [land] row on the page is named by a single letter that is its
    symbol, ends its cite, and stands on the page. rows: (row key, quantity, ...) of the [land] rows that cite this page."""
    from . import kicad
    words = [w for ln in page["lines"] for w in ln["words"]]
    by = {}
    for k, q, *_ in rows:
        row = data["param"][k]
        sym, last = row.get("symbol", ""), row.get("cite", "").split(",")[-1].strip()
        if not re.fullmatch(r"[A-Za-z]", sym) or last not in (sym, f"column {sym}") or q in kicad.SETS:
            return []
        by.setdefault(sym, []).append((k, q))
    at = {sym: min(((w[1], w[0]) for w in words if w[4] == sym), default=None) for sym in by}
    if not by or None in at.values():
        return []
    tol = float((data.get("land") or {}).get("tol", kicad.DEFAULT_TOL_MM))
    out = [f"callouts of the drawing on p.{pn} (letters; their numbers are in the page's table):", "maker's callout | ours | our value (mm) | check"]
    for sym in sorted(by, key=at.get):
        wants, what, shown, good = [], [], [], True
        for k, q in by[sym]:
            got = dims.get(q)
            number = isinstance(got, (int, float)) and not isinstance(got, bool)
            ok, want = kicad._passes(data["param"][k], got if number else 0.0, tol)
            good = good and number and ok
            wants += [want] if want not in wants else []
            if _WHAT.get(q, q) not in what:
                what.append(_WHAT.get(q, q))
                shown.append(f"{got:g}" if number else "not measured")
        out.append(f"{sym} = {' and '.join(wants)} | {'; '.join(what)} | {'; '.join(shown)} | {'OK' if good else 'DIFF'}")
    return out


def callout_table(folder, data, pdf, pn):
    """The label lines that put our value beside every dimension the maker's land drawing prints, or [] when its text holds
    none. A callout is compared with a [land] row whose cite is on this page and ends with the callout's text (", top",
    ", left", ... after it picks the outermost of equal texts that way), and an R callout with the pads' measured radii;
    every other one is "not compared". Order, to follow on the drawing: the text written upwards (along the top edge), left
    to right; then the level text left of the middle, top to bottom; then that right of the middle, top to bottom."""
    from . import kicad
    page = pdf_info(pdf)["pages"][pn - 1]
    titled = any(re.search(r"LAND PATTERN EXAMPLE|SOLDER PASTE EXAMPLE", " ".join(w[4] for w in ln["words"])) for ln in page["lines"])
    found = None if titled else land_area(page, _land_values(data))  # a TI example page is one drawing: every callout on it
    calls = callouts(page, found and found[0])
    fp = folder / data["part"].get("kicad_footprint", "-")
    if not fp.is_file():
        return []
    tol = float((data.get("land") or {}).get("tol", kicad.DEFAULT_TOL_MM))
    dims, mapping = {**kicad.measure(fp, tol)[0], **kicad.finish(fp)}, kicad.land_map(data) or kicad.smb_map(data, fp)
    mapping.update({q: [f"land_{q}"] for q in kicad.finish_rows(data)})
    if "corner_leg" in dims:
        mapping.setdefault("corner_leg", mapping.get("pad_w", []))
    pads, radii = kicad.pads(fp), kicad.arc_radii(fp)

    rows, borrowed = [], set()                                  # (row key, quantity, text its cite must end with, side); rows of the land page
    stencil = any(re.search(r"SOLDER PASTE EXAMPLE", " ".join(w[4] for w in ln["words"])) for ln in page["lines"])
    for q, keys in mapping.items():
        for k in keys:
            row = data["param"].get(k) or {}
            here = "cite" in row and row_page(folder, row)[:2] == (pdf, pn)
            # on a stencil page the lead apertures repeat the land's numbers: our paste on a lead pad is the pad itself
            if q not in kicad.UNITLESS + kicad.FINISH_UNITLESS and "cite" in row and (here or stencil and q not in kicad.FINISH):
                m = re.fullmatch(r"(.*?)(?:, (top|bottom|left|right))?", row["cite"])
                rows.append((k, q, m[1], m[2]))
                borrowed.update([k] if not here else [])
    letters = letter_callouts(data, page, pn, rows, dims)
    if letters or not calls:
        return letters

    outer = {"top": (1, 1), "bottom": (3, -1), "left": (0, 1), "right": (2, -1)}

    def cited(text, box, cite, side):
        if not re.search(r"(?:^|, )" + re.escape(text) + "$", cite):
            return False
        if not side:
            return True
        i, sign = outer[side]
        return sign * box[i] <= min(sign * b[i] for t, b, _ in calls if t == text) + 2

    up = lambda b: b[3] - b[1] > b[2] - b[0]                   # noqa: E731  text written upwards
    # a drawing in two units prints the inch value over the mm one: that inch line is the same dimension, compared in mm
    val = lambda m: float(m[3] or m[5])                         # noqa: E731
    inch = {}
    for t, b, m in calls:
        if m is None:
            continue
        h = b[3] - b[1]
        under = [t2 for t2, b2, m2 in calls if m2 is not None and b2 is not b and 0 < b2[1] - b[1] <= 2.5 * h and b2[0] < b[2] and b[0] < b2[2]
                 and val(m2) > val(m) and abs(val(m) * 25.4 - val(m2)) <= 0.03]
        if under:
            inch[id(b)] = under[0]

    def compare(text, box, m):
        if m is None:
            return "thermal via", "none drawn", "not read: its number is not in the PDF's text"
        if id(box) in inch:
            return f"inch: the mm callout {inch[id(box)]} under it", "-", "-"
        radius = m[2] or m[4]
        value = val(m)
        what, ours, good = [], [], True
        for k, q, cite, side in rows:
            # a zero "PKG" line is printed once for each axis, with one text: its direction says which one a set row means
            if not cited(text, box, cite, side) or (value == 0 and "PKG" in m[6] and q in ("along_x", "along_y") and up(box) != (q == "along_x")):
                continue
            row, got = data["param"][k], dims.get(q)
            if q in kicad.SETS and isinstance(got, tuple):
                near = [g for g in got if "typ" in row and abs(g - float(row["typ"])) <= tol + 1e-9]
                ok, shown = bool(near), ", ".join(f"{g:g}" for g in near or got)
            elif q in kicad.FINISH:
                ok = kicad._finish_passes(row, got, tol)[0]
                shown = f"{got:g}" if isinstance(got, (int, float)) else "none" if got is None else str(got)
            else:
                ok = isinstance(got, (int, float)) and kicad._passes(row, got, tol)[0]
                shown = f"{got:g}" if isinstance(got, (int, float)) else "not measured"
            name = ("paste on the pads = " if k in borrowed else "") + _WHAT.get(q, q)
            if name not in what:
                what.append(name)
                ours.append(shown)
            good = good and ok
        if what:                                                # a row that cites this callout: compared with its own quantity
            return "; ".join(what), "; ".join(ours), "OK" if good else "DIFF"
        if radius:
            hit = [(p[0], r) for p, rs in zip(pads, radii) for r in rs if abs(r - value) <= tol + 1e-9]
            if hit:
                names = _ranges(n for n, _ in hit)
                return f"corner radius, {'pads' if len({n for n, _ in hit}) > 1 else 'pad'} {names}", ", ".join(f"{r:g}" for r in sorted({r for _, r in hit})), "OK"
            return "corner radius", ", ".join(f"{r:g}" for r in sorted({r for rs in radii for r in rs})) or "none", "DIFF"
        return "-", "-", "not compared"

    middle = (min(b[0] for _, b, _ in calls) + max(b[2] for _, b, _ in calls)) / 2
    groups = [("written upwards, left to right", sorted((c for c in calls if up(c[1])), key=lambda c: (c[1][0], c[1][1]))),
              ("left half, top to bottom", sorted((c for c in calls if not up(c[1]) and c[1][0] + c[1][2] < 2 * middle), key=lambda c: (c[1][1], c[1][0]))),
              ("right half, top to bottom", sorted((c for c in calls if not up(c[1]) and c[1][0] + c[1][2] >= 2 * middle), key=lambda c: (c[1][1], c[1][0])))]
    out = [f"callouts of the drawing on p.{pn} (counts such as 24X are not checked):", "maker's callout | ours | our value (mm) | check"]
    for name, group in groups:
        if group:
            out.append(f"-- {name}")
            out += [" | ".join((text,) + compare(text, box, m)) for text, box, m in group]
    return out


def _land_values(data):
    """The numbers of the [land] rows, as land_area looks for them on the drawing (a set quantity prints one per row)."""
    from . import kicad
    rows = [data["param"].get(k, {}) for q, ks in kicad.land_map(data).items() if q not in kicad.UNITLESS
            for k in (ks if q in kicad.SETS else ks[:1])]
    return [float(r["typ"]) for r in rows if "typ" in r]


def sheet_footprint(folder):
    """(label lines, image, how, summary) of the footprint: a drawing of its pads, the land check, the land rows' page."""
    from . import kicad, sheet as S
    data = read_toml(folder / "component.toml")
    fp = folder / data["part"].get("kicad_footprint", "-")
    pads = kicad.pads(fp) if fp.is_file() else []
    state, findings = kicad.land_check(folder, data)
    sizes = sorted({(w, h) for _, _, _, w, h in pads})
    label = [f"{folder.name}:footprint   {review_rows(folder)['footprint']['state']}   {fp.name}: {len(pads)} pads",
             "pad sizes (mm): " + ", ".join(f"{w:g} x {h:g}" for w, h in sizes[:6]),
             f"land check: {state}" + (f" ({'; '.join(findings)[:160]})" if findings else "")]
    printed = kicad.printed(data, fp) if fp.is_file() else {}
    if pads and "tab_along" in printed:                    # a fused-lead TDSON-8: as the maker draws it, copper and stencil apart
        return sheet_fused(folder, data, fp, pads, printed, label, state, findings)
    dims = kicad.land_dims(pads, printed, kicad.pad_outlines(fp)) if pads and printed else []
    if not dims and fp.is_file() and kicad.hole_map(data):
        dims = kicad.hole_dims(kicad.holes(fp), kicad.hole_map(data).values())  # what the maker's through-hole drawing prints
    table = [r for r in kicad.land_table(folder, data) if r[1] or not printed]  # what the maker's drawing prints, and no more
    if table:
        label.append("quantity | datasheet row | datasheet | footprint | check")
        label += [f"{q} | {', '.join(ks) or '-'} | {want} | {'-' if got is None else got if isinstance(got, str) else f'{got:g}'} | {v}"
                  for q, ks, want, got, v in table]
    radii = kicad.pad_radii(fp) if fp.is_file() else None
    arcs = sorted({r for rs in kicad.arc_radii(fp) for r in rs}) if fp.is_file() else []
    if radii:
        label[1] += "   corner radius (mm): " + (", ".join(f"{r:g}" for r in arcs[:6]) or "0")
    fin = kicad.finish(fp) if fp.is_file() else {}
    imgs = [S.footprint_image(pads, radii=radii, dims=dims, outlines=kicad.pad_outlines(fp) if fp.is_file() else None,
                              arcs=kicad.pad_arcs(fp) if fp.is_file() else None, paste=kicad.paste_pads(fp) if fp.is_file() else None,
                              mask=fin.get("mask_clear") if isinstance(fin.get("mask_clear"), float) else None,
                              holes=kicad.holes(fp) if fp.is_file() else None,
                              overlay=part_overlay(folder, data, fp))]
    how = f"drawing of {len(pads)} pads, " + ("with the dimensions of the datasheet's drawing" if dims else "dimensioned")
    if len(dims) < len(printed):
        label.append(f"{len(printed) - len(dims)} of the datasheet's dimensions could not be drawn on the pads: compare them in the table")
    land = kicad.land_map(data) or (kicad.smb_map(data, fp) if fp.is_file() else {})
    if land and not kicad.land_map(data):
        label.extend(smb_basis(data))
    calls = []
    if land:
        first = data["param"].get(next(iter(land.values()))[0], {})
        pdf, pn, _ = row_page(folder, first)
        if pdf is not None:
            close = land_closeup(data, pdf, pn)
            img, where = region_crop(pdf, pn, "", height=0)  # the land drawing: the whole page
            imgs += [close, img]
            how += f"; {'close-up of the land drawing and ' if close else ''}land rows' page p.{pn} ({where})"
            label.append(f"land rows cite: {first.get('cite', '')}")
            calls = callout_table(folder, data, pdf, pn)
            label += calls
            for pdf2, pn2 in sorted({row_page(folder, r)[:2] for r in kicad.finish_rows(data).values()} - {(pdf, pn), (None, None)}):
                more = callout_table(folder, data, pdf2, pn2)        # the stencil page: its own drawing, its own callouts
                img2, where2 = region_crop(pdf2, pn2, "", height=0)
                imgs.append(img2)
                how += f"; finish rows' page p.{pn2} ({where2})"
                extra = [f"-- stencil and finish, p.{pn2}"] + [ln for ln in more[2:] if not ln.startswith("--")]
                label += extra
                calls = (calls or [f"callouts of the drawing on p.{pn}:", "maker's callout | ours | our value (mm) | check"]) + extra
    elif kicad.hole_map(data):
        rings = {}
        for (num, x, y, w, h), (_, hx, hy, d) in ((p, next((q for q in kicad.holes(fp) if q[0] == p[0] and abs(q[1] - p[1]) < 1e-6
                                                             and abs(q[2] - p[2]) < 1e-6), None) or (None, 0, 0, 0)) for p in pads):
            rings.setdefault((f"{w:g}" if w == h else f"{w:g} x {h:g}", f"{d:g}"), []).append(num)
        label.append("copper round each drill (ours: the maker's drawing prints the holes only): " + "; ".join(
            f"{len(ns)}X Ø{size} on drill Ø{d} (pads {_ranges(ns)})" for (size, d), ns in rings.items()))
        calls, img, where = hole_callouts(folder, data)
        label += calls
        if img is not None:
            imgs.append(img)
            how += f"; the maker's drawing, {where}"
        else:
            label.append(f"the maker's drawing was not found ({where}): compare the table with the land rows' page by eye")
    else:
        label.append("no [land] map: compare the pads with the datasheet's land pattern by eye")
    summary = footprint_summary(calls, table, arcs, bool(land or calls), state, findings)
    summary += [ln for ln in label if ln.startswith("copper round each drill")]
    return label, S.stack(imgs, gap=3), how, ("footprint", summary)


def part_overlay(folder, data, fp):
    """What the footprint picture draws of the part over its pads: the terminals and outline of its drawn 3D model, nominal and at
    every row's worst case (eda.outline)."""
    from . import kicad, outline
    if not fp.is_file():
        return None
    return outline.overlay(folder, data) or None


def smb_basis(data):
    """How eda.libdraw.pads_smb chose an SMB diode's pads inside the datasheet's one-sided limits, in numbers."""
    from . import libdraw
    from .step import Dims
    dim = Dims(data)
    e, g0, g1 = dim("dim_e", "max"), dim("dim_g", "min"), dim("dim_g", "max")
    pads = libdraw.pads_smb(dim)
    gap, length, width = round(pads[1][1] - pads[0][1] - pads[0][3], 4), pads[0][3], pads[0][4]
    return ["our pads, a DESIGN CHOICE inside the limits (eda.libdraw.pads_smb), rounded to 0.05:",
            f"  gap {gap:g} = G min {g0:g} - 2 x E max {e:g} - 2 x heel {libdraw.SMB_HEEL:g}, rounded down (K: at most {dim('land_k', 'max'):g})",
            f"  pad width {length:g} = larger of J min {dim('land_j', 'min'):g} and (G max {g1:g} - gap) / 2 + toe {libdraw.SMB_TOE:g}, rounded up",
            f"  pad height {width:g} = I min {dim('land_i', 'min'):g}, rounded up"]


def sheet_fused(folder, data, fp, pads, printed, label, state, findings):
    """sheet_footprint of a fused-lead TDSON-8 (Infineon's Figure "Boardpads & Apertures"): our pads turned a quarter turn, the drain up and pin 1
    at the bottom left as the maker draws them, once with the copper dimensions and once with the stencil's, then the maker's drawing."""
    from . import kicad, sheet as S
    turn = [(n, y, -x, h, w) for n, x, y, w, h in pads]
    paste = [(y, -x, h, w, r) for x, y, w, h, r in kicad.paste_pads(fp)]
    under = kicad._fused_frame(turn)[1]["under"]           # copper under the mask: drawn grey, the openings over it
    turn = [p for p in turn if p not in under]
    under = [p[1:] for p in under]
    copper = {q: v for q, v in printed.items() if q in kicad.FUSED_COPPER}
    stencil = {q: v for q, v in printed.items() if q in kicad.FUSED_PASTE}
    dims_cu, dims_st = kicad.land_dims(turn, copper), kicad.land_dims(turn, stencil, paste=paste)
    table = [r for r in kicad.land_table(folder, data) if r[1]]
    label.append("quantity | datasheet row | datasheet | footprint | check")
    label += [f"{q} | {', '.join(ks)} | {want} | {'-' if got is None else f'{got:g}'} | {v}" for q, ks, want, got, v in table]
    label.append("our pads turned a quarter turn to stand as the maker's drawing does: drain up, pin 1 at the bottom left; copper, then stencil;"
                 " grey: copper under the mask, blue: the mask openings the dimensions measure")
    if len(dims_cu) + len(dims_st) < len(copper) + len(stencil):
        label.append(f"{len(copper) + len(stencil) - len(dims_cu) - len(dims_st)} of the datasheet's dimensions could not be drawn on the pads: compare them in the table")
    over = [(k, y, -x, h, w, *([[(v, -u) for u, v in rest[0]]] if rest else [])) for k, x, y, w, h, *rest in part_overlay(folder, data, fp) or []]
    imgs = [S.footprint_image(turn, dims=dims_cu, under=under, overlay=over), S.footprint_image(turn, dims=dims_st, paste=paste, under=under)]
    first = data["param"][kicad.land_map(data)["tab_along"][0]]
    pdf, pn, _ = row_page(folder, first)
    how = f"drawing of {len(pads)} pads, copper and stencil, with the dimensions of the datasheet's drawing"
    if pdf is not None:
        close = land_closeup(data, pdf, pn)
        imgs.append(close if close else region_crop(pdf, pn, "", height=0)[0])
        how += f"; {'close-up of the land drawing' if close else 'the land rows page'} p.{pn}"
        label.append(f"land rows cite: {first.get('cite', '')}")
    summary = footprint_summary([], table, [], True, state, findings)
    return label, S.stack([i for i in imgs if i], gap=3), how, ("footprint", summary)


def picture_box(pdf, pn, gap=20):
    """(x0, y0, x1, y1) in points of the largest drawing on a page whose drawing is a picture: the ink that is no word of the page's
    text, in bands split by gap points with none; None when there is no ink."""
    from . import sheet as S
    page = pdf_info(pdf)["pages"][pn - 1]
    img = S.render(pdf, pn, (0, 0, page["w"], page["h"]), 72)
    if not img:
        return None
    w, h, px = img
    words = [b for ln in page["lines"] for b in ln["words"]]
    ink = {}
    for y in range(h):
        xs = [x for x in range(w) if sum(px[(y * w + x) * 3:(y * w + x) * 3 + 3]) < 600
              and not any(b[0] - 2 <= x <= b[2] + 2 and b[1] - 2 <= y <= b[3] + 2 for b in words)]
        if xs:
            ink[y] = (min(xs), max(xs))
    bands, cur = [], []
    for y in sorted(ink):
        if cur and y - cur[-1] > gap:
            bands.append(cur)
            cur = []
        cur.append(y)
    if cur:
        bands.append(cur)
    if not bands:
        return None
    band = max(bands, key=len)
    return (min(ink[y][0] for y in band) - 2, band[0] - 2, max(ink[y][1] for y in band) + 2, band[-1] + 2)


def _hole_words(spec):
    """What a [land.holes] spec measures, in words."""
    w = spec.split()
    sel = lambda s: "the pegs" if s == "hole" else f"pads {s}" if ("," in s or "-" in s) else f"pad {s}"  # noqa: E731
    if w[0] == "drill":
        return f"drill, {sel(w[1])}"
    if w[1] == "pitch":
        return f"pitch along {w[0]}, {sel(w[2])}"
    if len(w) == 2:
        return f"span along {w[0]}, {sel(w[1])}"
    return f"{sel(w[1])} to {sel(w[2])} along {w[0]}"


def drawing_box(page, heading):
    """(x0, y0, x1, y1) in points of the drawing under the title that ends a cite's heading ("8 Pins, w/ LED"), or None:
    across, from halfway to the titles beside it; down, from the title to the first text after a gap (the next drawing's title)."""
    norm = lambda t: re.sub(r"\s+", " ", t).strip().lower()  # noqa: E731
    parts = [p.strip() for p in heading.split(",")]
    lines = [(norm(" ".join(w[4] for w in ln["words"])), (min(w[0] for w in ln["words"]), min(w[1] for w in ln["words"]),
              max(w[2] for w in ln["words"]), max(w[3] for w in ln["words"]))) for ln in page["lines"] if ln["words"]]
    title = None
    for n in range(len(parts), 0, -1):                      # the longest ending of the heading that is a line of its own
        hit = [b for t, b in lines if t == norm(", ".join(parts[-n:]))]
        if len(hit) == 1:
            title = hit[0]
            break
    if title is None:
        return None
    mid = lambda b: (b[0] + b[2]) / 2  # noqa: E731
    beside = [b for t, b in lines if b is not title and abs(b[1] - title[1]) < 3]
    x0 = max([(mid(b) + mid(title)) / 2 for b in beside if mid(b) < mid(title)], default=0)
    x1 = min([(mid(b) + mid(title)) / 2 for b in beside if mid(b) > mid(title)], default=page["w"])
    below = sorted((b for t, b in lines if b[1] > title[1] + 1 and x0 <= mid(b) <= x1), key=lambda b: b[1])
    y1, last = page["h"] - 36, title[3]
    for b in below:
        if b[1] - last > 20:                                 # DESIGN CHOICE: 20 pt of no text is the drawing itself
            y1 = b[1] - 2
            break
        last = b[3]
    return (x0, max(0, title[1] - 4), x1, y1)


def hole_callouts(folder, data):
    """(callout lines, image or None, where) for a part whose land rows are placed by [land.holes], and the maker's drawing cropped
    under the title that ends the rows' cite heading. With tesseract, each dimension is read off the drawing itself
    (eda.extract.drawing_ocr: mm and inch must agree) and compared with our holes through the [land.holes] row of that value and
    kind (a diameter with a drill, text written upwards with a y spec, level text with an x spec); a read dimension that no row
    measures, and a row the drawing does not print, are listed. Without it, one line per row as stored, read by eye."""
    from . import kicad, sheet as S
    from .extract import drawing_ocr
    rows = kicad.hole_table(folder, data)
    params = data.get("param") or {}
    first = params.get(rows[0][0], {}) if rows else {}
    pdf, pn, why = row_page(folder, first) if first else (None, None, "no rows")
    m = re.fullmatch(r"DS p\.\d+(?: \([^)]*\))?, (.*?), [^,]+?(?:, (?:top|bottom|left|right))?", first.get("cite", ""))
    box = drawing_box(pdf_info(pdf)["pages"][pn - 1], m[1]) if pdf is not None and m else None
    reads = drawing_ocr.read(pdf, pn, box) if box and drawing_ocr.available() else None
    if reads is None:
        out = [f"callouts of the drawing on p.{pn}, as the land rows store them ("
               + ("tesseract not installed: " if box else "") + "the drawing's numbers are read by eye):",
               "maker's callout | ours | our value (mm) | check"]
        for k, spec, want, got, verdict, problem in rows:
            printed = params.get(k, {}).get("cite", "").split(", ")
            text = printed[-1] if printed[-1] not in ("top", "bottom", "left", "right") else f"{printed[-2]} ({printed[-1]})"
            text = re.sub(r"^diameter ", "\u00d8", text)
            out.append(f"{text} | {_hole_words(spec)} ({k}) | {'-' if got is None else f'{got:g}'} | {verdict if not problem else 'not measured: ' + problem}")
    else:
        fp = folder / data["part"]["kicad_footprint"]
        hs, tol = kicad.holes(fp), float((data.get("land") or {}).get("tol", kicad.DEFAULT_TOL_MM))
        out = [f"callouts read off the drawing on p.{pn} (mm and inch agree; written upwards left to right, then level top to bottom):",
               "maker's callout | ours | our value (mm) | check"]
        used = set()
        for d in reads:
            if d["state"] != "READ":
                out.append(f"unsure ({', '.join(sorted(set(d['reads'])))[:60]}) | - | - | not read: the reads differ")
                continue
            text = ("\u00d8" if d["dia"] else "") + f"{d['value']:.2f}" + (" (up)" if d["up"] else "")
            form = "drill" if d["dia"] else "y" if d["up"] else "x"
            hits = [(k, spec) for k, spec, *_ in rows if spec.split()[0] == form and "typ" in params.get(k, {})
                    and abs(float(params[k]["typ"]) - d["value"]) <= tol + 1e-9]
            if not hits:
                out.append(f"{text} | no [land.holes] row of this value and kind | - | not compared")
                continue
            k, spec = hits[0] if len(hits) == 1 or not [h for h in hits if h[0] not in used] else [h for h in hits if h[0] not in used][0]
            used.add(k)
            got, problem = kicad.hole_value(hs, spec, tol)
            verdict = f"not measured: {problem}" if problem else "OK" if abs(got - d["value"]) <= tol + 1e-9 else "DIFF"
            out.append(f"{text} | {_hole_words(spec)} ({k}) | {'-' if got is None else f'{got:g}'} | {verdict}")
        for k, spec, *_ in rows:
            if k not in used:
                out.append(f"- | {_hole_words(spec)} ({k}): the drawing prints no such dimension | - | not on the drawing")
    if pdf is None:
        return out, None, why
    if box is None:
        return out, None, f"no title of the cite's heading on p.{pn}"
    dpi = min(400, int(900 * 72 / (box[2] - box[0])))
    img = S.render(pdf, pn, box, dpi)
    for d in reads or []:
        if img and d["state"] == "READ":
            S.outline(img, [(v - o) * dpi / 72 + e for v, o, e in zip(d["box"], (box[0], box[1], box[0], box[1]), (-4, -4, 4, 4))])
    title = ", ".join(m[1].split(", ")[-2:])
    return out, img, f"p.{pn} under \"{title}\"" + (f", {sum(d['state'] == 'READ' for d in reads)} dimensions read off it" if reads else "")


def _md(cells):
    return "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"


def footprint_summary(calls, table, arcs, mapped, state, findings):
    """The text under a footprint's picture: the callout table in the drawing's order, the quantity table, what no callout checks."""
    from . import sheet as S
    out, skipped, printed = [], [], []
    rows = [ln.split(" | ") if not ln.startswith("-- stencil") else [f"**{ln[3:]}**", "", "", ""] for ln in calls[2:]
            if not ln.startswith("--") or ln.startswith("-- stencil")]
    if rows:
        out += [_md(["maker's callout", "ours", "our value (mm)", "check"]), "|---|---|---|---|"]
        for c in rows:
            if len(c) < 4:
                continue
            out.append(_md(c))
            if c[3] == "not compared":
                skipped.append(c[0])
            if (c[1].startswith("corner radius") or re.match(r"(?:\d+X )?\(?R\d*\.?\d", c[0])) and c[3] == "OK":
                printed += re.split(r"[;,] ", c[2])
    else:
        out.append("no callout read from the maker's drawing: compare it by eye" if mapped else
                   "no [land] map: compare the pads with the datasheet's land pattern by eye")
    if table:
        out += ["", _md(["quantity", "datasheet row", "datasheet", "ours", "check"]), "|---|---|---|---|---|"]
        out += [_md([q, ", ".join(ks) or "-", want, "-" if got is None else got if isinstance(got, str) else f"{got:g}", v])
                for q, ks, want, got, v in table]
    radii = [f"{r:g}" for r in arcs if r >= S.R_MIN and f"{r:g}" not in printed]
    out += ["", f"land check: {state}" + (f" ({'; '.join(findings)})" if findings else ""),
            f"callouts not compared: {', '.join(skipped) or 'none'}; corner radii of ours that no callout prints (mm): {', '.join(radii) or 'none'}"]
    return out


def print_summary(items, hashes):
    """The table to paste under the picture: items = [(number, ref, summary)]; hashes {ref: hash12 of what was shown}, for `mark`."""
    rows = [(n, ref, s) for n, ref, s in items if s[0] == "row"]
    if rows:
        print("\n" + _md(["#", "Ref", "ours", "datasheet", "match", "xcheck", "found", "hash"]))
        print("|---|---|---|---|---|---|---|---|")
        for n, ref, (_, ours, sheet, match, xcheck, found) in rows:
            print(_md([n, ref, ours, sheet if len(sheet) <= 110 else sheet[:107] + "...", match, xcheck, found, hashes[ref]]))
    for n, ref, s in items:
        if s[0] == "pins":
            print(f"\n#{n} {ref}@{hashes[ref]}: {s[1]}")
        elif s[0] == "footprint":
            print("\n".join(["", f"#{n} {ref}@{hashes[ref]}:", *s[1]]))


def sheet_item(folder, key):
    """(label lines, image, how, summary, cite) of one item of a sheet: a row, the pins, the footprint, or one side of a
    many-pin package (key = ("side", ...))."""
    if key[0] == "side":
        return (*sheet_side(folder, *key[1:]), "[[pin]] table")
    make = {"pins": lambda: sheet_pins(folder), "footprint": lambda: sheet_footprint(folder)}.get(
        key, lambda: sheet_row(folder, key))
    return (*make(), review_rows(folder)[key]["cite"])


def sheet_split(ref, folder, key):
    """[(ref, folder, key)]: the pins of a many-pin part are one item per side of the package."""
    cut = pin_sides(folder) if key == "pins" else None
    if not cut:
        return [(ref, folder, key)]
    pdf, pn, sides = cut
    table, total = pin_table_check(folder, pdf), sum(len(x[2]) for x in sides)
    return [(ref, folder, ("side", pdf, pn, side, table, total)) for side in sides]


def sheet_blocks(n, label, img):
    """The two pieces of a picture for item number n: its label and its image."""
    from . import sheet as S
    label[0] = f"{n}  {label[0]}"
    return [S.text_image(label, max(img[0], 1200)), img]


def write_sheet(name, number, blocks):
    from . import sheet as S
    out = ROOT / "out" / "review" / f"sheet-{name}-{number}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    S.write_png(out, S.stack(blocks, gap=6, gap_color=(90, 90, 90)))
    return out


def cmd_sheet(args):
    name = option(args, "--name")
    refs = [a for i, a in enumerate(args) if a != "--name" and (i == 0 or args[i - 1] != "--name")]
    items = []
    for ref in refs:
        try:
            if req_ref(ref):
                print(f"FAIL: {ref} is a block requirement: it has no page to show, so no picture. Use `eda.review reqs {ref}`")
                return 2
            folder, key = resolve(ref)
        except KeyError as e:
            print(f"FAIL: {e.args[0]}")
            return 2
        items += sheet_split(ref, folder, key)
    if not items:
        print("usage: python -m eda.review sheet <Ref> [<Ref> ...] [--name <name>]")
        return 2
    name = slug(name or items[0][1].name)
    out_paths, n, summaries, hashes = [], 0, [], {}
    batches = []                                               # up to PER_SHEET rows to a picture; one side of a package has its own
    for it in items:
        side = it[2][0] == "side"
        if side or not batches or len(batches[-1]) == PER_SHEET or batches[-1][0][2][0] == "side":
            batches.append([])
        batches[-1].append(it)
    for number, batch in enumerate(batches, 1):
        blocks = []
        for ref, folder, key in batch:
            n += 1
            # taken before the row is read for the picture: an edit in between makes `mark` refuse, never pass
            hashes[ref] = row_hashes(folder, "pins" if key[0] == "side" else key)
            label, img, how, summary, cite = sheet_item(folder, key)
            if img or summary[0] == "row":
                summaries.append((n, ref, summary))
            if not img:                                        # nothing to compare: a picture of our own text is no evidence
                print(f"{n} | {ref} | NO PICTURE: {how} | {cite}")
                continue
            blocks += sheet_blocks(n, label, img)
            print(f"{n} | {ref} | {how} | {cite}")
        if blocks:
            out_paths.append(write_sheet(name, number, blocks))
    for out in out_paths:
        print(f"sheet: {out.relative_to(ROOT)}")
    print_summary(summaries, hashes)
    return 0


# ---------------------------------------------------------------- queue

QUEUE = "docs/review_queue.toml"


def load_queue():
    """(who, [(kind, name, raise lines)]) of docs/review_queue.toml, in its order; KeyError when it is missing or an item names
    neither a part nor a block that exists."""
    path = ROOT / QUEUE
    if not path.is_file():
        raise KeyError(f"no {QUEUE}")
    data = read_toml(path)
    items = []
    for it in data.get("item", []):
        kind = "block" if "block" in it else "part"
        name = it.get(kind)
        if not name:
            raise KeyError(f"{QUEUE}: an [[item]] names no part and no block")
        if kind == "block" and not (ROOT / "blocks" / name / "topology.toml").is_file():
            raise KeyError(f"{QUEUE}: no blocks/{name}")
        items.append((kind, name, it.get("raise", [])))
    return data.get("who", ""), items


def due_rows(folders, scores, everything=False):
    """Refs due row by row (pins, footprint, rows an analysis uses), one part after another in the order of each part's
    first row of `ranked`; within a part pins, then footprint, then the rows as ranked. everything=True keeps the
    reviewed ones too (what the queue holds in all, for its progress)."""
    per = {}
    for rank, ref, *_ in ranked(folders, scores, everything):
        if rank < 2:
            per.setdefault(ref.split(":")[0], []).append(ref)
    first = {"pins": 0, "footprint": 1}
    return [r for refs in per.values() for r in sorted(refs, key=lambda r: first.get(r.partition(":")[2], 2))]


def batches_of(refs):
    """The due rows of one part as review batches: the first has the pins, the footprint and up to PER_SHEET rows, so one
    look and one answer cover the whole part; rows beyond go PER_SHEET at a time."""
    whole = [r for r in refs if r.partition(":")[2] in ("pins", "footprint")]
    rows = [r for r in refs if r.partition(":")[2] not in ("pins", "footprint")]
    first = whole + rows[:PER_SHEET]
    return ([first] if first else []) + [rows[i:i + PER_SHEET] for i in range(PER_SHEET, len(rows), PER_SHEET)]


REQS_PER_BATCH = 5


def progress_line(done, total, width=30):
    """`progress: [#####-----] 50% (5 of 10 reviewed)`: how far the queue is, rows and requirements alike."""
    frac = done / total if total else 1.0
    fill = round(frac * width)
    return f"progress: [{'#' * fill}{'-' * (width - fill)}] {frac:.0%} ({done} of {total} reviewed)"


def cmd_next(args):
    try:
        who, items = load_queue()
        scores = used_scores()
        work = []                                  # per item: (kind, name, raise, [row refs], [requirement refs])
        seen = set()                               # part folders queued as an item of their own
        total = set()                              # every row and requirement the queue holds, reviewed or not
        for kind, name, raised in items:
            if kind == "part":
                folder = find(name)[0]
                seen.add(folder)
                work.append((kind, name, raised, due_rows([folder], scores), []))
                total |= set(due_rows([folder], scores, everything=True))
            else:
                folders = [f for f in parts_used_by(name) if f not in seen]
                rows = due_rows(folders, scores)
                work.append((kind, name, raised, rows, [ref for ref, _, _ in req_list_rows(name)]))
                total |= set(due_rows(folders, scores, everything=True))
                total |= {ref for ref, _, _ in req_list_rows(name, everything=True)}
    except (KeyError, FileNotFoundError) as e:
        print(f"FAIL: {e.args[0]}")
        return 2
    left_rows = len({r for w in work for r in w[3]})
    left_reqs = len({r for w in work for r in w[4]})
    print(progress_line(len(total) - left_rows - left_reqs, len(total)))
    for n, (kind, name, raised, rows, reqs) in enumerate(work, 1):
        if not rows and not reqs:
            continue
        print(f"next: item {n} of {len(work)}, {kind} {name} (who: {who or 'not set: ask'})")
        if rows:
            part = rows[0].split(":")[0]
            batch = batches_of([r for r in rows if r.split(":")[0] == part])[0]
            folder = find(part)[0]
            missing = sorted({Path(f).name for f, _, _ in F.needs(folder) if D.check_file(str(ROOT / f))})
            if missing:
                print(f"first: .venv/bin/python -m eda.fetch {part} (not on this machine: {', '.join(missing)})")
            print(f"batch: {' '.join(batch)}")
            print(f"show: .venv/bin/python -m eda.review sheet {' '.join(batch)}")
        else:
            batch = reqs[:REQS_PER_BATCH]
            print(f"batch: {' '.join(batch)}")
            print(f"show: .venv/bin/python -m eda.review reqs {' '.join(batch)}")
        if raised:
            print("raise with the engineer:")
            print("\n".join(f"- {x}" for x in raised))
        print(f"left in the queue: {left_rows} rows, {left_reqs} requirements")
        return 0
    print("nothing due in the queue")
    return 0


# ---------------------------------------------------------------- preflight

def missing_pdf(folder, key):
    """File name of the PDF the row, pins or footprint cites when it is not on this machine, else None."""
    data = read_toml(folder / "component.toml")
    if key == "pins":
        cites = [p.get("cite", "").split(";")[0] for p in data.get("pin", [])]
    else:
        if key == "footprint":
            from . import kicad
            land = kicad.land_map(data) if data.get("land") else {}
            key = next(iter(land.values()))[0] if land else None
        if key and key.startswith("variant."):
            _, v, k = key.split(".", 2)
            cites = [variants_of(folder)[v]["param"][k].get("cite", "")]
        else:
            cites = [data.get("param", {}).get(key, {}).get("cite", "")]
    for cite in cites:
        m = CITE_RE.match(cite)
        if m:
            file = f"docs/datasheets/{m[3]}" if m[3] else data["part"].get("datasheet_file", "")
            if file and D.check_file(str(ROOT / file)):
                return Path(file).name
    return None


def classify(how, summary, label):
    """("READY" | "LOOK" | "TOOL", reason) of one built sheet item."""
    kind = summary[0]
    if kind == "row":
        _, _, _, match, xcheck, found = summary
        why = [f"match {match}"] if match != "OK" else []
        why += ["xcheck DISAGREE"] if xcheck == "DISAGREE" else []
        why += [found] if found not in ("exact cell", "line") else []
        why += ["several lines"] if "more)" in how else []
    elif kind == "pins":
        text = summary[1]
        why = [] if "mismatches: none" in text and "UNSURE" not in text else [text]
    else:
        lines = summary[1]
        diff = [ln.split(" | ")[0].strip("| ") for ln in lines if ln.endswith("| DIFF |")]
        why = [f"DIFF: {', '.join(diff)}"] if diff else []
        why += [ln for ln in lines if ln.startswith(("no callout read", "no [land] map"))]
        why += [ln for ln in lines if ln.startswith("land check:") and ln != "land check: VERIFIED"]
        for ln in lines:
            if ln.startswith("callouts not compared: "):
                skipped, _, radii = ln[len("callouts not compared: "):].partition("; corner radii of ours that no callout prints (mm): ")
                why += [f"callouts not compared: {skipped}"] if skipped != "none" else []
                why += [f"radii no callout prints (mm): {radii}"] if radii not in ("none", "") else []
        why += [ln for ln in label if "could not be drawn" in ln]
    return ("LOOK", "; ".join(why)) if why else ("READY", "")


def preflight_part(folder, scores):
    """[(class, ref, reason)] of a part's PDFs (NEEDS UPLOAD / FAIL) and due rows (READY, LOOK, TOOL, WAIT: its PDF is missing)."""
    out = []
    needs = F.needs(folder)
    with ThreadPoolExecutor(F.WORKERS) as pool:
        got = list(pool.map(lambda x: F.fetch_one(folder.name, *x, False, ROOT), needs))
    for (file, _, _), (status, detail) in zip(needs, got):
        name = f"{folder.name}:{Path(file).name}"
        out.append((status if status in ("NEEDS UPLOAD", "FAIL") else "PDF", name, detail))
    number = 0
    for batch in batches_of(due_rows([folder], scores)):
        blocks, n = [], 0
        for ref in batch:
            try:
                f, key = resolve(ref)
                gone = missing_pdf(f, key)
                if gone:
                    out.append(("WAIT", ref, f"{gone} not on this machine"))
                    continue
                results = []
                for _, f, k in sheet_split(ref, f, key):
                    label, img, how, summary, _ = sheet_item(f, k)
                    n += 1
                    if not img:
                        results.append(("TOOL", f"no picture: {how}"))
                        continue
                    results.append(classify(how, summary, label))
                    blocks += sheet_blocks(n, label, img)
                worst = max(results, key=lambda r: ("READY", "LOOK", "TOOL").index(r[0]))[0]
                out.append((worst, ref, "; ".join(r[1] for r in results if r[1])))
            except Exception as e:  # a bug in a script is what preflight is for: report it and go on
                out.append(("TOOL", ref, f"{type(e).__name__}: {e}"))
        if blocks:
            number += 1
            try:
                write_sheet(slug(f"preflight-{folder.name}"), number, blocks)
            except Exception as e:
                out.append(("TOOL", " ".join(batch), f"picture not written: {type(e).__name__}: {e}"))
    return out


def preflight_reqs(block_dir):
    """[(class, ref, reason)] of a block's requirements not reviewed, and of eda.counted's findings."""
    from . import counted
    out = []
    reqs = req_rows(block_dir)
    for rid, r in reqs.items():
        if r["state"] == "reviewed":
            continue
        ref = f"{block_dir.name}:{rid}"
        try:
            _, statement, _, source, margin, result = req_cells(block_dir, rid)
            broken = [ln for ln in req_buildup(block_dir, rid, set()) if ln.startswith("analysis FAILS to run")]
            if broken or result not in ("PASS", "**FAIL**") or source.startswith("NOT FOUND"):
                out.append(("TOOL", ref, broken[0] if broken else source if source.startswith("NOT FOUND") else result))
                continue
            why = [f"FAIL margin {margin}"] if result == "**FAIL**" else []
            why += [f"rests on {w}" for w in ("ESTIMATE", "ASSUMPTION") if w in statement]
            lim = r["row"]["limit"]
            if isinstance(lim, str) and not lim.startswith("design:"):
                folder, key = resolve(lim.rsplit(".", 1)[0])
                if review_rows(folder)[key]["state"] != "reviewed":
                    why.append(f"limit {lim} not reviewed")
            out.append(("LOOK" if why else "READY", ref, "; ".join(why)))
        except Exception as e:
            out.append(("TOOL", ref, f"{type(e).__name__}: {e}"))
    if (block_dir / "analysis.py").is_file():
        try:
            out += [("LOOK", f"{block_dir.name}:counted", x) for x in counted.check(block_dir, ROOT)[1]]
        except Exception as e:
            out.append(("TOOL", f"{block_dir.name}:counted", f"{type(e).__name__}: {e}"))
    return out


def cmd_preflight(names):
    try:
        names = names or [name for _, name, _ in load_queue()[1]]
        todo, seen = [], set()                      # (title, "part" | "reqs", directory)
        for name in names:
            if (ROOT / "blocks" / name / "topology.toml").is_file():
                parts = [("part", f) for f in parts_used_by(name)] + [("reqs", ROOT / "blocks" / name)]
            else:
                parts = [("part", find(name)[0])]
            for kind, d in parts:
                if (kind, d) not in seen:
                    seen.add((kind, d))
                    todo.append((f"{d.name} ({'part' if kind == 'part' else 'requirements'})", kind, d))
    except (KeyError, FileNotFoundError) as e:
        print(f"FAIL: {e.args[0]}")
        return 2
    scores = used_scores()
    total, text, full = Counter(), [], []
    for title, kind, d in todo:
        found = preflight_part(d, scores) if kind == "part" else preflight_reqs(d)
        count = Counter(c for c, _, _ in found)
        total += count
        head = f"## {title}: " + ", ".join(f"{count[c]} {c}" for c in ("READY", "LOOK", "TOOL"))
        if kind == "part":
            head += f"; {count['PDF']} PDFs present" + (f", {count['WAIT']} waiting for a PDF" if count["WAIT"] else "")
        lines = [f"  {c} {ref}: {why}" for c, ref, why in found if c in ("LOOK", "TOOL", "NEEDS UPLOAD", "FAIL")]
        print("\n".join([head] + lines))
        text += [head] + lines
        full += [head] + lines + [f"  {c} {ref}{': ' + why if why else ''}" for c, ref, why in found
                                  if c in ("READY", "WAIT", "PDF")]
    last = (f"PREFLIGHT: {total['READY']} READY, {total['LOOK']} LOOK, {total['TOOL']} TOOL, "
            f"{total['NEEDS UPLOAD']} NEEDS UPLOAD") + (f", {total['FAIL']} FAIL" if total["FAIL"] else "")
    print(last)
    out = ROOT / "out" / "review" / "preflight.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(full + [last]) + "\n", encoding="utf-8")
    return int(bool(total["TOOL"] or total["NEEDS UPLOAD"] or total["FAIL"]))


# ---------------------------------------------------------------- mark

def option(args, flag):
    return args[args.index(flag) + 1] if flag in args and args.index(flag) + 1 < len(args) else None


def split_hash(arg):
    """("<Ref>", "<hash12>" or None) of a mark argument "<Ref>@<hash12>"."""
    ref, at, shown = arg.partition("@")
    return ref, shown if at and shown else None


def row_hashes(folder, key):
    """The hash12 of a row as it is now, as every command that shows rows prints it."""
    return review_rows(folder)[key]["hash"][:12]


def cmd_mark(args):
    who = option(args, "--who") or os.environ.get("AGENTEDA_WHO", "")
    flags = ("--who", "--table", "--hash")
    refs = [a for i, a in enumerate(args) if a not in flags and (i == 0 or args[i - 1] not in flags)]
    if not re.fullmatch(r"\S+", who or ""):
        print("FAIL: give --who <login> (or set AGENTEDA_WHO)")
        return 2
    today = datetime.date.today().isoformat()
    if "--table" in args:
        return mark_table(refs, option(args, "--table"), option(args, "--hash"), who, today)
    targets, reqs, bad = [], [], []  # every Ref must exist and be as shown before any mark is written
    for ref, shown in map(split_hash, refs):
        try:
            rq = req_ref(ref)
        except KeyError as e:
            bad.append(f"FAIL: {e.args[0]}")
            continue
        if rq:
            reqs.append(rq)
            now = req_rows(rq[0])[rq[1]]["hash"]
        else:
            folder, key = resolve(ref)
            targets.append((folder, key))
            now = review_rows(folder)[key]["hash"]
        if not now:
            bad.append(f"FAIL: {ref} has nothing to hash (missing file)")
        elif not shown:
            bad.append(f"FAIL: {ref} has no @<hash12>: mark <Ref>@<hash12> with the hash that was shown (show it again)")
        elif shown != now[:12]:
            bad.append(f"FAIL: {ref} changed since it was shown (shown {shown}, now {now[:12]}): show it again")
    if bad:
        print("\n".join(bad + ["nothing marked"]))
        return 1
    for folder in dict.fromkeys(f for f, _ in targets):
        rows = review_rows(folder)
        set_marks(folder, {k: f"{who} {today} {rows[k]['hash'][:12]}" for f, k in targets if f == folder})
    for d in dict.fromkeys(d for d, _ in reqs):
        rows = req_rows(d)
        set_req_marks(d, {rid: f"{who} {today} {rows[rid]['hash'][:12]}" for b, rid in reqs if b == d})
    for folder, key in targets:
        print(f"MARKED {folder.name}:{key} = \"{review_rows(folder)[key]['mark']}\"")
    for d, rid in reqs:
        print(f"MARKED {d.name}:{rid} = \"{req_rows(d)[rid]['mark']}\"")
    print(f"PASS: {len(targets) + len(reqs)} marks written")
    return 0


def mark_table(names, title, want_hash, who, today):
    if len(names) != 1 or not title or not want_hash:
        print('usage: python -m eda.review mark <Value> --table "<title>" --hash <hash12> --who <login>')
        return 2
    folder, _ = find(names[0])
    rows = review_rows(folder)
    title, keys = pick_table(folder, title, rows)
    now = table_hash(keys, rows)
    if now != want_hash:
        print(f"FAIL: table \"{title}\" is now hash {now}, not {want_hash}: it changed since it was shown. "
              f"Show it again (eda.review show {folder.name} --table ...); nothing marked")
        return 1
    ctx = table_context(folder)
    if ctx["why"]:
        print(f"FAIL: {folder.name}: {ctx['why']}; a table mark needs the page evidence. Nothing marked")
        return 1
    plan = table_plan(keys, rows, ctx, used_keys(folder, used_scores()))
    marks = {k: f"{who} {today} {rows[k]['hash'][:12]}" for k, w in plan if w is None}
    if marks:
        set_marks(folder, marks)
    for key, w in plan:
        print(f"MARKED {folder.name}:{key} = \"{marks[key]}\"" if w is None else f"SKIPPED {folder.name}:{key}: {w}")
    left = sum(1 for _, w in plan if w and w != "already reviewed")
    print(f"PASS: {len(marks)} marks written for table \"{title}\"; {left} rows left for row-by-row review, "
          f"{len(plan) - len(marks) - left} already reviewed")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    cmds = {"list": cmd_list, "pdfs": cmd_pdfs, "attach": cmd_attach, "show": cmd_show, "mark": cmd_mark,
            "tables": cmd_tables, "sheet": cmd_sheet, "reqs": cmd_reqs, "next": cmd_next, "preflight": cmd_preflight}
    if not args or args[0] not in cmds or (args[0] not in ("list", "pdfs", "next", "preflight") and len(args) < 2):
        print(__doc__)
        return 2
    return cmds[args[0]](args[1:])


if __name__ == "__main__":
    sys.exit(main())
