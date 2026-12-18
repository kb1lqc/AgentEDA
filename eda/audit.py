"""Corroboration audit: two blind reads of every cited row, one from the page image and one from the PDF text layer,
compared with the stored row by a script. A CHECK, never a source of values for component.toml.

    python -m eda.audit tasks <Value> [<Value> ...]
        Write the blind read tasks of each part to out/audit/<Value>/: tasks.json (per row: key, PDF, page, the
        cite's table and row words, symbol and name; never the stored numbers, unit or conditions), img/<pdf>-p<n>.png
        (the cited pages at 200 dpi, for the image reader) and txt/<pdf>-p<n>.txt (`pdftotext -layout` of the same
        pages, for the text reader). Rows with no number to compare (curve rows) are not tasks. One line per part.
    python -m eda.audit record <Value> image|text <reads.json> [--dry-run]
        File one reader's blind reads into parts/<Mfr>/<Value>/audit.json (committed evidence), replacing that
        channel's earlier reads. Every read must name a task of the current tasks.json; each is stored with the
        task's ident, so a row whose cite, symbol or name changes needs a new read. FAIL, writing nothing, on an
        unknown key or a malformed read. --dry-run only validates (what a reader runs on its own file).
    python -m eda.audit pages [<Value> ...]
        Store the numbers printed on each read's cited page (from out/audit/<Value>/txt/, `pdftotext` of the PDF)
        in audit.json, so the conditions fallback below works in a clone without the PDFs. `record` does this
        too; `pages` fills it in for reads recorded before. Writes nothing else.
    python -m eda.audit check [<Value> ...] [--rows]
        Compare both channels with each stored row. Per part one line: `<Value> | <n> rows | CORROBORATED <a> |
        MISMATCH <b> | UNSURE <c> | NO READ <d>`; --rows adds one line per row that is not CORROBORATED:
        `<Ref> | <verdict> | <why>`. Exit 2 when any row is MISMATCH.
    python -m eda.audit plant [<Value> ...] [--seed <n>]
        Planted-error test: for every corroborated row, change a copy of the stored row the ways a transcription
        goes wrong (a digit, a decimal prefix, swapped columns, a dropped bound, a value moved to another column of
        a MIN/TYP/MAX table, a sign, the neighbour row's numbers, a condition number) and count how often the comparison still calls it CORROBORATED (a miss).
        Prints the detection rate per kind of error. Reads only; writes nothing.
    python -m eda.audit sample [<Value> ...] [--n <n>] [--seed <n>]
        A random sample of corroborated rows no block analysis reads, spread over parts and row kinds, for the
        engineer's spot check (show them with `eda.review sheet`). With 0 errors found in n rows, the rate of rows
        corroborated wrongly is below 3/n at 95 % confidence; the line says so.

A row is CORROBORATED when:
  - both channels hold a current read of it (same task ident, same datasheet sha256),
  - in each channel exactly one printed candidate line equals the stored row: the same numbers in the same columns
    after unit conversion to SI (stored conventions sym, typ_pm, tol_pct, min_ref / max_ref / typ_ref honoured),
    or, for a text row, the same numbers and words,
  - every number in the stored conditions appears in that candidate's row or table conditions; or, when no
    candidate meets that, exactly one candidate equals the row and the numbers it leaves out are printed within
    6 lines of its value on the cited page's text, and every number it did copy is in the stored conditions (a
    reader that did not copy all of a test-method column),
  - and eda.extract.table_xcheck does not DISAGREE with the row.
MISMATCH: a channel read the row and it differs (numbers, columns, unit, or a stored condition number printed
nowhere on the cited page).
UNSURE: anything else (a stored condition number the reader left out, a
channel did not find the row, a printed cell the script cannot parse, several candidates equal the row). A
corroboration is no review mark: `reviewed` stays the engineer's. Rows no block analysis reads are accepted for the
library when reviewed or corroborated (docs/CLI.md, eda.audit).
"""

import datetime
import hashlib
import json
import random
import re
import subprocess
import sys
from pathlib import Path

from .extract import ds_index as D
from .extract import table_xcheck as T
from .part import ROOT, find, part_dirs, read_toml, variants_of
from .units import to_si

CHANNELS = ("image", "text")
FIELDS = ("min", "typ", "max")
CITE_HEAD = re.compile(r"^DS (?:PDF )?p\.\d+(?:-\d+)? ?(?:\([^()]+\.pdf\))?,\s*")
REL = 1e-9


# ---------------------------------------------------------------- rows and tasks

def stored_rows(folder):
    """{key: row} of every parameter row a review covers: [param] rows, and each family variant's own rows as
    `variant.<V>.<key>` (merged over the shared row of that key, when there is one)."""
    data = read_toml(Path(folder) / "component.toml")
    rows = dict(data.get("param", {}))
    for v, table in variants_of(folder).items():
        for k, t in table.get("param", {}).items():
            rows[f"variant.{v}.{k}"] = {**data.get("param", {}).get(k, {}), **t}
    return rows


def auditable(row):
    """None when the row can be audited, else why not (a curve read by eye has no text-layer counterpart)."""
    if row.get("curve"):
        return "curve row: read from a figure, no text layer to corroborate it"
    if not row.get("text") and not any(f in row for f in FIELDS):
        return "row has no number and no text"
    return None


def row_label(cite):
    """The cite without its 'DS p.<n>,' head: the table and row words the reader looks for."""
    return CITE_HEAD.sub("", cite or "").strip()


def task_of(folder, key, row):
    """The blind task of one row ({key, pdf, page, printed, label, symbol, name, ident}), or (None, why)."""
    from .review import row_page
    pdf, pn, printed = row_page(Path(folder), row)
    if pdf is None:
        return None, printed
    t = {"key": key, "pdf": pdf.name, "page": pn, "printed": printed, "label": row_label(row.get("cite")),
         "symbol": row.get("symbol", ""), "name": row.get("name", "")}
    t["ident"] = ident(t)
    return t, None


def ident(task):
    """12 hex digits over what a reader was asked: the row's key, PDF, page, cite words, symbol and name."""
    keep = {k: task.get(k) for k in ("key", "pdf", "page", "label", "symbol", "name")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def out_dir(folder):
    return ROOT / "out" / "audit" / Path(folder).name


def page_stem(pdf, pn):
    return f"{Path(pdf).stem}-p{pn}"


def cmd_tasks(names):
    for name in names:
        folder = find(name)[0]
        rows = stored_rows(folder)
        tasks, skipped, missing = [], {}, []
        for key, row in rows.items():
            why = auditable(row)
            if why:
                skipped[key] = why
                continue
            t, why = task_of(folder, key, row)
            if t is None:
                missing.append(f"{key}: {why}")
                continue
            tasks.append(t)
        od = out_dir(folder)
        (od / "img").mkdir(parents=True, exist_ok=True)
        (od / "txt").mkdir(parents=True, exist_ok=True)
        pdfs = pdf_paths(folder)
        for pdf_name, pn in sorted({(t["pdf"], t["page"]) for t in tasks}):
            stem = od / "img" / page_stem(pdf_name, pn)
            if not stem.with_suffix(".png").exists():
                subprocess.run(["pdftoppm", "-r", "200", "-f", str(pn), "-l", str(pn), "-png", "-singlefile",
                                str(pdfs[pdf_name]), str(stem)], check=True)
            txt = od / "txt" / (page_stem(pdf_name, pn) + ".txt")
            subprocess.run(["pdftotext", "-layout", "-f", str(pn), "-l", str(pn), str(pdfs[pdf_name]), str(txt)],
                           check=True)
        for t in tasks:
            t["image"] = f"img/{page_stem(t['pdf'], t['page'])}.png"
            t["text"] = f"txt/{page_stem(t['pdf'], t['page'])}.txt"
        (od / "tasks.json").write_text(json.dumps({"part": folder.name, "tasks": tasks, "not_audited": skipped,
                                                   "no_page": missing}, indent=1, ensure_ascii=False) + "\n")
        pages = len({(t["pdf"], t["page"]) for t in tasks})
        print(f"{folder.name} | {len(tasks)} tasks on {pages} pages | {len(skipped)} not audited | "
              f"{len(missing)} without a page | {od.relative_to(ROOT)}/tasks.json")
        for m in missing:
            print(f"  no page: {m}")
    return 0


def pdf_paths(folder):
    """{pdf file name: path} of the datasheets a part cites."""
    from .fetch import needs
    return {Path(f).name: ROOT / f for f, _url, _sha in needs(Path(folder))}


def sheet_shas(folder):
    """{pdf file name: sha256} for each datasheet the part cites: the recorded sha256, else the file's own."""
    from .fetch import needs, sha256
    out = {}
    for f, _url, sha in needs(Path(folder)):
        p = ROOT / f
        out[Path(f).name] = sha or (sha256(p) if p.is_file() else "")
    return out


# ---------------------------------------------------------------- record

def audit_file(folder):
    return Path(folder) / "audit.json"


def load_audit(folder):
    f = audit_file(folder)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def check_read(key, r):
    """Why a read is malformed, or None."""
    if not isinstance(r, dict) or r.get("status") not in ("found", "not_found", "unreadable"):
        return f"{key}: status must be found, not_found or unreadable"
    cands = r.get("candidates", [])
    if r["status"] == "found" and not cands:
        return f"{key}: found with no candidates"
    for c in cands:
        if not isinstance(c, dict) or not isinstance(c.get("cells"), dict):
            return f"{key}: each candidate needs a cells table"
        if set(c["cells"]) - {"min", "typ", "max", "value"}:
            return f"{key}: cells may only be min, typ, max or value"
        for k in ("unit", "conditions", "table_conditions"):
            if not isinstance(c.get(k, ""), str):
                return f"{key}: {k} must be text"
    return None


def cmd_record(args):
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    if len(args) != 3 or args[1] not in CHANNELS:
        print("usage: python -m eda.audit record <Value> image|text <reads.json>")
        return 2
    folder = find(args[0])[0]
    tasks_file = out_dir(folder) / "tasks.json"
    if not tasks_file.exists():
        print(f"FAIL: no {tasks_file.relative_to(ROOT)}: run eda.audit tasks {folder.name} first")
        return 2
    tasks = {t["key"]: t for t in json.loads(tasks_file.read_text())["tasks"]}
    rows = stored_rows(folder)
    reads = json.loads(Path(args[2]).read_text(encoding="utf-8"))
    reads = reads.get("reads", reads)
    problems = []
    for key, r in reads.items():
        if key not in tasks:
            problems.append(f"{key}: not a task in tasks.json")
            continue
        t, why = task_of(folder, key, rows.get(key, {})) if key in rows else (None, "row gone")
        if t is None or t["ident"] != tasks[key]["ident"]:
            problems.append(f"{key}: task changed since eda.audit tasks ({why or 'cite, symbol or name'}); "
                            "run tasks again and read it again")
            continue
        p = check_read(key, r)
        if p:
            problems.append(p)
    if problems:
        print("FAIL: nothing written")
        for p in problems:
            print(f"  {p}")
        return 2
    missing = sorted(set(tasks) - set(reads))
    if dry:
        print(f"{folder.name} | {args[1]} | {len(reads)} reads valid | {len(missing)} tasks without a read | "
              "nothing written (--dry-run)")
        for k in missing:
            print(f"  no read: {k}")
        return 0
    audit = load_audit(folder)
    audit.setdefault("datasheets", {}).update({k: v for k, v in sheet_shas(folder).items()
                                               if k in {tasks[key]["pdf"] for key in reads}})
    audit[args[1]] = {"date": datetime.date.today().isoformat(), "reads": {
        key: {"ident": tasks[key]["ident"], "pdf": tasks[key]["pdf"], "page": tasks[key]["page"],
              "status": r["status"], "candidates": [norm_candidate(c) for c in r.get("candidates", [])],
              **({"note": r["note"]} if r.get("note") else {})}
        for key, r in sorted(reads.items())}}
    add_pages(folder, audit)
    write_audit(folder, audit)
    print(f"{folder.name} | {args[1]} | {len(reads)} reads recorded | {len(missing)} tasks without a read | "
          f"{audit_file(folder).relative_to(ROOT)}")
    for k in missing:
        print(f"  no read: {k}")
    return 0


def add_pages(folder, audit):
    """Store the numbers printed on every page a read cites (from the task's pdftotext page); how many pages
    lacked their text."""
    out = out_dir(folder) / "txt"
    pages, missing = {}, 0
    for ch in CHANNELS:
        for r in audit.get(ch, {}).get("reads", {}).values():
            k = page_key(r["pdf"], r["page"])
            if k in pages:
                continue
            f = out / (page_stem(r["pdf"], r["page"]) + ".txt")
            if f.exists():
                pages[k] = [sorted(numbers(line)) for line in
                            f.read_text(encoding="utf-8", errors="replace").splitlines()]
            elif k in audit.get("pages", {}):
                pages[k] = audit["pages"][k]
            else:
                missing += 1
    audit["pages"] = pages
    return missing


def cmd_pages(names):
    for folder in folders_of(names):
        audit = load_audit(folder)
        missing = add_pages(folder, audit)
        write_audit(folder, audit)
        print(f"{folder.name} | {len(audit['pages'])} pages stored | {missing} pages without text "
              f"(run eda.audit tasks {folder.name})")
    return 0


def norm_candidate(c):
    out = {"cells": {k: str(v) for k, v in c["cells"].items() if str(v).strip()}}
    for k in ("unit", "conditions", "table_conditions"):
        if c.get(k):
            out[k] = c[k]
    return out


def write_audit(folder, audit):
    """One read per line, so a diff shows which rows were read again."""
    lines = ["{", f' "datasheets": {json.dumps(audit.get("datasheets", {}), sort_keys=True)}']
    if audit.get("pages"):
        lines[-1] += ","
        lines.append(' "pages": {')
        items = sorted(audit["pages"].items())
        for i, (k, v) in enumerate(items):
            lines.append(f"  {json.dumps(k)}: {json.dumps(v)}" + ("," if i < len(items) - 1 else ""))
        lines.append(" }")
    for ch in CHANNELS:
        if ch not in audit:
            continue
        lines[-1] += ","
        lines.append(f' "{ch}": {{"date": {json.dumps(audit[ch]["date"])}, "reads": {{')
        items = sorted(audit[ch]["reads"].items())
        for i, (k, r) in enumerate(items):
            lines.append(f"  {json.dumps(k)}: {json.dumps(r, ensure_ascii=False, sort_keys=True)}"
                         + ("," if i < len(items) - 1 else ""))
        lines.append(" }}")
    lines.append("}")
    audit_file(folder).write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- parsing printed cells

UNIT_WORDS = [("µ", "u"), ("μ", "u"), ("Ω", "ohm"), ("Ω", "ohm"), ("°C", "degC"), ("℃", "degC"), ("°", "deg"),
              ("Ohm", "ohm"), ("ohms", "ohm"), ("OHM", "ohm")]
NUM = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)"
DASHES = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2010": "-", "\u2011": "-", "\uff5e": "~", "\uff0b": "+",
                        "\u00a0": " ", "\u2009": " ", "\u202f": " "})


def norm_text(s):
    s = (s or "").translate(DASHES).replace("+/-", "±").replace("+-", "±")
    return " ".join(s.split())


def norm_unit(u):
    u = norm_text(u).strip("() ")
    for a, b in UNIT_WORDS:
        u = u.replace(a, b)
    u = u.replace(" ", "").replace("·", "*").replace("√Hz", "rtHz").replace("sqrt(Hz)", "rtHz")
    if u in ("V/V", "A/A"):  # a gain: dimensionless
        return ""
    u = {"Bits": "bits", "bit": "bits", "Bit": "bits", "LSBs": "LSB", "g/1000pcs": "mg", "g/1000pieces": "mg",
         "×10-6/K": "ppm/degC", "x10-6/K": "ppm/degC", "×10-6/degC": "ppm/degC"}.get(u, u)
    if re.search(r"(?i)(sample/s|sps)$", u):
        u = re.sub(r"^K", "k", re.sub(r"(?i)sample/s$|sps$", "Hz", u))
    u = re.sub(r"PP$", "pp", u) if re.match(r"^[munpf]?[VA]PP$", u) else u
    return {"degC/W": "degC/W", "K/W": "degC/W", "Vrms": "V", "V(rms)": "V", "ppm/K": "ppm/degC"}.get(u, u)


def unit_scale(u):
    """(factor to SI, SI base) of a unit string; ValueError when unknown."""
    u = norm_unit(u)
    if u in ("", "-"):
        return 1.0, ""
    m = re.match(r"^([munpk]?)S$", u)  # siemens (gfs): not an eda.units unit
    if m:
        return {"": 1.0, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "k": 1e3}[m[1]], "S"
    if u == "K":
        raise ValueError("unit K: kelvin or kilo, not comparable")
    return to_si(1.0, u)


def clean_cell(s):
    """A printed cell without footnote markers and filler words."""
    s = norm_text(s)
    s = re.sub(r"\((?:\d{1,2}|[a-z])\)", " ", s)  # (1) footnote markers
    s = re.sub(r"\*\d+", " ", s)                   # *1 footnote markers
    s = s.replace("≦", "≤").replace("≧", "≥")
    s = re.sub(r"^[A-Za-z][A-Za-z .]*:\s*(?=\S)", "", s.strip())      # Capacitance Change:Within ±5
    s = re.sub(r"(?<=\S)\s+\([A-Za-z][^()]*\)$", "", s)               # 47 to 1 M (E24,E96)
    s = re.sub(r"^[A-Za-z][A-Za-z.]*\s*(?=[≤≥<>])", "", s.strip())  # DF≦0.025: the symbol before the bound
    s = re.sub(r"^(?:DC|AC)\s+(?=[\d.])", "", s)                    # DC 50: the voltage kind, not a number
    s = re.sub(r"(?i)^(within|more than|less than|over|under|below|above|at least|max\.?|min\.?|typ\.?|approx\.?)\s+", r"\1 ", s)
    return " ".join(s.split())


def parse_cell(s):
    """A printed cell -> one item, None (blank) or raises ValueError:
    ('num', x) | ('pm', x) | ('ref', name, x) | ('range', a, b) | ('tol', a, b) | ('asym', a, up, down) |
    ('max', x) | ('min', x) | ('pct', x), each number a float as printed (before unit conversion), plus a unit
    found inside the cell (or '')."""
    s = clean_cell(s)
    m = re.match(rf"^\(\s*({NUM})\s*\)$", s)  # a reference dimension printed in brackets: (0.3)
    if m:
        s = m[1]
    m = re.match(rf"^\d+\s*[xX×]\s*\(\s*({NUM})\s*\)$", s)  # 8X (1.4): a count of a reference dimension
    if m:
        s = m[1]
    m = re.match(r"^(\d+)\s*[xX×]$", s)       # a count printed as 10X
    if m:
        s = m[1]
    if s in ("", "-", "--", "---", "—", "n/a", "N/A", "–"):
        return None, ""
    low = s.lower()
    unit = ""
    m = re.match(rf"^(.*?{NUM})\s*([A-Za-zµμΩ°℃%][A-Za-zµμΩ°℃%/·*.()0-9]*)$", s)
    if m:
        s, unit = m[1].strip(), m[2].strip()
        if unit.lower() in ("max", "max.", "min", "min.", "typ", "typ."):
            s, unit = f"{s} {unit}", ""
    if unit in ("k", "M", "G") and re.search(r"\bto\b|~", s):
        raise ValueError(f"cell {s!r}: prefix {unit!r} printed on one end of a range")
    low = s.lower()
    num = re.compile(rf"^{NUM}$")
    f = lambda x: float(x.replace(" ", ""))  # noqa: E731
    if num.match(s.replace(" ", "")):
        return ("num", f(s)), unit
    m = re.match(rf"^±\s*({NUM})$", s)
    if m:
        return ("pm", f(m[1])), unit
    m = re.match(rf"^(?:within\s+)?±\s*({NUM})$", low)
    if m:
        return ("pm", f(m[1])), unit
    m = re.match(rf"^({NUM})\s*±\s*({NUM})$", s)
    if m:
        return ("tol", f(m[1]), f(m[2])), unit
    m = re.match(rf"^({NUM})\s*\+\s*({NUM})\s*/?\s*-\s*({NUM})$", s)
    if m:
        return ("asym", f(m[1]), f(m[2]), f(m[3])), unit
    m = re.match(rf"^({NUM})\s*(?:to|~|\.\.\.|…)\s*({NUM})$", low)
    if m:
        return ("range", f(m[1]), f(m[2])), unit
    m = re.match(rf"^({NUM})\s*([A-Za-zµμΩ°℃]+)\s*(?:to|~)\s*({NUM})$", s)  # -40V to 100 (unit V)
    if m and (not unit or norm_unit(m[2]) == norm_unit(unit)):
        return ("range", f(m[1]), f(m[3])), unit or m[2]
    m = re.match(rf"^({NUM})\s+-\s+({NUM})$", s)  # 3.20 - 3.45: a dash between spaces, rising
    if m and 0 <= f(m[1]) < f(m[2]) and not m[1].startswith("-"):
        return ("range", f(m[1]), f(m[2])), unit
    m = re.match(rf"^(?:≤|<=|<|less than|max\.?|under|below)\s*({NUM})$", low) or re.match(rf"^({NUM})\s*max\.?$", low)
    if m:
        return ("max", f(m[1])), unit
    m = re.match(rf"^(?:≥|>=|>|more than|min\.?|over|above|at least)\s*({NUM})$", low) or \
        re.match(rf"^({NUM})\s*min\.?$", low)
    if m:
        return ("min", f(m[1])), unit
    m = re.match(rf"^\(([^()]+)\)\s*(?:([+-])\s*({NUM}))?$", s)  # (V+) - 2, (V+): a pin name in brackets
    if m and re.match(r"^[+-]?[A-Za-z]", m[1]) and not num.match(m[1].replace(" ", "")):
        return ("ref", refname(m[1]), f(m[3]) * (1 if m[2] == "+" else -1) if m[3] else 0.0), unit
    m = re.match(r"^(.+?)\s+to\s+(.+)$", s)  # VS - 0.3 to VS + 20: ends against a pin
    if m and re.search(r"[A-Za-z]", m[1] + m[2]):
        try:
            a, ua = parse_cell(m[1])
            b, ub = parse_cell(m[2])
        except ValueError:
            a = b = None
            ua = ub = ""
        ends_unit = {norm_unit(u) for u in (ua, ub, unit) if u}
        if a and b and {a[0], b[0]} <= {"num", "ref"} and len(ends_unit) <= 1:
            return ("rrange", a, b), unit or ua or ub
    m = re.match(rf"^([A-Za-z][A-Za-z0-9_()+\-]*?)\s*([+-])\s*({NUM})$", s)
    if m and not num.match(m[1]):
        return ("ref", refname(m[1]), f(m[3]) * (1 if m[2] == "+" else -1)), unit
    m = re.match(r"^([A-Za-z][A-Za-z0-9_()]*)$", s)
    if m:
        return ("ref", refname(m[1]), 0.0), unit
    one = re.findall(rf"(?<![\w.]){NUM}(?![\w.])\s*(%|[A-Za-zµμΩ°℃]+\b)?", s)
    if len(s.split()) >= 4 and len(one) == 1 and not re.search(r"[±<>≤≥]", s):  # 95% of the terminations ...
        x = re.search(rf"(?<![\w.])({NUM})(?![\w.])", s)[1]
        return ("num", f(x)), (one[0] if one[0] in ("%",) else unit)
    raise ValueError(f"cell {s!r} not parsed")


def ground(ref):
    """A reference pin name, None for none or GND (a bound relative to GND is an absolute voltage)."""
    name = refname(ref) if ref else None
    if name is None or name == "GND":
        return None
    # one pin, several spellings: -VS / VS- / V- ; +VS / VS+ / V+ ; VOUT / OUT ; VISNSP / ISNSP
    name = {"-VS": "V-", "VS-": "V-", "+VS": "V+", "VS+": "V+"}.get(name, name)
    return name[1:] if len(name) > 2 and name[0] == "V" and name[1].isalnum() else name


def refname(s):
    return re.sub(r"[\s_()]", "", s).upper()


def close(a, b):
    return abs(a - b) <= REL * max(abs(a), abs(b), 1e-30)


# ---------------------------------------------------------------- canonical forms and comparison

def stored_canon(row):
    """([form, ...], SI base) of a stored row. A form is {field: (SI value, ref)} over min, typ, max, 'typ±' (a
    +/- typical) and 'minpct' / 'maxpct' (tol_pct). A convention gives several forms, any of which a printed line
    may show: sym (an unsigned MAX of a +/- quantity) as stored or with min = -max, its TYP plain or +/-; typ_pm
    only as a +/- TYP. Raises ValueError for a unit the script does not know."""
    scale, base = unit_scale(row.get("unit", ""))
    raw = {}
    for fld in FIELDS:
        if fld in row:
            ref = row.get(f"{fld}_ref")
            raw[fld] = (row[fld] * scale, ground(ref))
    if "tol_pct" in row:
        lo, hi = row["tol_pct"]
        raw["minpct"], raw["maxpct"] = (float(lo), None), (float(hi), None)
    forms = []
    mins = [raw]
    if row.get("sym") and "max" in raw:
        mins.append({**raw, "min": (-raw["max"][0], raw["max"][1])})
    for f in mins:
        if "typ" in f and (row.get("typ_pm") or row.get("sym")):
            pm = {k: v for k, v in f.items() if k != "typ"}
            pm["typ±"] = (abs(f["typ"][0]), None)
            forms.append(pm)
            if row.get("typ_pm"):
                continue
        forms.append(f)
    # A bidirectional rating stored as min = -max (a non-polar capacitor's rated voltage, both bounds against the
    # same pin: the voltage across the part) may be printed as the one magnitude: 'DC 50'.
    if not row.get("sym") and "typ" not in raw and "min" in raw and "max" in raw and raw["max"][0] > 0 \
            and close(raw["min"][0], -raw["max"][0]) and raw["min"][1] == raw["max"][1]:
        forms.append({**{k: v for k, v in raw.items() if k != "min"}, "max": (raw["max"][0], None)})
    # A negative quantity (P-channel MOSFET) printed MIN -1, MAX -2 is stored in numeric order (min = -2, max = -1);
    # a lone printed MAX -1 bound is stored as min = -1. The mirror form reads the stored row back in printed order.
    nums = [v for k, (v, ref) in raw.items() if k in FIELDS and not ref]
    if nums and all(v <= 0 for v in nums) and ("min" in raw or "max" in raw) and not row.get("sym") \
            and "numeric order" in row.get("note", ""):
        mirror = {k: v for k, v in raw.items() if k not in ("min", "max")}
        if "min" in raw:
            mirror["max"] = raw["min"]
        if "max" in raw:
            mirror["min"] = raw["max"]
        forms.append(mirror)
    return forms, base


def printed_canon(cand):
    """(canonical form, base unit, single) of a printed candidate, like stored_canon. single: the value cell held
    one bare number whose column the datasheet does not label (it may be stored as min, typ or max)."""
    cells = cand["cells"]
    units = []
    items = {}
    for k, v in cells.items():
        it, u = parse_cell(v)
        if it:
            items[k] = it
            if u:
                units.append(u)
    unit = cand.get("unit", "") or (units[0] if units else "")
    if units and unit and all(u in ("k", "M", "G", "m") for u in units) and len(set(units)) == 1 \
            and not norm_unit(unit)[:1] in ("k", "M", "G", "m"):  # 47 k with the column unit Ω
        unit = units[0] + unit
        units = [unit]
    if units and any(norm_unit(u) != norm_unit(unit) for u in units if not u.endswith("%") or unit.endswith("%")):
        raise ValueError(f"cells print units {sorted(set(units))} against unit {unit!r}")
    scale, base = unit_scale(unit)
    out, single = {}, False

    def put(fld, x, ref=None):
        if fld in out:
            raise ValueError(f"two printed values for {fld}")
        out[fld] = (x * scale, ground(ref))

    for k, it in items.items():
        kind = it[0]
        if k in FIELDS:
            if kind == "num":
                put(k, it[1])
            elif kind == "ref":
                put(k, it[2], it[1])
            elif kind == "pm" and k == "typ":
                out["typ±"] = (abs(it[1]) * scale, None)
            elif kind == "pm":
                put("min", -it[1])
                put("max", it[1])
            elif kind in ("max", "min") and kind == k:
                put(k, it[1])
            elif kind == "num" or (kind == "pct" and k != "typ"):
                put(k + "pct", it[1])
            else:
                raise ValueError(f"{kind} printed in the {k.upper()} column")
        else:  # an unlabeled value cell
            if kind == "num":
                put("any", it[1])
                single = True
            elif kind == "pm":
                put("min", -it[1])
                put("max", it[1])
            elif kind == "tol":
                put("min", it[1] - it[2])
                put("max", it[1] + it[2])
                out["nominal"] = (it[1] * scale, None)
            elif kind == "asym":
                put("min", it[1] - it[3])
                put("max", it[1] + it[2])
                out["nominal"] = (it[1] * scale, None)
            elif kind == "range":
                put("min", min(it[1], it[2]))
                put("max", max(it[1], it[2]))
            elif kind == "rrange":
                for fld, end in (("min", it[1]), ("max", it[2])):
                    put(fld, end[1]) if end[0] == "num" else put(fld, end[2], end[1])
            elif kind in ("max", "min"):
                put(kind, it[1])
            elif kind == "ref":
                raise ValueError("a pin-relative value in an unlabeled column")
    # percent bounds around a typical: MIN -10 %, MAX +10 % printed next to TYP 50 ms
    for k in ("min", "max"):
        v = cells.get(k, "")
        if "%" in v and "%" not in norm_unit(unit) and k in out:
            out[k + "pct"] = (out.pop(k)[0] / scale, None)
    return out, base, single


def compare(row, cand):
    """('match', '') | ('differ', why) | ('unsure', why) of one stored row against one printed candidate."""
    if row.get("text") and not any(f in row for f in FIELDS):
        return compare_text(row, cand)
    try:
        forms, sbase = stored_canon(row)
    except ValueError as e:
        return "unsure", f"stored unit: {e}"
    try:
        p, pbase, single = printed_canon(cand)
    except ValueError as e:
        return "unsure", f"printed: {e}"
    if not p:
        return "differ", "the candidate prints no number"
    if sbase != pbase:
        if not norm_unit(cand.get("unit", "")) and not any(it for it in cand["cells"].values() if "%" in it):
            return "unsure", f"no unit printed with the value (stored {row.get('unit', '')!r})"
        return "differ", f"unit: stored {row.get('unit', '')!r}, printed {cand.get('unit', '')!r}"
    why = None
    for s in forms:
        v, w = compare_form(s, dict(p), single, cand)
        if v == "match":
            return v, w
        why = why or w
    return "differ", why


def compare_form(s, p, single, cand):
    nominal = p.pop("nominal", None)
    if single:
        bare = {k: v for k, v in s.items() if k in FIELDS}
        if len(s) != 1 or len(bare) != 1:
            return "differ", f"printed one number, stored {sorted(s)}"
        (_k, (sv, sref)), = bare.items()
        if (sref and not ref_in(sref, cand)) or not close(sv, p["any"][0]):
            return "differ", f"value: stored {sv:.6g}, printed {p['any'][0]:.6g} (SI)"
        return "match", ""
    if nominal and "typ" in s:
        if not close(s["typ"][0], nominal[0]):
            return "differ", f"nominal: stored typ {s['typ'][0]:.6g}, printed {nominal[0]:.6g} (SI)"
        s = {k: v for k, v in s.items() if k != "typ"}
    if set(s) != set(p):
        return "differ", f"columns: stored {sorted(s)}, printed {sorted(p)}"
    for k in s:
        (sv, sref), (pv, pref) = s[k], p[k]
        if (sref or None) != (pref or None) and not (sref and not pref and ref_in(sref, cand)):
            return "differ", f"{k}: stored relative to {sref or 'nothing'}, printed relative to {pref or 'nothing'}"
        if not close(sv, pv):
            return "differ", f"{k}: stored {sv:.6g}, printed {pv:.6g} (SI)"
    return "match", ""


def ref_in(ref, cand):
    """A stored pin-relative bound printed as a bare number: allowed when the printed line itself names the
    reference pin, as a differential row does ('Differential (VIN+) - (VIN-)' for a bound relative to IN-)."""
    text = refname(norm_text(cand.get("conditions", "")))
    return bool(ref) and ref in text


def numbers(s):
    """Set of absolute numbers in a text (floats)."""
    s = norm_text(s)
    s = re.sub(r"(?i)footnote\s*\*?\(?\d+\)?|\*\d+|\(\d\)", " ", s)
    s = re.sub(r"(?<=\d)\s*[xX\u00d7]\s*(?=\d)", " ", s)  # 3.2x2.5 (a chip size): two numbers
    return {abs(float(x)) for x in re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", s)}


def words(s):
    return set(re.findall(r"[a-z]+", norm_text(s).lower()))


def compare_text(row, cand):
    printed = " ".join(cand["cells"].values())
    pn, sn = numbers(printed), numbers(row["text"])
    if not printed.strip():
        return "differ", "the candidate prints no text"
    if pn - sn:
        return "differ", f"text: printed numbers {sorted(pn - sn)} not in the stored text"
    if not pn and not words(printed) <= words(row["text"]):
        return "differ", f"text: printed words {sorted(words(printed) - words(row['text']))} not in the stored text"
    extra = sn - pn - numbers(cand.get("conditions", "")) - numbers(cand.get("table_conditions", ""))
    if extra and not pn:
        return "differ", f"text: stored numbers {sorted(extra)} not printed"
    return "match", ""


def cand_numbers(cand):
    """Numbers printed with a candidate: its row and table conditions and its cells (a stored condition may quote
    the printed value, as '63.6 g per 1000 pieces' for a weight stored in mg)."""
    return numbers(cand.get("conditions", "")) | numbers(cand.get("table_conditions", "")) | \
        numbers(" ".join(cand["cells"].values()))


def conditions_ok(row, cand):
    """None when every number in the stored conditions is printed with the candidate (its row or table
    conditions, or its row label), else why not."""
    want = numbers(row.get("conditions", ""))
    missing = sorted(want - cand_numbers(cand))
    return None if not missing else f"conditions: stored numbers {', '.join(f'{x:g}' for x in missing)} not printed"


def expand(cands):
    """One candidate per term of a compound value cell: '± 0.5 % + 0.0005 Ω' (two limits added) and '100 || 7'
    with unit 'GΩ || pF' (an impedance printed as R || C). Other candidates pass unchanged."""
    out = []
    for c in cands:
        v = norm_text(c["cells"].get("value", "")) if set(c["cells"]) == {"value"} else ""
        m = re.match(rf"^±\s*\(?\s*({NUM})\s*%\s*\+\s*({NUM})\s*([A-Za-zΩµμ]*)\s*\)?$", v)
        if m:
            cond = f"{c.get('conditions', '')}; printed as {v}"
            out += [{**c, "cells": {"value": f"±{m[1]}"}, "unit": "%", "conditions": cond},
                    {**c, "cells": {"value": f"±{m[2]}"}, "unit": m[3] or c.get("unit", ""), "conditions": cond}]
            continue
        m = re.match(rf"^(.+?)\s+to\s+(.+?),\s*(?:<|≤)\s*({NUM})$", v)  # -0.3 to V3V3 + 0.3, < 4.6: two maxima
        if m:
            cond = f"{c.get('conditions', '')}; printed as {v}"
            out += [{**c, "cells": {"value": f"{m[1]} to {m[2]}"}, "conditions": cond},
                    {**c, "cells": {"value": f"{m[1]} to {m[3]}"}, "conditions": cond},
                    {**c, "cells": {"max": m[2]}, "conditions": cond},
                    {**c, "cells": {"max": m[3]}, "conditions": cond}]
            continue
        units = (c.get("unit") or "").split("||")
        parts = v.split("||")
        if len(parts) == 2 and len(units) == 2:
            out += [{**c, "cells": {"value": parts[i].strip()}, "unit": units[i].strip()} for i in (0, 1)]
            continue
        cells = {k: x for k, x in c["cells"].items()}
        if any("||" in x for x in cells.values()) and len(units) == 2:
            for i in (0, 1):
                out.append({**c, "cells": {k: x.split("||")[i].strip() if "||" in x else x for k, x in cells.items()},
                            "unit": units[i].strip()})
            continue
        out.append(c)
    return out


def page_key(pdf, page):
    return f"{pdf} p{page}"


NEAR = 6  # page lines either side of the printed value that the conditions fallback reads


def near_value(lines, cand):
    """The numbers printed within NEAR lines of the page line that prints the candidate's value (every number of
    its cells on one line); empty when no line, or more than two lines, print them."""
    want = numbers(" ".join(cand["cells"].values()))
    at = [i for i, line in enumerate(lines) if want and want <= set(line)]
    if not at or len(at) > 2:
        return set()
    return {x for i in at for line in lines[max(0, i - NEAR):i + NEAR + 1] for x in line}


def subset_copied(row, cand):
    """True when every number the reader copied into the line's conditions is in the stored conditions (beside
    tolerances '±3' and item numbers 'No.6' / circled digits): the reader left numbers out but changed none."""
    text = norm_text(cand.get("conditions", ""))
    text = re.sub(rf"±\s*{NUM}", " ", text)
    text = re.sub(r"(?i)\bNo\.?\s*\d+|[\u2460-\u2473]", " ", text)
    return numbers(text) <= numbers(row.get("conditions", ""))


def channel_verdict(row, read, page_nums=None):
    """('match'|'differ'|'unsure', why) of one channel's read against the stored row. page_nums: the numbers on each
    line of the cited page, for a candidate that equals the row but did not copy every condition number: those
    numbers must be printed near the value (near_value)."""
    if read["status"] != "found":
        return "unsure", f"reader: {read['status']}" + (f" ({read['note']})" if read.get("note") else "")
    results = [(compare(row, c), c) for c in expand(read["candidates"])]
    hits = [c for (v, _w), c in results if v == "match"]
    if not hits:
        unsure = [w for (v, w), _c in results if v == "unsure"]
        if unsure and len(unsure) == len(results):
            return "unsure", unsure[0]
        return "differ", "; ".join(w for (v, w), _c in results if v == "differ")
    ok = [c for c in hits if conditions_ok(row, c) is None]
    if len(ok) == 1:
        return "match", ""
    if not ok and len(hits) == 1 and page_nums is not None:
        want = numbers(row.get("conditions", ""))
        have = cand_numbers(hits[0])
        if subset_copied(row, hits[0]) and (want - have) <= near_value(page_nums, hits[0]):
            return "match", ""
    if not ok and len(hits) == 1 and subset_copied(row, hits[0]):
        return "unsure", conditions_ok(row, hits[0]) + " (the reader copied only part of them)"
    if not ok and len(hits) == 1 and page_nums is not None:
        missing = numbers(row.get("conditions", "")) - cand_numbers(hits[0])
        if missing <= {x for line in page_nums for x in line}:
            return "unsure", conditions_ok(row, hits[0]) + " with the line (printed elsewhere on the page)"
    if not ok:
        return "differ", conditions_ok(row, hits[0])
    return "unsure", f"{len(ok)} printed lines equal the stored row (conditions do not single one out)"


def verdicts(folder, rows=None, xcheck=True):
    """{key: (verdict, why)} for every stored row: CORROBORATED, MISMATCH, UNSURE, NO READ, NOT AUDITED, STALE."""
    folder = Path(folder)
    rows = stored_rows(folder) if rows is None else rows
    audit = load_audit(folder)
    shas = sheet_shas(folder)
    xc = xcheck_of(folder) if xcheck else {}
    out = {}
    for key, row in rows.items():
        why = auditable(row)
        if why:
            out[key] = ("NOT AUDITED", why)
            continue
        task = None
        per = {}
        for ch in CHANNELS:
            read = audit.get(ch, {}).get("reads", {}).get(key)
            if read is None:
                per[ch] = ("none", "no read")
                continue
            if task is None:
                task = {"key": key, "pdf": read["pdf"], "page": read["page"], "label": row_label(row.get("cite")),
                        "symbol": row.get("symbol", ""), "name": row.get("name", "")}
            want = ident({**task, "pdf": read["pdf"], "page": read["page"]})
            if read["ident"] != want:
                per[ch] = ("stale", "cite, symbol or name changed since the read")
            elif audit.get("datasheets", {}).get(read["pdf"]) not in (None, "", shas.get(read["pdf"], "")):
                per[ch] = ("stale", f"{read['pdf']} changed since the read")
            else:
                nums = audit.get("pages", {}).get(page_key(read["pdf"], read["page"]))
                per[ch] = channel_verdict(row, read, nums)
        out[key] = combine(per, xc.get(key))
    return out


def combine(per, xc):
    kinds = {v for v, _w in per.values()}
    why = "; ".join(f"{ch}: {w}" for ch, (v, w) in per.items() if v != "match")
    if "differ" in kinds:
        return "MISMATCH", why
    if xc and xc[0] == "DISAGREE":
        return "MISMATCH", f"table_xcheck: {xc[1]}"
    if kinds == {"match"}:
        return "CORROBORATED", "image and text reads equal the row" + (" (table_xcheck AGREE)" if xc and
                                                                        xc[0] == "AGREE" else "")
    if kinds == {"none"}:
        return "NO READ", "no blind read yet (eda.audit tasks, then record)"
    if "stale" in kinds:
        return "STALE", why
    return "UNSURE", why


_XC = {}


def xcheck_of(folder):
    """{key: (status, why)} from one table_xcheck run on the part's main datasheet ({} when it is not here)."""
    folder = Path(folder)
    if folder not in _XC:
        file = read_toml(folder / "component.toml")["part"].get("datasheet_file", "")
        pdf = ROOT / file
        res = {}
        if file and not D.check_file(str(pdf)):
            rows, fatal = T.check_rows(str(pdf), str(folder / "component.toml"))
            res = {} if fatal else {k: (s, w) for k, s, w in rows}
        _XC[folder] = res
    return _XC[folder]


def corroborated(folder):
    """{key: True} for each row the audit corroborates (no table_xcheck run: for eda.review list, which must not
    need the PDFs). A table_xcheck DISAGREE is still caught by `eda.audit check` and `eda.review show`."""
    if not audit_file(folder).exists():
        return {}
    return {k: True for k, (v, _w) in verdicts(folder, xcheck=False).items() if v == "CORROBORATED"}


# ---------------------------------------------------------------- check

def folders_of(names):
    return [find(n)[0] for n in names] if names else [d for d in part_dirs() if audit_file(d).exists()]


def cmd_check(args):
    names = [a for a in args if not a.startswith("--")]
    total = {}
    for folder in folders_of(names):
        v = verdicts(folder)
        n = {}
        for _k, (verdict, _w) in v.items():
            n[verdict] = n.get(verdict, 0) + 1
            total[verdict] = total.get(verdict, 0) + 1
        print(f"{folder.name} | {len(v)} rows | " + " | ".join(
            f"{k} {n.get(k, 0)}" for k in ("CORROBORATED", "MISMATCH", "UNSURE", "STALE", "NO READ", "NOT AUDITED")))
        if "--rows" in args:
            for key, (verdict, why) in v.items():
                if verdict != "CORROBORATED":
                    print(f"  {folder.name}:{key} | {verdict} | {why}")
    print("total | " + " | ".join(f"{k} {total.get(k, 0)}" for k in
                                  ("CORROBORATED", "MISMATCH", "UNSURE", "STALE", "NO READ", "NOT AUDITED")))
    return 2 if total.get("MISMATCH") else 0


# ---------------------------------------------------------------- planted errors

def mutations(row, neighbour, rng, labeled=True):
    """[(kind, changed row)] of plausible transcription errors of a row (only those that change it)."""
    out = []
    nums = [f for f in FIELDS if f in row and isinstance(row[f], (int, float))]

    def mut(kind, **changes):
        r = dict(row)
        for k, v in changes.items():
            if v is None:
                r.pop(k, None)
            else:
                r[k] = v
        if r != row:
            out.append((kind, r))

    for f in nums:
        x = row[f]
        s = f"{x:g}"
        digits = [i for i, ch in enumerate(s) if ch.isdigit()]
        if digits:
            i = rng.choice(digits)
            d = str((int(s[i]) + rng.choice((1, 2, 3, 7, 8, 9))) % 10)
            try:
                mut("digit", **{f: float(s[:i] + d + s[i + 1:])})
            except ValueError:
                pass
        if x and not (f == "typ" and (row.get("typ_pm") or row.get("sym"))):  # a +/- typical has no sign
            mut("sign", **{f: -x})
        if x:
            mut("prefix x1000", **{f: x * 1000})
            mut("prefix /1000", **{f: x / 1000})
            mut("decimal shift", **{f: x * 10})
    if len(nums) >= 2:
        a, b = nums[0], nums[-1]
        if row[a] != row[b]:
            mut("swapped columns", **{a: row[b], b: row[a]})
    for f in nums:
        if len(nums) > 1:
            mut("dropped bound", **{f: None})
        other = [g for g in FIELDS if g not in row]
        if other and labeled and not row.get("sym") and not row.get("tol_pct"):
            mut("moved column", **{f: None, rng.choice(other): row[f]})
    if neighbour:
        ch = {f: neighbour.get(f) for f in FIELDS}
        if any(ch[f] != row.get(f) for f in FIELDS) and all(v is None or isinstance(v, (int, float))
                                                            for v in ch.values()):
            mut("neighbour row", **ch)
    cond = row.get("conditions", "")
    m = list(re.finditer(r"\d+(?:\.\d+)?", cond))
    if m:
        k = rng.choice(m)
        bumped = f"{float(k[0]) * 2 + 1:g}"
        mut("condition number", conditions=cond[:k.start()] + bumped + cond[k.end():])
    if row.get("text") and not nums:
        tm = list(re.finditer(r"\d+(?:\.\d+)?", row["text"]))
        if tm:
            k = rng.choice(tm)
            mut("text number", text=row["text"][:k.start()] + f"{float(k[0]) * 10:g}" + row["text"][k.end():])
    return out


def cmd_plant(args):
    seed = int(option(args, "--seed") or 1)
    names = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--seed")]
    rng = random.Random(seed)
    caught, missed, examples = {}, {}, []
    for folder in folders_of(names):
        rows = stored_rows(folder)
        audit = load_audit(folder)
        good = [k for k, (v, _w) in verdicts(folder, rows, xcheck=False).items() if v == "CORROBORATED"]
        keys = list(rows)
        for key in good:
            i = keys.index(key)
            neighbour = rows[keys[i + 1]] if i + 1 < len(keys) else rows[keys[i - 1]] if i else None
            reads = [audit.get(ch, {}).get("reads", {}).get(key, {}) for ch in CHANNELS]
            labeled = all(set(c["cells"]) & set(FIELDS) for r in reads for c in r.get("candidates", []))
            for kind, changed in mutations(rows[key], neighbour, rng, labeled):
                v = verdicts(folder, {key: changed}, xcheck=False)[key][0]
                if v == "CORROBORATED":
                    missed[kind] = missed.get(kind, 0) + 1
                    examples.append(f"{folder.name}:{key} {kind}")
                else:
                    caught[kind] = caught.get(kind, 0) + 1
    kinds = sorted(set(caught) | set(missed))
    for k in kinds:
        n = caught.get(k, 0) + missed.get(k, 0)
        print(f"{k} | {n} planted | {caught.get(k, 0)} caught | {missed.get(k, 0)} missed | "
              f"{100 * caught.get(k, 0) / n:.1f} %")
    n = sum(caught.values()) + sum(missed.values())
    if n:
        print(f"total | {n} planted | {sum(caught.values())} caught | {sum(missed.values())} missed | "
              f"{100 * sum(caught.values()) / n:.1f} %")
    else:
        print("total | 0 planted (no corroborated rows)")
    for e in examples[:20]:
        print(f"  missed: {e}")
    return 0


# ---------------------------------------------------------------- sample

def option(args, flag):
    return args[args.index(flag) + 1] if flag in args and args.index(flag) + 1 < len(args) else None


def cmd_sample(args):
    from .review import used_scores
    n = int(option(args, "--n") or 60)
    seed = int(option(args, "--seed") or 1)
    skip = {option(args, "--n"), option(args, "--seed")}
    names = [a for a in args if not a.startswith("--") and a not in skip]
    used = set(used_scores())
    strata = {}
    for folder in folders_of(names):
        rows = stored_rows(folder)
        for key, (v, _w) in verdicts(folder, rows, xcheck=False).items():
            ref = f"{folder.name}:{key}"
            if v == "CORROBORATED" and ref not in used:
                strata.setdefault((folder.name, rows[key].get("kind", "")), []).append(ref)
    rng = random.Random(seed)
    pools = {k: rng.sample(v, len(v)) for k, v in sorted(strata.items())}
    picked = []
    while len(picked) < n and any(pools.values()):
        for k in list(pools):
            if pools[k] and len(picked) < n:
                picked.append(pools[k].pop())
    for ref in picked:
        print(ref)
    total = sum(len(v) for v in strata.values())
    print(f"{len(picked)} of {total} corroborated unused rows (seed {seed}); 0 errors in {len(picked)} would bound "
          f"the corroborated error rate below {300 / max(len(picked), 1):.1f} % at 95 % confidence")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    cmd, args = argv[0], argv[1:]
    if cmd == "tasks" and args:
        return cmd_tasks(args)
    if cmd == "record":
        return cmd_record(args)
    if cmd == "check":
        return cmd_check(args)
    if cmd == "pages":
        return cmd_pages(args)
    if cmd == "plant":
        return cmd_plant(args)
    if cmd == "sample":
        return cmd_sample(args)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
