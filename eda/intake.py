"""Fill a new part from its datasheet: scripts write what two readers agree on, the model answers a short list.

    python -m eda.intake fill <Value> [--dry-run]
        Reads the part's datasheet (its datasheet_file) and writes what is missing from component.toml: [param] rows
        (eda.extract.rows), pin functions and cites (eda.extract.pins), a [land] map (eda.extract.land) and the body and lead
        sizes (eda.extract.outline). A row, pin field or land map that is already there is never touched. With no maker's
        STEP file it draws the 3D model from those sizes as soon as they are all there; then eda.step checks it. Everything that needs
        judgement goes on the question list, out/intake/<Value>.json, printed grouped by reason.
    python -m eda.intake questions <Value> [--all]
        Prints the open questions again: one line per question, grouped; --all prints every row of a group.
    python -m eda.intake rule <Value> unit "<printed>" <unit>
    python -m eda.intake rule <Value> kind "<table title>" abs_max|rec_op|electrical|thermal|mechanical|skip
    python -m eda.intake rule <Value> scope "<table title>" 25C|full|partial|na
    python -m eda.intake rule <Value> scope "*" full --this-part
        --this-part: the answer holds for this part only (kept with its questions, not in rules/); "*" is every table
        that says nothing about temperature itself.
        Without it a rule answers a question for good: the answer is written to rules/<Manufacturer>.toml with where it was read, applied
        to this part at once (a fill), and used for every later part of that manufacturer. tests/test_intake.py checks
        every saved rule.
    python -m eda.intake drop <Value> <id> ... --why "<reason>"
        Takes questions off the list that need no row (a duplicate, a figure's text). A question a hand-written row
        answers goes away by itself at the next fill.

Rows written here carry origin = "script" (text layer and page image agree, see eda.extract.rows) and no review mark:
they are unreviewed like any new row. eda.extract.table_xcheck does not call them AGREE: it reads the same text layer.
"""

import argparse
import json
import re
import sys
import tomllib

from . import audit as A
from .extract import ds_index as D
from .extract import rows as R
from .part import ROOT, find, read_toml

ORIGIN = "script"
KINDS = [("abs_max", r"(?i)absolute max|maximum ratings?\b|\besd\b"),
         ("rec_op", r"(?i)recommended operating|^(?:table \d+\W+)?(?:general )?operating conditions"),
         ("thermal", r"(?i)thermal (?:info|char|data|resist)|package thermal"),
         ("mechanical", r"(?i)mechanical data|^(?:\d[\d.]*\s+)?package\b|package outline|dimensions"),
         ("electrical", r"(?i)character|switching|timing|gate charge|reverse diode|consumption|accuracy|specification|requirements")]
ASCII = [("\u00b0", "deg"), ("\u2103", "degC"), ("\u00b1", "+/-"), ("\u00b5", "u"), ("\u03bc", "u"), ("\u03a9", "ohm"),
         ("\u2264", "<="), ("\u2265", ">="), ("\u221a", "sqrt "), ("\u03b8", "theta"), ("\u0398", "Theta"),
         ("\u03a8", "Psi"), ("\u03c8", "Psi"), ("\u0394", "d"), ("\u2191", " rising"), ("\u2193", " falling"),
         ("\u2013", "-"), ("\u2212", "-"), ("\u2010", "-"), ("\u2011", "-"), ("\u2014", "-"), ("\u00d7", "x"), ("\u201c", "'"), ("\u201d", "'"), ("\u2019", "'"), ('"', "'"), ("\\", "/")]
TEMP = re.compile(r"T([AJC]|amb|case)?\s*=\s*([-+]?\d+)\s*(?:degC)?\s*(?:to|\.\.\.?)\s*([-+]?\d+)\s*degC", re.I)
TEMP2 = re.compile(r"([-+]?\d+)\s*(?:degC)?\s*<=?\s*T([AJC]|amb)?\s*<=?\s*([-+]?\d+)\s*degC", re.I)
TEMP3 = re.compile(r"temperature\s*(?:\(T([AJC])\)\s*)?range\s*(?:of|from|:)?\s*([-+]?\d+)\s*(?:degC)?\s*to\s*([-+]?\d+)\s*degC", re.I)
TEMP4 = re.compile(r"over the (?:full|entire)\s+([-+]?\d+)\s*(?:degC)?\s*to\s*([-+]?\d+)\s*degC\s+[a-z -]*temperature\s+range", re.I)
AT25 = re.compile(r"T(?:[AJC]|amb|case|pcb)?\s*=\s*\+?25\s*degC", re.I)
ALONE = re.compile(r"T([AJC]|amb|case)?\s*=\s*([-+]?\d+)\s*degC(?!\s*to)", re.I)


TEMPERATURE = "at what temperature do the limits of this table hold?"

ELSEWHERE = ". If this datasheet does not print it, `eda.pkgdoc find {}` gets the maker's own package document"


def plain(t):
    for a, b in ASCII:
        t = t.replace(a, b)
    return " ".join(t.encode("ascii", "ignore").decode().split())


def rules_file(maker, root=ROOT):
    return root / "rules" / (re.sub(r"[^A-Za-z0-9]+", "", maker) + ".toml")


def load_rules(maker, root=ROOT):
    """{"unit": {printed: unit}, "kind": {masked title: kind}, "scope": {masked title: scope}} of a manufacturer."""
    f = rules_file(maker, root)
    out = {"unit": {}, "kind": {}, "scope": {}}
    for r in (read_toml(f).get("rule") or []) if f.is_file() else []:
        out[r["about"]][r["printed"]] = r["answer"]
    return out


def mask(title):
    """A table title without its number, so a rule fits the maker's next datasheet: 'Table 4 Static characteristics'
    and '7.5 Electrical Characteristics' -> 'static characteristics', 'electrical characteristics'."""
    t = re.sub(r"^(?:Table\s+)?\d+(?:[.-]\d+)*\s*[.:]?\s*", "", plain(title), flags=re.I)
    return re.sub(r"\s*\(continued\)|\s*\(.*unless otherwise.*$", "", t, flags=re.I).strip(" .:").lower()


def kind_of(row, rules):
    t = mask(row["table"])
    if t in rules["kind"]:
        return rules["kind"][t]
    if A.norm_unit(row["unit"]) == "degC/W" and re.match(r"(?i)R|[\u03b8\u0398\u03a8\u03c8]|theta|psi|therm",
                                                        row["symbol"] or row["name"]):
        return "thermal"
    known = next((k for k, pat in KINDS if re.search(pat, row["table"])), None)
    if known is None and mask(row["table"]) and set(row["cells"]) <= {"min", "typ", "max"}:
        return "electrical"  # MIN / TYP / MAX columns under a title that names no other kind of table
    return known


def scope_of(row, kind, rules, span):
    """25C, full, partial or na, or None when the page does not say. span: (lowest, highest) operating temperature."""
    if kind != "electrical":
        return "na"
    own, table = plain(row["conditions"]), plain(row["table_conditions"])
    for text in (own, table):
        m, n, k = TEMP.search(text) or TEMP3.search(text), TEMP2.search(text), TEMP4.search(text)
        if m or n or k:
            lo, hi = (int(m[2]), int(m[3])) if m else (int(n[1]), int(n[3])) if n else (int(k[1]), int(k[2]))
            if text is table and AT25.search(text) and re.search(r"(?i)typical", text) and \
                    not {"min", "max"} & set(row["cells"]):
                return "25C"  # 'typical values at 25 degC' of a full-range table
            return "full" if span and lo <= span[0] and hi >= span[1] else "partial" if span else None
        if AT25.search(text):
            if re.search(r"(?i)typical", text) and {"min", "max"} & set(row["cells"]):
                break  # only the typical values are said to hold at 25 degC
            return "25C"
        if text is own and ALONE.search(text):
            return "partial"
    return rules["scope"].get(mask(row["table"])) or ("full" if row.get("tested_full") else rules["scope"].get("*"))


def setups(text):
    """{table number: (test setup, True when tested over the ambient range of the operating conditions)} from the paragraphs
    above tables: 'the parameters given in Table 76 and Table 78 .. are derived from tests performed under the ambient
    temperature .. summarized in Table 12: General operating conditions, with the following configuration:' and its list.
    text: the pages as pdftotext -layout prints them, a form feed after each page."""
    out = {}
    for page in text.split("\f"):
        lines = [ln.strip() for ln in page.splitlines()]
        for i, ln in enumerate(lines):
            if not ln or (i and lines[i - 1]):
                continue
            j = next((k for k in range(i, len(lines)) if not lines[k]), len(lines))
            block = lines[i:j]
            at = next((k for k, t in enumerate(block) if t.startswith("\u2022")), None)
            head = plain(" ".join(block[:at]))
            if not re.search(r"derived from tests|obtained with the following", head):
                continue
            named = re.sub(r"summarized in Table \d+", "", head)
            nums = {int(n) for n in re.findall(r"Table (\d+)", named)}
            for a, b in re.findall(r"Table (\d+) (?:to|through) Table (\d+)", named):
                nums |= set(range(int(a), int(b) + 1))
            items = []
            for t in block[at:] if at is not None else []:
                if t.startswith("\u2022"):
                    items.append(t[1:].strip().rstrip("."))
                else:
                    break  # the text after the list
            full = bool(re.search(r"ambient temperature.* summarized in Table \d+: General operating conditions", head))
            for n in nums:
                was = out.get(n, ("", False))
                out[n] = ("; ".join(dict.fromkeys(x for x in (*was[0].split("; "), *map(plain, items)) if x)), was[1] or full)
    return out


def footnotes(text):
    """{(PDF page, table number): {n: text}} of the numbered notes printed under a table ('6. Using PC2 .. adds 4 ns')."""
    out = {}
    for page, t in enumerate(text.split("\f"), 1):
        table, last = None, None
        for ln in t.splitlines():
            ln = ln.strip()
            if m := re.match(r"Table (\d+)[.:] ", ln):
                table, last = int(m[1]), None
            elif table and (m := re.match(r"(\d{1,2})\. +(\S.*)$", ln)):
                last = out.setdefault((page, table), {})
                last[int(m[1])] = m[2]
            elif last and ln and not re.match(r"Figure |DS\d|\d+/\d+", ln):
                last[max(last)] += " " + ln
            else:
                last = None
    return {k: {n: plain(x) for n, x in v.items()} for k, v in out.items()}


def with_notes(row, known):
    """The row with the text of the notes its own cells point to; a mark whose note is not on the page is named."""
    m = re.match(r"Table (\d+)", row["table"])
    if not m or not row.get("marks"):
        return row
    notes = {}  # a table that runs over several pages has its notes under its last part
    for page in range(row["page"] + 3, row["page"] - 1, -1):
        notes.update(known.get((page, int(m[1])), {}))
    return {**row, "notes": [f"({n}) {notes[n]}" if n in notes else f"({n}) printed on another page" for n in row["marks"]]}


def with_setup(row, known):
    """The row with its table's test setup: joined to its conditions, and 'tested over the full range' for scope_of."""
    m = re.match(r"Table (\d+)", row["table"])
    note, full = known.get(int(m[1]), ("", False)) if m else ("", False)
    return {**row, "setup": note, "tested_full": full} if note or full else row


def span_of(rows):
    """(lowest, highest) recommended ambient (else junction) temperature the datasheet prints, or None."""
    found, other = {}, {}
    for r in rows:
        named = re.search(r"(?i)operating", r["name"]) and re.search(r"(?i)temperature", r["name"]) and \
            not re.search(r"(?i)storage", r["name"])
        rec = re.search(KINDS[1][1], r["table"])
        if r["status"] == "READY" and A.norm_unit(r["unit"]) == "degC" and (named or rec):
            try:
                c = A.printed_canon(r)[0]
                (found if rec else other).setdefault((r["symbol"] or r["name"])[:2].upper(), (c["min"][0], c["max"][0]))
            except (ValueError, KeyError, TypeError):
                pass
    if not found:  # no row for it: the line above the operating conditions table ('over the ... temperature range of')
        for r in rows:
            m = TEMP3.search(plain(r["table_conditions"])) if re.search(KINDS[1][1], r["table"]) else None
            if m:
                return int(m[2]), int(m[3])
    found = found or other  # an absolute maximum range only where no operating conditions table prints one
    return found.get("TA") or found.get("TJ") or next(iter(found.values()), None)


def number(x):
    return int(x) if float(x).is_integer() and abs(x) < 1e15 else x


def limits(row, pins):
    """The min/typ/max fields of a printed row in its printed unit. ValueError when a cell needs judgement."""
    out, cells = {}, dict(row["cells"])
    if "value" in cells:
        item, _ = A.parse_cell(cells["value"])
        if item[0] == "num":
            f = {"abs_max": "max", "rec_op": None}.get(row["kind"], "typ")
            if f is None or (f == "max" and item[1] <= 0):
                raise ValueError("one value: is it a minimum, a typical or a maximum?")
            return {f: number(item[1])}
        cells = {"max": cells["value"]} if item[0] in ("pm", "range", "max", "rrange") else {}
        if not cells:
            raise ValueError(f"value cell {row['cells']['value']!r}")

    def ref(item, f):
        if item[0] == "num":
            return number(item[1])
        if item[0] != "ref":
            raise ValueError(f"cell {row['cells'].get(f, '')!r} needs judgement")
        pin = sorted({p for p in pins if A.ground(p) == A.ground(item[1])})
        if A.ground(item[1]) is None and not pin:
            return number(item[2])
        if len(pin) != 1:
            raise ValueError(f"limit against {item[1]}: which pin?")
        out[f + "_ref"] = pin[0]
        return number(item[2])

    if "typ" in cells and len(cells) > 1 and all("%" in t for f, t in cells.items() if f != "typ") and \
            "%" not in cells["typ"]:  # MIN -10 %, TYP 50 us, MAX +10 %
        ends = {f: A.parse_cell(t)[0] for f, t in cells.items()}
        if set(ends) != {"min", "typ", "max"} or any(e[0] != "num" for e in ends.values()):
            raise ValueError("a percent limit around a typical value, one side only")
        return {"typ": number(ends["typ"][1]), "tol_pct": [number(ends["min"][1]), number(ends["max"][1])]}
    for f, text in cells.items():
        item, _ = A.parse_cell(text)
        if item is None:
            continue
        if item[0] == "pm":
            if f == "max" and "min" not in cells:
                if "typ" in cells or row["kind"] == "electrical":
                    out.update(sym=True, max=number(item[1]))
                else:
                    out.update(min=number(-item[1]), max=number(item[1]))
            elif f == "typ":
                out["typ"] = number(item[1])
                if not cells.get("max", "").startswith("\u00b1"):
                    out["typ_pm"] = True
            else:
                raise ValueError(f"+/- in the {f} cell")
        elif item[0] in ("range", "rrange"):
            a, b = item[1:] if item[0] == "rrange" else (("num", item[1]), ("num", item[2]))
            out.update(min=ref(a, "min"), max=ref(b, "max"))
        elif item[0] == "max" and f in ("max", "typ"):
            out["max"] = number(item[1])
        else:
            out[f] = ref(item, f)
    if not {"min", "typ", "max"} & out.keys():
        raise ValueError("no limit")
    if all(isinstance(out.get(k, 0), (int, float)) and out.get(k, 0) <= 0 for k in ("min", "typ", "max")) and \
            "max" in out and "typ" in out and "min" not in out and out["max"] < out["typ"]:
        out["min"] = out.pop("max")  # a P-channel part prints limits by size: -1 typ, -2 max
    elif {"min", "max"} <= out.keys() and not {"min_ref", "max_ref"} & out.keys() and out["min"] > out["max"]:
        if out["min"] > 0:
            raise ValueError("min above max")
        out["min"], out["max"] = out["max"], out["min"]
    return out


def label(row):
    return ", ".join(plain(t) for t in (row["name"], row["symbol"], row["conditions"]) if t)


def to_param(r, pins, rules, span):
    """(param table, "") for a READY printed row, else (None, the question it raises)."""
    row = dict(r)
    printed = row["unit"]
    row["unit"] = rules["unit"].get(plain(printed), printed)
    fixable = [w for w in r["why"] if not (w.startswith("unknown unit") and plain(printed) in rules["unit"])]
    kind = kind_of(row, rules)
    if kind == "skip":
        return None, ""
    if fixable:
        return None, "; ".join(fixable)
    if kind is None:
        return None, "what kind of table is this?"
    own = plain(row["conditions"])
    if own.count("(") != own.count(")") or own.endswith(("=", "<", ">", "#")):
        return None, "the printed conditions look cut off"
    row["kind"] = kind
    try:
        vals = limits(row, pins)
        A.unit_scale(row["unit"])
    except ValueError as e:
        return None, str(e)
    scope = scope_of(row, kind, rules, span)
    if scope is None:
        return None, TEMPERATURE
    page = f"p.{row['printed']}" if row["printed"] else f"PDF p.{row['page']}"
    out = {"name": plain(row["name"] or row["symbol"])}
    if row["symbol"]:
        out["symbol"] = plain(row["symbol"])
    out.update(kind=kind, scope=scope, **vals, unit=A.norm_unit(row["unit"]))
    cond = [plain(row["conditions"])]
    if row["table_conditions"] and kind == "electrical":
        cond.append(plain(row["table_conditions"]) + " (table header)")
    if row.get("setup"):
        cond.append(f"test setup above the table: {row['setup']}")
    out["conditions"] = "; ".join(c for c in cond if c)
    out["cite"] = f"DS {page}, {plain(row['table'])}, {label(row)}"
    if row.get("notes"):
        out["note"] = "Datasheet notes: " + " ".join(row["notes"])
    out["origin"] = ORIGIN
    back = dict(row)
    if row["cells"].keys() >= {"max"} and "min" in out and "sym" not in out and \
            not any(k in out for k in ("min_ref", "max_ref")) and all(out.get(k, 0) <= 0 for k in ("min", "typ", "max")):
        c = row["cells"]  # printed by size, stored by value: compare with the ends exchanged
        if A.parse_cell(c["max"])[0] == ("num", float(out["min"])):
            back["cells"] = {**{k: v for k, v in c.items() if k == "typ"}, "min": c["max"], **({"max": c["min"]} if "min" in c else {})}
    if A.compare(out, back)[0] != "match":
        return None, "the row does not read back as printed"
    return out, ""


def slug(t):
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", plain(t).lower())).strip("_")[:40].strip("_")


def key_of(param, taken):
    """A new key: symbol (else name) and what the row is; a letter-and-count suffix on a repeat."""
    base = slug(param.get("symbol") or param["name"]) or "row"
    base = "p_" + base if base[0].isdigit() else base
    end = {"abs_max": "abs", "rec_op": "rec", "electrical": {"25C": "25c"}.get(param["scope"], param["scope"])}
    key = "_".join(x for x in (base, end.get(param["kind"], "")) if x)
    n, k = 2, key
    while k in taken:
        k, n = f"{key}_x{n}", n + 1
    return k


def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    return repr(v)


def toml_table(head, t):
    w = max(len(k) for k in t)
    return "\n".join([f"[{head}]"] + [f"{k:<{w}} = {toml_value(v)}" for k, v in t.items()]) + "\n"


def covered(row, params):
    """The key of a stored row that already holds this printed row (same page, same numbers), or None."""
    pages = {str(row["printed"]), str(row["page"])}
    for k, p in params.items():
        m = re.match(r"DS (?:PDF )?p\.(\d+)", p.get("cite", ""))
        if not m or m[1] not in pages or p.get("curve"):
            continue
        if row["symbol"] and p.get("symbol") and slug(row["symbol"]) != slug(p["symbol"]):
            continue
        try:
            if A.compare(p, row)[0] == "match":
                return k
        except (ValueError, KeyError, TypeError):
            continue
    return None


def _words(t):
    return set(re.findall(r"[a-z]{2,}|\d+", re.sub(r"\bv(?=v)", "", plain(t).lower()))) - {"to", "of", "and", "the", "at", "for", "degc", "table"}


def _sizes(unit, values):
    """The magnitudes of a row's numbers in base units, as a set: which column or sign they stand in does not matter."""
    k, base = A.unit_scale(unit)
    got = frozenset(float(f"{abs(float(v)) * k:.6g}") for v in values)
    return base, (got - {0.0}) or got  # a zero limit is often left out of a stored row


def held(row, params, rules):
    """The key of a stored row that holds this printed row in another form, or None: a person may have named it otherwise,
    stored a limit against a pin, or put a single number in another column. Same numbers, a neighbouring page, and at least
    half of the printed label's words in the stored row's name, symbol, conditions or cite."""
    printed = _words(" ".join((row["name"], row["symbol"], row["conditions"])))
    cells = [plain(c) for c in row["cells"].values()]
    share = "%" in "".join(cells) and "%" not in row["unit"]  # limits printed as -5% / 41.7 / 5%: stored worked out
    nums = [n for c in cells if not (share and "%" in c) for n in re.findall(r"\d+(?:\.\d+)?", c)]
    if not printed or not nums:
        return None
    try:
        mine = _sizes(rules["unit"].get(plain(row["unit"]), row["unit"]), nums)
    except (ValueError, KeyError):
        return None
    pages = {int(x) for x in (row["printed"], row["page"]) if str(x or "").isdigit()}
    best = (0.0, "")
    for k, p in params.items():
        m = re.match(r"DS (?:PDF )?p\.(\d+)(?:-(\d+))?", p.get("cite", ""))
        if not m or p.get("curve") or not any(int(m[1]) - 1 <= n <= int(m[2] or m[1]) + 1 for n in pages):
            continue
        try:
            if _sizes(p["unit"], [p[c] for c in (("typ",) if share else ("min", "typ", "max")) if c in p]) != mine:
                continue
        except (ValueError, KeyError, TypeError):
            continue
        theirs = _words(" ".join(str(p.get(c, "")) for c in ("name", "symbol", "conditions", "cite")))
        best = max(best, (len(printed & theirs) / len(printed), k))
    return best[1] if best[0] >= 0.5 else None


def prose(row):
    """True for running text or a contents line that stood where a table's columns were: a value cell of whole words."""
    return any("...." in c or len(re.findall(r"\b[a-z]{3,}\b", c)) >= 3 for c in (*row["cells"].values(), row["unit"]))


PACKAGE = re.compile(r"\b[A-Z]*(?:QFP|BGA|QFN|SOP|SOIC|CSP|LGA)-?\d+\b")


def other_package(row, package):
    """True when the row or its table names packages by lead count, LQFP100, and this part's is not one of them."""
    mine = set(PACKAGE.findall(package))
    for t in (row["name"] + " " + row["conditions"], row["table"]):
        named = set(PACKAGE.findall(t))
        if named:
            return bool(mine) and not named & mine
    return False


def propose(data, printed_rows, rules):
    """({new key: param}, [question]) for the printed rows a part does not hold yet."""
    params, pins = dict(data.get("param") or {}), [p["name"] for p in data.get("pin", [])]
    span, new, ask = span_of(printed_rows), {}, []
    for r in printed_rows:
        if prose(r) or other_package(r, data["part"].get("package", "")) or covered(r, params) or held(r, params, rules):
            continue
        p, why = to_param(r, pins, rules, span)
        if p:
            if any(all(p.get(c) == q.get(c) for c in ("cite", "min", "typ", "max", "unit"))
                   for q in new.values()):
                continue  # the same line printed twice
            new[key_of(p, {**params, **new})] = p
        elif why:
            ask.append({"about": "row", "page": r["printed"] or f"PDF {r['page']}", "table": r["table"],
                        "label": label(r), "printed": R.shown(r), "why": why})
    return new, ask


def queue_file(value, root=ROOT):
    return root / "out" / "intake" / f"{value}.json"


def ident(q):
    import hashlib
    return hashlib.sha256("|".join(str(q[k]) for k in ("about", "page", "table", "label", "printed")).encode()).hexdigest()[:6]


def load_queue(value, root=ROOT):
    f = queue_file(value, root)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {"open": [], "dropped": {}}


def save_queue(value, queue, root=ROOT):
    f = queue_file(value, root)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(queue, indent=1), encoding="utf-8")


def fill(value, dry=False, root=ROOT):
    """(lines, questions) after writing what the scripts can settle."""
    from . import step
    from .extract import land, landfinish, pins, sibling
    folder = find(value)[0]
    toml = folder / "component.toml"
    data = read_toml(toml)
    part = data["part"]
    pdf = root / part.get("datasheet_file", "-")
    if not pdf.is_file():
        return [f"datasheet | FAIL | {part.get('datasheet_file') or 'no datasheet_file'} is not here (eda.fetch)"], None
    rules = load_rules(part.get("manufacturer") or folder.parent.name, root)
    old = load_queue(value, root)
    for about, shown, answer in old.get("answers", []):
        rules[about][shown] = answer
    sheets = {"": pdf, **{n: root / "docs/datasheets" / n for n in data.get("sources", {})}}
    sisters = sibling.sources(folder.parent.name, value, part.get("category"), root) if part.get("category") else []
    printed = [] if sisters else R.read_pdf(str(pdf), None, f"{part.get('package', '')} {value}")
    if printed:
        text = D.run(["pdftotext", "-layout", str(pdf), "-"])[1]
        above, below = setups(text), footnotes(text)
        printed = [with_notes(with_setup(r, above), below) for r in printed]
    if sisters:
        new, ask = sibling.propose(value, data, {n: str(p) for n, p in sheets.items() if p.is_file()}, folder.parent.name, root)
    else:
        stored = dict(data.get("param") or {})
        if (folder / "variants.toml").is_file():  # a family keeps some rows with the orderable they belong to
            for name, v in (read_toml(folder / "variants.toml").get("variant") or {}).items():
                stored.update({f"{name}:{k}": r for k, r in (v.get("param") or {}).items()})
        new, ask = propose({**data, "param": stored}, printed, rules)
    text, lines = toml.read_text(encoding="utf-8"), []
    how = f"{len(sisters)} sister parts ({', '.join(x[0] for x in sisters[:3])}{', ...' if len(sisters) > 3 else ''})" if sisters else \
        f"{len(printed)} printed rows read"
    lines.append(f"rows | {len(new)} new | {how}, {len(ask)} need judgement")
    added = []
    if not data.get("pin"):
        if not part.get("category") or not part.get("package"):
            ask.append({"about": "pin", "page": "-", "table": "pins", "label": "[[pin]]", "printed": "-",
                        "why": "set category and package first, then run fill again: the package picks the pin table and the drawings"})
        else:
            added, more = pins.propose(data, str(pdf))
            ask += more
            text = text.rstrip("\n") + "\n" + "".join("\n" + toml_table("[pin]", p) for p in added)
            data = {**data, "pin": added} if added else data
            lines.append(f"pins | {len(added)} read | " + ("from the datasheet's pin table" if added else more[0]["why"]))
    text, done, more = pins.fill(text, data, str(pdf))
    if more and sisters:
        text, again, more = pins.fill(text, tomllib.loads(text), str(pdf), sibling.pins(sisters, str(pdf)))
        done += again
    lines.append(f"pins | {done} filled | {len(more)} need judgement")
    ask += more
    others = [str(p) for n, p in sheets.items() if n and p.is_file()]
    block, keys, more = land.propose(data, str(pdf), others)
    for q in more:
        if "PDF p." not in q["why"]:                       # nothing to read here: the maker has a document of the package
            q["why"] += ELSEWHERE.format(value)
    lines.append(f"land | {len(keys)} rows | {'; '.join(q['why'] for q in more) or 'map written' if keys or more else 'map already there'}")
    ask += more
    fin, fkeys, more = landfinish.propose(data, str(pdf), others)
    block += fin
    lines.append(f"land finish | {len(fkeys)} rows | " + (", ".join(fkeys) or "nothing new") + (f"; {len(more)} need judgement" if more else ""))
    ask += more
    if new or block:
        if not text.endswith("\n"):
            text += "\n"
        if new:
            text += "\n# ---- rows written by eda.intake (origin = script): unreviewed\n"
            text += "".join("\n" + toml_table(f"param.{k}", p) for k, p in new.items())
        text += block
    held_now = tomllib.loads(text)
    for kind in ("symbol", "footprint"):
        state, why, more = drawing(kind, folder, held_now, dry)
        lines.append(f"{kind} | {state} | {why}")
        ask += [] if kind == "footprint" and any(q["about"] in ("land", "pin") for q in ask) else more  # that question comes first
    extra, table, file, more = model3d(folder, held_now, str(pdf), others)
    if extra:
        text = text.rstrip("\n") + "\n" + "".join("\n" + toml_table(f"param.{k}", p) for k, p in extra.items())
        new = {**new, **extra}
    text = with_model(text, table, file)
    ask += more
    data_now = tomllib.loads(text)
    drew = ""
    if file:
        try:
            made = step.draw_text(folder, data_now)
            drew = f"{'would draw' if dry else 'drew'} {file} ({data_now['model']['draw']})"
            if not dry:
                (folder / file).write_text(made, encoding="utf-8", newline="\n")
        except (ValueError, KeyError) as e:
            ask.append({"about": "step", "page": "-", "table": "3D model", "label": table["draw"], "printed": "-", "why": f"cannot be drawn: {e}"})
            text = with_model(text, {}, "none")
            data_now = tomllib.loads(text)
    if not dry and libdraw_again(folder, held_now, data_now):
        lines.append("footprint | OK | drew it again with the body and its courtyard")
    lines.append(f"size | {len(extra)} rows | " + (", ".join(extra) or "nothing new from the package outline"))
    state, size, why = ("UNCHECKED", None, []) if drew and dry else step.check(folder, data_now)
    lines.append(f"step | {state} | {'; '.join([drew] * bool(drew) + why) or 'ok'}")
    if state == "DIFF":
        ask.append({"about": "step", "page": "-", "table": "3D model", "label": part["step"], "printed": str(size),
                    "why": "; ".join(why)})
    if not dry:
        ask += gaps({**data, "param": {**(data.get("param") or {}), **new}})
    for q in ask:
        q["id"] = ident(q)
    ask = [q for q in ask if q["id"] not in old["dropped"]]
    if not dry:
        tomllib.loads(text)  # never write a file that does not parse
        if text != toml.read_text(encoding="utf-8"):
            toml.write_text(text, encoding="utf-8")
        save_queue(value, {**old, "open": ask}, root)
    return lines, ask


def drawing(kind, folder, data, dry=False):
    """(state, what was done, [question]): draw a symbol or footprint that is not there, or one eda.libdraw drew from rows that have
    changed since. A file with another origin is only compared."""
    from . import libdraw
    file = folder / data["part"].get(f"kicad_{kind}", "-")
    question = lambda why: [{"about": kind, "page": "-", "table": kind, "label": file.name, "printed": "-", "why": why}]  # noqa: E731
    if not data.get("pin"):
        return "UNCHECKED", "needs the [[pin]] rows", []
    ours = file.is_file() and libdraw.drew(file)
    try:
        diff = libdraw.draw(kind, folder.name, dry or file.is_file() and not ours, folder=folder, data=data, keep=True)
    except (ValueError, KeyError) as e:
        if file.is_file():
            return "OK", f"kept; the rows do not give a drawing to compare it with ({e})", []
        return "UNCHECKED", f"not drawn: {e}", question(f"cannot be drawn yet: {e}")
    if not file.is_file() or diff == [libdraw.NEW]:
        return "OK", "would draw it" if dry else "drew it", []
    if not diff:
        return "OK", "same as the rows give", []
    if ours:
        return "OK", f"{'would redraw' if dry else 'redrew'} it: {'; '.join(diff)[:300]}", []
    return "DIFF", "; ".join(diff)[:300], question("differs from the drawing its rows give: " + "; ".join(diff)[:300] + ". Which is right on the page?")


def libdraw_again(folder, before, now):
    """True after drawing a footprint of ours again because this run read the body it is drawn around; one the engineer reviewed stays."""
    from . import libdraw
    file = folder / now["part"].get("kicad_footprint", "-")
    if not now.get("pin") or libdraw.body_size(before) or not libdraw.body_size(now) or not file.is_file() or not libdraw.drew(file) or (now.get("footprint") or {}).get("reviewed"):
        return False
    try:
        libdraw.draw("footprint", folder.name, folder=folder, data=now)
    except ValueError:                                     # its rows are not all there: drawing() has asked for them
        return False
    return True


def model3d(folder, data, pdf, others=()):
    """({new key: row}, {[model] key: value}, file to draw or None, [question]): what the part's 3D model still lacks.

    A maker's model stays; the outline's rows are read so that eda.step can check its size. With no model the shape comes from a sister part of
    the same maker and package, else from the category and package (eda.step_shapes.KINDS), and is drawn as soon as its rows are there."""
    from . import step_shapes as S
    from .extract import outline
    part, given = data["part"], data.get("model") or {}
    if not part.get("category") or not (folder / part.get("kicad_footprint", "-")).is_file():
        return {}, {}, None, []
    params, pads = dict(data.get("param") or {}), outline.pads_of(folder, data)
    wanted = part.get("step", "none") == "none"
    table = {} if given else {k: v for k, v in (sister_model(folder, part) or {}).items() if k == "draw" or v in params or v == k}
    shape = given.get("draw") or table.get("draw") or S.pick(part["category"], part.get("package"))
    if not shape:
        return {}, {}, None, [] if not wanted else [model_question(part, "-", "no shape in eda/step_shapes.py fits this category and package: add "
                                                                   "one there, drawn from size rows")]
    names = {**table, **given}
    lacks = lambda: [k for k in S.needs(shape, pads) if names.get(k, k) not in params]  # noqa: E731
    rows, found, why = {}, None, []
    if lacks():
        for k in lacks():                                  # one row per dielectric, all the same size: any of them will do
            same = [n for n, p in params.items() if n.startswith(k + "_") and p.get("kind") == "mechanical" and p.get("unit") == "mm"]
            if same and len({tuple(params[n].get(c) for c in ("min", "typ", "max")) for n in same}) == 1:
                table[k] = names[k] = same[0]
    if lacks():
        read, found, why = outline.read(data, pdf, shape, pads, others)
        rows = {k: r for k, r in read.items() if names.get(k, k) == k and k not in params}
        params.update(rows)
    if shape == "gullwing" and "length" not in names and {"lead_span", "body_l"} <= params.keys():
        ends = [(outline.mean({"lo": p.get("min"), "typ": p.get("typ"), "hi": p.get("max")}), k) for k, p in params.items()
                if k in ("lead_span", "span_l", "body_l")]
        if "span_l" in params:                             # leads on four sides: the body is inside both spans
            ends = [e for e in ends if e[1] != "body_l"]
        table["length"], table["width"] = max(ends)[1], min(ends)[1]
    for what, key in S.SIZES.get(shape, {}).items():
        if what not in names and key in params:
            table[what] = key
    if not wanted:
        table.pop("draw", None)
        return rows, table, None, []
    left = lacks()
    if left:
        page = found["printed"] or f"PDF {found['page']}" if found else "-"
        return rows, table, None, [model_question(part, page, f"drawing it as {shape} (eda/step_shapes.py) still needs the rows {', '.join(left)}"
                                                  + "".join(f"; {w}" for w in why)
                                                  + ("" if found else ELSEWHERE.format(folder.name)))]
    table["draw"] = shape
    return rows, table, f"{folder.name}.step", []


def model_question(part, page, why):
    return {"about": "step", "page": page, "table": "3D model", "label": part.get("package", ""), "printed": "-", "why": why}


def sister_model(folder, part):
    """The [model] table of a part of the same maker in the same package whose model was drawn."""
    mine = (part.get("package") or "").split(",")[0].strip()
    for f in sorted(folder.parent.glob("*/component.toml")):
        other = read_toml(f)
        if mine and f.parent != folder and (other["part"].get("package") or "").split(",")[0].strip() == mine and (other.get("model") or {}).get("draw"):
            return other["model"]
    return None


def with_model(text, table, file):
    """component.toml text with the [model] keys added (never changed) and step = file."""
    held = tomllib.loads(text).get("model") or {}
    more = {k: v for k, v in table.items() if k not in held}
    if more and held:
        text = re.sub(r"(?m)^\[model\][^\n]*\n", lambda m: m[0] + "".join(f"{k} = {toml_value(v)}\n" for k, v in more.items()), text, count=1)
    elif more:
        text = text.rstrip("\n") + "\n\n" + toml_table("model", more)
    if file:
        text, n = re.subn(r'(?m)^(step\s*=\s*)"[^"]*"', lambda m: f'{m[1]}"{file}"', text, count=1)
        if not n:
            text = re.sub(r"(?m)^\[part\][^\n]*\n", lambda m: f'{m[0]}step = "{file}"\n', text, count=1)
    return text


def gaps(data):
    """Questions about what no table prints: the part's own fields and the marks eda.stress and the symbol need."""
    out = []

    def add(label, printed, why):
        out.append({"about": "part", "page": "-", "table": "component.toml", "label": label, "printed": printed, "why": why})

    part, params = data["part"], data.get("param") or {}
    empty = [k for k in ("description", "category", "package") if not part.get(k)]
    if empty:
        add("[part] " + ", ".join(empty), "-", "fill these fields")
    if not data.get("ratings"):
        add("[ratings]", "-", "which rows does the symbol show?")
    limits_v = [k for k, p in params.items() if p.get("kind") in ("abs_max", "rec_op") and p.get("unit") == "V"]
    if limits_v and not any("check_pins" in p for p in params.values()):
        add("check_pins", ", ".join(limits_v), "which pins does each of these rows limit?")
    temps = [k for k, p in params.items() if p.get("kind") == "rec_op" and p.get("unit") == "degC"]
    if temps and not any(p.get("check_ambient") for p in params.values()):
        add("check_ambient", ", ".join(temps), "which row is the operating ambient?")
    return out


def show(ask, every=False):
    """The questions, grouped by reason and table so one rule can answer many; the last line counts them."""
    groups = {}
    for q in ask:
        why = re.sub(r"'[^']*'", "..", q["why"]) if not q["why"].startswith("unknown unit") else q["why"].split(";")[0]
        groups.setdefault((why, "every such table" if why == TEMPERATURE else q["table"]), []).append(q)
    out = []
    for (why, table), qs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        out.append(f"{len(qs)} x {table} | {why}")
        if len({q["table"] for q in qs}) > 1:
            out.append("    tables: " + "; ".join(dict.fromkeys(q["table"][:60] for q in qs)))
        for q in qs if every else qs[:3]:
            out.append(f"    {q['id']} p.{q['page']} | {q['label'][:90]} | {q['printed']}")
        if len(qs) > 3 and not every:
            out.append(f"    ... {len(qs) - 3} more (--all)")
    return out + [f"{len(ask)} open questions, {len(groups)} different"]


ANSWERS = {"kind": {"abs_max", "rec_op", "electrical", "thermal", "mechanical", "skip"},
           "scope": {"25C", "full", "partial", "na"}}


def add_rule(value, about, printed, answer, root=ROOT, here=False):
    """Append one rule to the maker's file; returns the message, raises ValueError for one that is not valid."""
    data = read_toml(find(value)[0] / "component.toml")
    maker = data["part"].get("manufacturer") or find(value)[0].parent.name
    printed = plain(printed) if about == "unit" or printed == "*" else mask(printed)
    if printed == "*" and not (here and about == "scope"):
        raise ValueError('"*" is for scope with --this-part')
    if about == "unit":
        A.unit_scale(answer)
    elif answer not in ANSWERS[about]:
        raise ValueError(f"{answer!r} is not one of {', '.join(sorted(ANSWERS[about]))}")
    if here:
        q = load_queue(value, root)
        q.setdefault("answers", []).append([about, printed, answer])
        save_queue(value, q, root)
        return f"{value} only: {about} {printed!r} -> {answer}"
    if printed in load_rules(maker, root)[about]:
        raise ValueError(f"{rules_file(maker, root).name} already answers {about} {printed!r}")
    f = rules_file(maker, root)
    f.parent.mkdir(exist_ok=True)
    head = "" if f.is_file() else f"# What {maker} datasheets print that a script cannot know. Written by eda.intake rule.\n"
    with f.open("a", encoding="utf-8") as fh:
        fh.write(head + "\n" + toml_table("rule", {"about": about, "printed": printed, "answer": answer, "seen": value})
                 .replace("[rule]", "[[rule]]"))
    return f"{f.relative_to(root)}: {about} {printed!r} -> {answer}"


def main(argv=None, root=ROOT):
    args = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser(prog="python -m eda.intake", description="Fill a new part from its datasheet.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("fill")
    p.add_argument("value")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("questions")
    p.add_argument("value")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("rule")
    p.add_argument("value")
    p.add_argument("about", choices=("unit", "kind", "scope"))
    p.add_argument("printed")
    p.add_argument("answer")
    p.add_argument("--this-part", action="store_true")
    p = sub.add_parser("drop")
    p.add_argument("value")
    p.add_argument("ids", nargs="+")
    p.add_argument("--why", required=True)
    a = ap.parse_args(args)
    try:
        if a.cmd == "questions":
            ask = load_queue(a.value, root)["open"]
            print("\n".join(show(ask, a.all)))
            return 0
        if a.cmd == "drop":
            q = load_queue(a.value, root)
            known = {x["id"] for x in q["open"]}
            missing = [i for i in a.ids if i not in known]
            if missing:
                print(f"FAIL: no open question {', '.join(missing)}")
                return 1
            q["dropped"].update({i: a.why for i in a.ids})
            q["open"] = [x for x in q["open"] if x["id"] not in a.ids]
            save_queue(a.value, q, root)
            print(f"{len(a.ids)} dropped, {len(q['open'])} open")
            return 0
        if a.cmd == "rule":
            print(add_rule(a.value, a.about, a.printed, a.answer, root, a.this_part))
        lines, ask = fill(a.value, getattr(a, "dry_run", False), root)
    except (ValueError, KeyError, LookupError, OSError) as e:
        print(f"FAIL: {e}")
        return 1
    print("\n".join(lines))
    if ask is None:
        return 1
    print("\n".join(show(ask)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
