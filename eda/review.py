"""What needs review, the evidence for one row, and the engineer's review marks.

    python -m eda.review list [--block <Block> | --board <Board>] [--all]
        Rows without a current mark, ranked: each part's pins and footprint first, then the rows a block analysis
        uses (largest sensitivity first), then the rest. --block / --board limit it to the parts those use.
    python -m eda.review pdfs [<Value> ...]
        Which parts have their datasheet PDF on this machine (datasheet_file in [part]), and the URL to get it from:
        `show` has no page evidence without it. One line per part: `<Value> | present|missing (why) | <file> | <url>`.
    python -m eda.review attach <Value> <pdf>
        Copy a datasheet PDF from any path (e.g. one dragged into Claude Code) to the part's datasheet_file, so `show`
        has page evidence. FAIL when the file is not a PDF or a different file of that name exists.
    python -m eda.review show <Ref> [<Ref> ...]
        Per row: the TOML table as written, its review state, the cited page resolved in the local datasheet
        (docs/datasheets/, never committed), the eda.extract.table_xcheck verdict, the text-layer lines holding the
        row's symbol, and a PNG crop of the cited table (out/review/<Dir>/<key>.png).
    python -m eda.review mark <Ref> [<Ref> ...] [--who <login>]
        The engineer's decision: run only for rows they named OK in chat (the permission prompt is their approval). Writes `reviewed = "<who> <YYYY-MM-DD> <hash12>"` over each row's current content.
        who: --who, else $AGENTEDA_WHO.

A Ref is "<Dir>:<key>": the part directory name (or a family's variant Value), and a [param] key, `pins` or
`footprint` (a variant's own row: "<Variant>:<key>" or "<Dir>:variant.<Variant>.<key>").
"""

import datetime
import os
import re
import subprocess
import sys
from pathlib import Path

from .extract import ds_index as D
from .extract import table_xcheck as T
from .part import ROOT, find, part_dirs, read_toml, review_rows, set_mark, variants_of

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
    """Part directories a block's topology or a board's lockfile names (all parts when neither is given)."""
    if not (block or board):
        return part_dirs()
    if block:
        roles = read_toml(ROOT / "blocks" / block / "topology.toml").get("role", {})
        names = {r["part"] for r in roles.values() if "part" in r}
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
        for r in report.evaluate(b):
            for i in r["inputs"]:
                if i["ref"]:
                    scores[i["ref"]] = max(scores.get(i["ref"], 0.0), i["score"])
            for ref in r["reads"]:
                scores.setdefault(ref, 0.0)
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
    rows = ranked(parts_used_by(block, board), used_scores(blocks), "--all" in args)
    for rank, ref, state, cite, score in rows:
        print(f"{rank} | {ref} | {state} | {'-' if score is None else f'{score:.3g}'} | {cite}")
    n = [sum(r[0] == k for r in rows) for k in range(3)]
    print(f"{len(rows)} rows: {n[0]} pins/footprint, {n[1]} used by an analysis, {n[2]} other")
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
    """Copy a datasheet PDF (any path, e.g. one dragged into Claude Code) to the part's datasheet_file."""
    if len(args) != 2:
        print("usage: python -m eda.review attach <Value> <pdf>")
        return 2
    folder, _ = find(args[0])
    file = read_toml(folder / "component.toml")["part"].get("datasheet_file", "")
    src = Path(args[1]).expanduser()
    if not re.fullmatch(r"docs/datasheets/[A-Za-z0-9_.+-]+\.pdf", file):
        print(f"FAIL: {folder.name} has no usable datasheet_file ({file!r}); set it to docs/datasheets/<name>.pdf")
        return 1
    why = D.check_file(str(src))
    if why:
        print(f"FAIL: {src}: {why}")
        return 1
    dest = ROOT / file
    if dest.exists() and dest.read_bytes() != src.read_bytes():
        print(f"FAIL: {file} already exists with different content")
        return 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(src.read_bytes())
    print(f"PASS: {folder.name} datasheet at {file}")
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
    want = re.sub(r"\s+", " ", row.get("cite", "").lower())
    boxes = [h for it in doc.get("items", []) for h in it["hits"]
             if h["pdf_page"] == pn and re.sub(r"\s+", " ", h["title"].lower()) in want]
    pg = pages[pn - 1]
    box, dpi = (boxes[0]["table_bbox"], boxes[0]["dpi"]) if len(boxes) == 1 else ([0, 0, pg["w"], pg["h"]], 150)
    png = out_dir / f"{key}.png"
    s = dpi / 72
    subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(pn), "-l", str(pn), "-x", str(int(box[0] * s)),
                    "-y", str(int(box[1] * s)), "-W", str(int((box[2] - box[0]) * s) + 1),
                    "-H", str(int((box[3] - box[1]) * s) + 1), "-png", "-singlefile", str(pdf), str(png)[:-4]],
                   capture_output=True)
    shown = f"table '{boxes[0]['title']}'" if len(boxes) == 1 else "full page (cited table title not found once)"
    out.append(f"crop: {png.relative_to(ROOT)} ({shown})" if png.exists() else "crop: pdftoppm failed")
    return out


def cmd_show(refs):
    for ref in refs:
        folder, key = resolve(ref)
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


# ---------------------------------------------------------------- mark

def cmd_mark(args):
    who = args[args.index("--who") + 1] if "--who" in args else os.environ.get("AGENTEDA_WHO", "")
    refs = [a for i, a in enumerate(args) if a != "--who" and (i == 0 or args[i - 1] != "--who")]
    if not re.fullmatch(r"\S+", who or ""):
        print("FAIL: give --who <login> (or set AGENTEDA_WHO)")
        return 2
    targets = [resolve(ref) for ref in refs]  # every Ref must exist before any mark is written
    today = datetime.date.today().isoformat()
    for folder, key in targets:
        h = review_rows(folder)[key]["hash"]
        if not h:
            print(f"FAIL: {folder.name}:{key} has nothing to hash (missing file)")
            return 1
        set_mark(folder, key, f"{who} {today} {h[:12]}")
        print(f"MARKED {folder.name}:{key} = \"{who} {today} {h[:12]}\"")
    print(f"PASS: {len(targets)} marks written")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    cmds = {"list": cmd_list, "pdfs": cmd_pdfs, "attach": cmd_attach, "show": cmd_show, "mark": cmd_mark}
    if not args or args[0] not in cmds or (args[0] not in ("list", "pdfs") and len(args) < 2):
        print(__doc__)
        return 2
    return cmds[args[0]](args[1:])


if __name__ == "__main__":
    sys.exit(main())
