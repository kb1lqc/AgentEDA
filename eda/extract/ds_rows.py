#!/usr/bin/env python3
"""Datasheet MIN/TYP/MAX table rows as frozen dicts, and which row each described target means. Never writes to parts/.

    python -m eda.extract.ds_rows rows <datasheet.pdf> --pages <a>[-<b>]
        Stage 1 only: every row of the MIN/TYP/MAX tables on those PDF pages, as JSON. No model.
    python -m eda.extract.ds_rows match <datasheet.pdf> --pages <a>[-<b>] --targets <targets.json> [--out <file>] [--url <u>]
        targets.json: [{"target_id": 1, "label": "bootstrap diode drop", "symbol": "VBOOTD", "unit": "V"}, ...]
        1 parse: `pdftotext -layout` text -> rows, each number put in its column by position.
        2 match: the local model (eda.local, temperature 0, JSON schema) sees each row's id, label, symbol, unit and
          conditions, never min/typ/max, and returns only {target_id, row_id or null}.
        3 join: the row_id is looked up in the stage 1 rows. No row_id, or one that does not exist: not_found.

A found target carries symbol_match / unit_match: false means the model chose a row whose printed symbol or unit is
not the target's, to be checked on the page image. `also` lists the other rows with the found row's symbol and unit
(supply rising / falling), which those two flags cannot tell apart; it is left out when there are none. Problems go to stderr: LEFT OUT (a value line whose cells cannot be
placed for certain; its row is not in the output) and CHECK (the row's numbers are placed, its wrapped text or symbol is
a best reading). The result is an aid for reading, not a source: component.toml rows are still read from the page.
Exit code: 0, or 1 on FAIL (no table, server down, a reply that is not JSON).
"""
import json
import re
import statistics
import sys
from pathlib import Path
from types import MappingProxyType

from .. import local
from ..part import ROOT
from . import ds_index as D

KEYS = ("row_id", "raw_label", "symbol", "conditions", "min", "typ", "max", "unit")
META = ("row_id", "raw_label", "symbol", "unit", "conditions")  # all the model ever sees of a row
RUN = re.compile(r"\S+(?: \S+)*")  # a cell: words one space apart
END = re.compile(r"^\s*\d+(?:\.\d+)+\s+[A-Z]|^\s*\(\d+\)\s|Copyright ©|Submit Document|Product Folder")
NEAR = 4  # characters a value cell may start left of the MIN header
DRIFT = 6  # characters a row's conditions may start away from the column's usual start

SYSTEM = """You match descriptions to datasheet table rows. ROWS lists table rows, TARGETS lists descriptions.
For each target give the row_id of the row it describes, or null when no row does.
A target label is a semantic description, not literal text: match by symbol and unit first, then by meaning. When
several rows share a symbol, the label and conditions decide. A similar row with another symbol is not a match: null.
Reply with ONLY a JSON array, one {"target_id": ..., "row_id": ...} per target."""

SCHEMA = {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["target_id", "row_id"],
    "properties": {"target_id": {"type": "integer"}, "row_id": {"type": ["integer", "null"]}}}}


# ---- stage 1: parse ----

def cell(text):
    """A printed value cell, or None when it is empty, a lone dash or the word blank."""
    t = re.sub(r"\s+", " ", text or "").strip()
    return None if t.lower() in ("", "blank", "-", "–", "—", "−") else t


def join(parts):
    """Wrapped lines as one text; a word broken at its own hyphen ('non-' + 'inverting') closes up."""
    out = ""
    for p in filter(None, (re.sub(r"\s+", " ", p).strip() for p in parts)):
        out += p if not out or re.search(r"\w-$", out) else " " + p
    return out


def header(line):
    """{'min': centre, 'typ': .., 'max': .., 'unit': .., 'left': start of MIN} of a header line, else None."""
    pos = {}
    for m in re.finditer(r"\S+", line):
        k = m.group().upper().rstrip(".")
        k = {"NOM": "TYP", "UNITS": "UNIT"}.get(k, k)
        if k in ("MIN", "TYP", "MAX", "UNIT") and k.lower() not in pos:
            pos[k.lower()] = (m.start() + m.end()) / 2
            if k == "MIN":
                pos["left"] = m.start()
    if not {"min", "max", "unit"} <= pos.keys() or not pos["min"] < pos["max"] < pos["unit"]:
        return None
    return pos


def split_values(line, h):
    """(text left of the value columns, [(centre, text)] right of them, problem or '')."""
    runs = list(RUN.finditer(line))
    right = [m for m in runs if m.start() >= h["left"] - NEAR]
    left = line[:right[0].start()] if right else line
    over = any(m.start() < h["left"] - NEAR and m.end() > h["min"] for m in runs)
    return left.rstrip(), [((m.start() + m.end()) / 2, m.group()) for m in right], (
        "text runs into the MIN column" if over else "")


def place(cells, cols):
    """({column: text}, problem or ''): each cell to its nearest column; a cell midway between two is a problem."""
    out = {}
    for x, text in cells:
        near = sorted(cols, key=lambda c: abs(cols[c] - x))
        a, b = (abs(cols[c] - x) for c in near[:2])
        if b - a < 0.2 * abs(cols[near[0]] - cols[near[1]]):
            a, b = sorted(near[:2], key=cols.get)
            return out, f"cell {text!r} sits between {a.upper()} and {b.upper()}"
        if near[0] in out:
            return out, f"two cells in {near[0].upper()}"
        out[near[0]] = text
    return out, ""


def columns(lefts):
    """(symbol start or None, label start, conditions start or None) from where the cells left of MIN start."""
    starts = sorted((m.start(), " " in m.group()) for t in lefts for m in RUN.finditer(t))
    groups = []
    for s in starts:
        if groups and s[0] - groups[-1][-1][0] <= 3:
            groups[-1].append(s)
        else:
            groups.append([s])
    top = sorted(sorted(groups, key=len, reverse=True)[:3])
    at = [int(statistics.median_low([x for x, _ in g])) for g in top]
    if len(top) == 3:
        return tuple(at)
    if len(top) == 2:  # symbol + label, or label + conditions: a symbol is one word
        one_word = sum(not spaced for _, spaced in top[0]) * 2 > len(top[0])
        return (at[0], at[1], None) if one_word else (None, at[0], at[1])
    return None, at[0] if at else 0, None


def split_text(lefts, cols):
    """[[symbol, label, conditions, cut by position]] per line. A label one space from its conditions is cut at the
    word nearest to where the conditions of the lines around it start."""
    sym_x, _label_x, cond_x = cols
    clean = {}
    if cond_x is not None:
        for i, t in enumerate(lefts):
            hits = [m.start() for m in RUN.finditer(t) if abs(m.start() - cond_x) <= DRIFT]
            if hits:
                clean[i] = min(hits, key=lambda x: abs(x - cond_x))
    out = []
    for i, t in enumerate(lefts):
        cut, by_pos = len(t), False
        if i in clean:
            cut = clean[i]
        elif cond_x is not None:
            close = [j for j in clean if abs(j - i) <= 2]
            want = clean[min(close, key=lambda j: abs(j - i))] if close else cond_x
            words = [m.start() for m in re.finditer(r"\S+", t)]
            best = min(words, key=lambda x: abs(x - want), default=None)
            if best is not None and abs(best - want) <= DRIFT and len(t) > want + 1:
                cut, by_pos = best, True
            elif words and words[0] > want:
                cut = words[0]
        text, cond, sym = t[:cut], t[cut:], ""
        m = re.match(r"\s*(\S+)(?: \(\d+\))?", text)
        if sym_x is not None and m and m.start(1) <= sym_x + 3:
            sym, text = m.group(1), text[m.end():]
        out.append([sym, text.strip(), cond.strip(), by_pos])
    return out


def split_gaps(anchors, frags):
    """Give the wrapped lines between value lines to the row above or below. Cells are centred on their value line, so
    pick the split with the least difference between lines above and below, label and conditions counted apart.
    frags[i] are the lines before anchors[i], frags[-1] those after the last. -> [(above, below, difference)]"""
    def cost(above, below):
        return sum(abs(sum(bool(f[c]) for f in above) - sum(bool(f[c]) for f in below)) for c in (1, 2))
    best = {0: (0, [])}  # lines of the gap above this anchor that belong to the row before -> (cost, rows so far)
    for i in range(len(anchors)):
        nxt, last = {}, i == len(anchors) - 1
        for used, (c0, done) in best.items():
            above, gap = frags[i][used:], frags[i + 1]
            for k in ([len(gap)] if last else range(len(gap) + 1)):
                c = cost(above, gap[:k])
                if k not in nxt or c0 + c < nxt[k][0]:
                    nxt[k] = (c0 + c, done + [(above, gap[:k], c)])
        best = nxt
    return min(best.values(), key=lambda v: v[0])[1]


def group_rows(lines):
    """One table section's lines, each {'text': split_text's entry, 'vals': dict or None}, -> [row dict, check]."""
    anchors, frags = [], [[]]
    for ln in lines:
        if ln["vals"] is None:
            frags[-1].append(list(ln["text"]))
        else:
            anchors.append({"sym": ln["text"][0], "label": ln["text"][1], "cond": ln["text"][2], "vals": ln["vals"],
                            "by_pos": ln["text"][3], "merged": None})
            frags.append([])
    if not anchors:
        return []
    for i, gap in enumerate(frags):  # a symbol on a line of its own spans the rows above and below it
        for f in gap:
            if not f[0]:
                continue
            near = [a for a in anchors[max(0, i - 1):i + 1] if not a["sym"]]
            if len(near) == 1 and not f[1] and not f[2]:
                continue  # alone on its line and not between two rows without a symbol: a one-word section title
            for lo, hi in zip(range(i - 2, -1, -1), range(i + 1, len(anchors))):  # and the next ones out, in pairs
                if len(near) % 2 or anchors[lo]["sym"] or anchors[hi]["sym"]:
                    break
                near += [anchors[lo], anchors[hi]]
            for a in near:
                a["sym"], a["merged"] = f[0], (i, f[0])
            if f[1] and len(near) >= 2 and not any(a["label"] for a in near):
                for a in near:
                    a["label"] = f[1]
                f[1] = ""
        frags[i] = [f for f in gap if f[1] or f[2]]
    own = [bool(a["sym"]) for a in anchors]
    for i in range(1, len(anchors) - 1):  # a symbol on the middle one of three rows
        if own[i] and not own[i - 1] and not own[i + 1]:
            anchors[i - 1]["sym"] = anchors[i + 1]["sym"] = anchors[i]["sym"]
    rows = []
    for a, (above, below, diff) in zip(anchors, split_gaps(anchors, frags)):
        rows.append([a, join([f[1] for f in above] + [a["label"]] + [f[1] for f in below]),
                     join([f[2] for f in above] + [a["cond"]] + [f[2] for f in below]),
                     "wrapped lines not centred on the value line" if diff else
                     "label and conditions cut by position" if a["by_pos"] or any(f[3] for f in above + below) else ""])
    for r, s in zip(rows, rows[1:]):  # one label wrapped over both rows of a merged cell
        if r[0]["merged"] and r[0]["merged"] == s[0]["merged"] and re.match(r"[a-z(]", s[1]):
            r[1] = s[1] = join([r[1], s[1]])
    return rows


def parse(text):
    """`pdftotext -layout` text -> ([frozen row], [problem]). Row ids count from 1 through all the tables."""
    rows, problems, h, body = [], [], None, []

    def flush():
        if h is None or not body:
            return
        full = [[x for x, _ in c] for _, c, _ in body if len(c) == 4]
        cols = {k: h[k] for k in ("min", "typ", "max", "unit") if k in h}
        if len(cols) == 4 and full:  # where the numbers really stand; the header can sit to one side
            cols = {k: statistics.median(c[i] for c in full) for i, k in enumerate(cols)}
        pos = columns([t for t, _, _ in body])
        section = []
        sections = [section]
        for (left, cells, over), txt in zip(body, split_text([t for t, _, _ in body], pos)):
            vals, why = place(cells, cols)
            why = over or why
            has = any(cell(vals.get(k)) for k in ("min", "typ", "max"))
            if not why and has and not cell(vals.get("unit")):
                why = "no unit on the value line"
            runs = RUN.findall(left)
            if why:
                problems.append(f"LEFT OUT | {why} | {join([left] + [c for _, c in cells])}")
                sections.append(section := [])
            elif (not cells and pos[0] is not None and len(runs) == 1 and " " in runs[0]
                  and not re.fullmatch(r"\S+ \(\d+\)", runs[0]) and len(left) - len(left.lstrip()) <= pos[0] + 3):
                sections.append(section := [])  # a section title: one text from the symbol column on
            else:
                section.append({"text": txt, "vals": vals if has else None})
        for sec in sections:
            for a, label, cond, check in group_rows(sec):
                row = {"row_id": len(rows) + 1, "raw_label": label, "symbol": a["sym"], "conditions": cell(cond) or "",
                       **{k: cell(a["vals"].get(k)) for k in ("min", "typ", "max")}, "unit": cell(a["vals"]["unit"])}
                rows.append(MappingProxyType(row))
                if not a["sym"] and pos[0] is not None:
                    check = "no symbol found"
                if check:
                    problems.append(f"CHECK | row {row['row_id']} | {check} | {row['symbol']} {label}")

    for line in re.split(r"\n|(?=\f)", text):
        new = header(line)
        if new or line.startswith("\f") or END.search(line):
            flush()
            h, body = new, []
        elif h and line.strip():
            body.append(split_values(line, h))
    flush()
    return rows, problems


def page_text(pdf, first, last):
    err = D.check_file(str(pdf))
    if err:
        raise ValueError(err)
    rc, text, err = D.run(["pdftotext", "-layout", "-f", str(first), "-l", str(last), str(pdf), "-"])
    if rc:
        raise ValueError(f"pdftotext failed: {err.strip()}")
    return text


# ---- stage 2: match ----

def as_id(v):
    """An id as int (the model may quote it), or None."""
    if isinstance(v, bool):
        return None
    try:
        return int(v) if not isinstance(v, float) or v == int(v) else None
    except (TypeError, ValueError, OverflowError):
        return None


def prompt(rows, targets):
    """The request: row metadata (META, no values) and targets, one JSON object per line."""
    def dump(items, keys):
        return "\n".join(json.dumps({k: i.get(k, "") for k in keys}, ensure_ascii=False) for i in items)
    return f"ROWS\n{dump(rows, META)}\n\nTARGETS\n{dump(targets, ('target_id', 'label', 'symbol', 'unit'))}"


def match(rows, targets, url=local.URL):
    """{target_id: row_id or None} from the local model. ValueError when the reply is not a JSON array."""
    reply, _t = local.chat(prompt(rows, targets), max_tokens=200 + 40 * len(targets), url=url, system=SYSTEM,
                           temperature=0.0, schema=SCHEMA)
    m = re.search(r"\[.*\]", reply, re.S)
    try:
        items = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        items = None
    if items is None:
        raise ValueError(f"the model's reply is not a JSON array: {reply[-120:]!r}")
    known, out = {r["row_id"] for r in rows}, {}
    for it in items:
        if not isinstance(it, dict) or (t := as_id(it.get("target_id"))) is None:
            continue
        r = as_id(it.get("row_id"))
        r = r if r in known else None
        out[t] = r if out.get(t, r) == r else None  # two different answers for one target: neither
    return out


# ---- stage 3: join ----

def plain(s):
    """A symbol or unit for comparing: no spaces or underscores, one code point for micro and ohm."""
    return re.sub(r"[\s_]+", "", s or "").replace("μ", "µ").replace("\u2126", "Ω").lower()


def same_unit(a, b):
    """Units compare with case (mV is not MV)."""
    def u(s):
        return re.sub(r"\s+", "", s or "").replace("μ", "µ").replace("\u2126", "Ω")
    return u(a) == u(b)


def join_rows(rows, targets, matched):
    """One result per target, in target order: the frozen row's own fields, or status not_found."""
    by_id, out = {r["row_id"]: r for r in rows}, []
    for t in targets:
        tid = as_id(t["target_id"])
        r = by_id.get(matched.get(tid))
        if r is None:
            out.append({"target_id": tid, "status": "not_found"})
            continue
        also = [o["row_id"] for o in rows if o["row_id"] != r["row_id"]
                and plain(o["symbol"]) == plain(r["symbol"]) and same_unit(o["unit"], r["unit"])]
        out.append({"target_id": tid, "status": "found",
                    "symbol_match": not t.get("symbol") or plain(t["symbol"]) == plain(r["symbol"]),
                    "unit_match": not t.get("unit") or same_unit(t["unit"], r["unit"]),
                    **({"also": also} if also else {}), **r})
    return out


def load_targets(path):
    targets = json.loads(Path(path).read_text())
    if not isinstance(targets, list) or not all(isinstance(t, dict) and t.get("label") for t in targets):
        raise ValueError("targets must be a JSON array of objects with target_id, label, symbol, unit")
    ids = [as_id(t.get("target_id")) for t in targets]
    if None in ids or len(set(ids)) != len(ids):
        raise ValueError("every target needs its own whole-number target_id")
    return [{**t, "target_id": i} for t, i in zip(targets, ids)]


def main(argv=None):
    argv, opts, args = list(sys.argv[1:] if argv is None else argv), {}, []
    while argv:
        a = argv.pop(0)
        if a.startswith("--") and argv:
            opts[a] = argv.pop(0)
        else:
            args.append(a)
    pages = re.fullmatch(r"(\d+)(?:-(\d+))?", opts.get("--pages", ""))
    need = {"rows": {"--pages"}, "match": {"--pages", "--targets"}}.get(args[0] if args else "")
    if len(args) != 2 or not need or not pages or not need <= opts.keys() <= need | {"--out", "--url"}:
        print(__doc__)
        return 1
    try:
        out = Path(opts["--out"]).resolve() if "--out" in opts else None
        if out and out.is_relative_to(ROOT / "parts"):
            raise ValueError("--out may not be inside parts/")
        targets = load_targets(opts["--targets"]) if args[0] == "match" else None
        rows, problems = parse(page_text(args[1], pages[1], pages[2] or pages[1]))
        for p in problems:
            print(p, file=sys.stderr)
        if not rows:
            raise ValueError("no MIN/TYP/MAX table row on those pages")
        result = [dict(r) for r in rows]
        if targets is not None:
            result = join_rows(rows, targets, match(rows, targets, opts.get("--url", local.URL)))
    except (ValueError, OSError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    text = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in result) + "\n]"
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n")
    else:
        print(text)
    found = [r for r in result if r.get("status") == "found"]
    odd = [r["target_id"] for r in found if not (r["symbol_match"] and r["unit_match"])]
    print(f"{len(rows)} rows, {len(problems)} problems" + ("" if targets is None else
          f" | {len(targets)} targets, {len(found)} found, {len(targets) - len(found)} not_found"
          f" | symbol or unit differs: {odd or 'none'}"), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
