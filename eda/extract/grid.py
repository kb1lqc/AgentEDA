"""Read a ruled datasheet table as a grid of cells, and find the one cell a [param] row cites. A CHECK, never a source.

Used by eda.extract.table_xcheck when its line reader is UNSURE (grid tables: values at a row label x column label,
merged label cells spanning several rows, no MIN/TYP/MAX header line). Standard library plus pdftoppm.

1. Rules: the page is rendered to a grayscale bitmap (pdftoppm -gray); long dark horizontal and vertical runs are the
   table rules. Rules that touch form one table; the cited table is the one under its "Table <n>" caption (or the only
   table on the page).
2. Cells: each word belongs to the cell bounded by the nearest rules around it, so a merged cell (a "VOS0" label over
   four rows) covers exactly the rows its rules enclose. ST's newer template draws no header rules: each header cell
   is filled dark with white text, and the filled block's edges are its rules. A page whose first table has no
   caption above it continues the table the previous page's caption names.
3. Columns: a cell is a value cell of kind min, typ or max when the header cells above it name exactly one of
   Min/Minimum, Typ/Typical, Max/Maximum ("IDD(Typ)", "Max(2) / TJ = 25 degC", "Minimum sampling time (s)"), or of
   kind value under a bare "Value" header (absolute maximum ratings: "-0.3 to 70" is a min and a max, "200" the row's
   one number). Other cells are labels. Header cells sit above the first numeric, dash or Value cell.
4. Context of a value cell: its own headers, and every label cell its row band crosses with that label's headers.
5. The row: words of the cite after the table title (the cite's words the page caption prints; parenthesised notes
   and the words row/column dropped). A word the table never prints is not used. A number must be a whole number in
   the context; other words a substring of it. And the reverse: every number in the context (a condition such as
   "2.3 V", a frequency row "550") must appear in the row's cite, conditions, name or symbol, so a cell whose labels
   carry a number the row never mentions is another row.
6. For each of min/typ/max the row stores: exactly one value cell of that kind whose context holds every cite word.
   Several -> UNSURE. Its printed number (footnote markers removed) must equal the stored one, and its unit (the band's
   Unit cell, or "(unit)" in its own header) the stored unit, for AGREE. A different number -> DISAGREE. A kind the
   row does not store but exactly one cell of that kind prints a number for -> UNSURE (grid tables often store the
   Max columns as rows of their own, so a missing number is not a finding here).
"""

import functools
import os
import re
import tempfile

from . import ds_index as D

DPI = 144
DARK = 200  # gray level below which a pixel is ink (table rules may be gray)
MIN_H = 15.0  # pt: shortest horizontal rule
MIN_V = 8.0  # pt: shortest vertical rule
KINDS = {"min": "min", "minimum": "min", "typ": "typ", "typical": "typ", "max": "max", "maximum": "max"}
SKIP_WORDS = {"row", "rows", "column", "columns", "col", "and", "the", "of", "at", "in", "with", "note", "notes",
              "footnote", "ds", "p", "table"}
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?")
FOOT = re.compile(r"\(\d{1,2}\)")


# ---------------------------------------------------------------- normalising text

@functools.lru_cache(maxsize=None)
def norm(t):
    t = t.lower()
    for a, b in (("°c", "degc"), ("°", "deg"), ("µ", "u"), ("μ", "u"), ("ω", "ohm"), ("Ω", "ohm"), ("≤", "<="),
                 ("≥", ">="), ("–", "-"), ("—", "-"), ("−", "-"), ("\u2009", " "), ("\xa0", " ")):
        t = t.replace(a, b)
    return t


@functools.lru_cache(maxsize=None)
def squash(t):
    return re.sub(r"\s+", "", FOOT.sub("", norm(t)))


@functools.lru_cache(maxsize=None)
def numbers_in(t):
    """Whole numbers in a text: '2.7 v<=vdd<=3.6' -> {2.7, 3.6}; the digits of identifiers ('vos0', 'ahb3',
    'vntc_thr_10', 'cr#3', '0x1') are not numbers."""
    t = FOOT.sub(" ", norm(t))
    return frozenset(float(m.group()) for m in
                     re.finditer(r"(?<![a-z0-9._#])[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?(?![0-9.a-z_])", t))


def holds(text_sq, word):
    """A squashed text holds a cite word: the word occurs and is not followed by a digit or '_' (so 'vntc_thr_1' is
    not in 'vntc_thr_10', 'mdma' not in 'mdma2'); a following letter is allowed ('dir' in 'direct')."""
    w = squash(word)
    i = text_sq.find(w)
    while i >= 0:
        nxt = text_sq[i + len(w):i + len(w) + 1]
        if not (nxt.isdigit() or nxt == "_"):
            return True
        i = text_sq.find(w, i + 1)
    return False


@functools.lru_cache(maxsize=None)
def as_number(t):
    """The cell's number, or None: one number with an optional footnote marker; '-' variants are not numbers."""
    s = squash(t)
    return float(s) if NUMBER.fullmatch(s) else None


@functools.lru_cache(maxsize=None)
def is_dash(t):
    return squash(t) in ("-", "--")


def value_of(t):
    """A Value cell: '-0.3 to 70' -> {'min': -0.3, 'max': 70.0}; '200' -> {'one': 200.0}; anything else (a formula,
    'Internally limited') -> None."""
    s = squash(t)
    m = re.fullmatch(r"(%s)to(%s)" % (NUMBER.pattern, NUMBER.pattern), s)
    if m:
        return {"min": float(m[1]), "max": float(m[2])}
    return {"one": float(s)} if NUMBER.fullmatch(s) else None


def _words(text):
    nums, words = set(), []
    text = re.sub(r"\((?:\d{1,2}|(?:foot)?notes?\b[^()]*|ds\b[^()]*|see\b[^()]*)\)", " ", text, flags=re.I)
    text = re.sub(r"\b(?:rows?|columns?|cols?)\s+\d+\b", " ", text, flags=re.I)  # 'row 1' is an ordinal, not a value
    for w in re.split(r"[\s,;()]+", norm(text)):
        w = w.strip(".:;'\"")
        if not re.search(r"[a-z0-9]", w) or w in SKIP_WORDS:
            continue
        if NUMBER.fullmatch(w):
            nums.add(float(w))
        else:
            words.append(w)
    return nums, words


def cite_words(cite, caption=""):
    """(numbers, words) a cite names after its table title. With 'Table <n>' in the cite, the title is the cite's words
    after it that the page's caption prints, wherever the title sits: 'DS p.129, 6.3.16 I/O port characteristics,
    Table 52. Output voltage ... PC15, VOL, IIO = 20 mA' -> ({20}, ['vol', 'iio', 'ma']). Without one, the title is
    the second comma field."""
    m = re.search(r"\bTable\s+\d+\.?", cite)
    if not m:
        return _words(cite.split(",", 2)[2] if cite.count(",") >= 2 else "")
    capw = {w for w in re.split(r"[\s,;]+", FOOT.sub(" ", norm(caption))) if w}
    parts = re.split(r"(\s+|,)", cite[m.end():])
    i = 0
    while i < len(parts):
        w = norm(parts[i]).strip(".:;'\"")
        if w.strip() and w != "," and w not in capw:
            break
        i += 1
    return _words("".join(parts[i:]))


# ---------------------------------------------------------------- rules

def _runs(line, n):
    return [(m.start(), m.end()) for m in re.finditer(rb"\x01{%d,}" % n, line)]


def page_rules(pdf, pn, tmp=None):
    """(horizontal [(y, x0, x1)], vertical [(x, y0, y1)]) table rules of PDF page pn, in points, or None when the page
    does not render."""
    with tempfile.TemporaryDirectory(dir=tmp) as d:
        root = os.path.join(d, "p")
        rc, _, _ = D.run(["pdftoppm", "-r", str(DPI), "-gray", "-f", str(pn), "-l", str(pn), "-singlefile", pdf, root])
        if rc != 0 or not os.path.isfile(root + ".pgm"):
            return None
        with open(root + ".pgm", "rb") as f:
            raw = f.read()
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+(\d+)\s", raw)
    if not m:
        return None
    w, h = int(m[1]), int(m[2])
    data = raw[m.end():m.end() + w * h].translate(bytes(1 if i < DARK else 0 for i in range(256)))
    s = 72.0 / DPI
    hrun = [(y, a, b) for y in range(h) for a, b in _runs(data[y * w:(y + 1) * w], int(MIN_H / s))]
    vrun = [(x, a, b) for x in range(w) for a, b in _runs(data[x::w], int(MIN_V / s))]
    hr, hb = _merge(hrun)
    vr, _ = _merge(vrun)
    # ST's newer template fills each header cell dark, cells apart by white gaps, with white text: the band above and
    # below the text are blocks of the cell's width. Joined, a block is the cell; its edges are its rules, and the
    # slivers of ink between its letters are not rules.
    blocks = _join(hb, gap=int(10 / s))
    blocks = [b for b in blocks if not any(o != b and o[0] - 2 <= b[0] and b[1] <= o[1] + 2 and o[2] - 2 <= b[2]
                                           and b[3] <= o[3] + 2 for o in blocks)]  # pieces beside the letters
    hr = [(y, a, b) for y, a, b in hr
          if not any(y0 - 2 <= y <= y1 + 2 and a >= x0 - 2 and b <= x1 + 2 for y0, y1, x0, x1 in blocks)]
    vr = [(x, a, b) for x, a, b in vr
          if not any(x0 - 2 <= x <= x1 + 2 and a >= y0 - 2 and b <= y1 + 2 for y0, y1, x0, x1 in blocks)]
    for y0, y1, x0, x1 in blocks:
        hr += [(y0, x0, x1), (y1, x0, x1)]
        vr += [(x0, y0, y1), (x1, y0, y1)]
    return [(y * s, a * s, b * s) for y, a, b in hr], [(x * s, a * s, b * s) for x, a, b in vr]


def _join(blocks, gap):
    """Blocks of the same width (+-3 px) one above the other, at most `gap` pixels apart, are one block."""
    out = []
    for y0, y1, x0, x1 in sorted(blocks):
        hit = next((o for o in out if abs(o[2] - x0) <= 3 and abs(o[3] - x1) <= 3 and 0 <= y0 - o[1] <= gap), None)
        if hit:
            hit[1], hit[2], hit[3] = max(hit[1], y1), min(hit[2], x0), max(hit[3], x1)
        else:
            out.append([y0, y1, x0, x1])
    return [tuple(o) for o in out]


def _merge(runs, thick=4):
    """(rules, blocks): runs on neighbouring pixel lines with the same extent (+-2 px) are one object. Up to `thick`
    pixels thick it is a rule (position = its middle line); thicker it is a filled block (a header band, a logo):
    [(p0, p1, a, b)]."""
    done, active = [], []
    for p, a, b in sorted(runs):
        still = []
        for o in active:
            (still if p - o[1] <= 1 else done).append(o)
        active = still
        hit = next((o for o in active if o[1] < p and abs(a - o[2]) <= 2 and abs(b - o[3]) <= 2), None)
        if hit:
            hit[1], hit[2], hit[3] = p, min(hit[2], a), max(hit[3], b)
        else:
            active.append([p, p, a, b])
    objs = done + active
    return ([((f + last) / 2, a, b) for f, last, a, b in objs if last - f < thick],
            [(f, last, a, b) for f, last, a, b in objs if last - f >= thick])


# ---------------------------------------------------------------- tables and cells

def tables(words, hs, vs, tol=2.0):
    """[{"bbox", "h", "v"}] of rule groups that touch, with at least 2 horizontal and 2 vertical rules."""
    segs = [("h", r) for r in hs] + [("v", r) for r in vs]
    parent = list(range(len(segs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (ki, ri) in enumerate(segs):
        for j in range(i + 1, len(segs)):
            kj, rj = segs[j]
            if ki == kj:
                continue
            (y, x0, x1), (x, y0, y1) = (ri, rj) if ki == "h" else (rj, ri)
            if x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol:
                parent[find(i)] = find(j)
    groups = {}
    for i, s in enumerate(segs):
        groups.setdefault(find(i), []).append(s)
    out = []
    for g in groups.values():
        h = [r for k, r in g if k == "h"]
        v = [r for k, r in g if k == "v"]
        box = (min(r[1] for r in h), min(r[0] for r in h), max(r[2] for r in h), max(r[0] for r in h)) if h else None
        if len(h) >= 2 and len(v) >= 2 and box[3] - box[1] >= 12 and box[2] - box[0] >= 40:  # not a logo or a rule
            out.append({"bbox": box, "h": h, "v": v})
    return sorted(out, key=lambda t: t["bbox"][1])


def cells(table, words, tol=1.0):
    """[{"box": (l, t, r, b), "text"}] of the table's cells that hold words."""
    by = {}
    for w in words:
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        left = [x for x, y0, y1 in table["v"] if x <= cx and y0 - tol <= cy <= y1 + tol]
        right = [x for x, y0, y1 in table["v"] if x >= cx and y0 - tol <= cy <= y1 + tol]
        top = [y for y, x0, x1 in table["h"] if y <= cy and x0 - tol <= cx <= x1 + tol]
        bot = [y for y, x0, x1 in table["h"] if y >= cy and x0 - tol <= cx <= x1 + tol]
        if left and right and top and bot:
            box = (round(max(left), 1), round(max(top), 1), round(min(right), 1), round(min(bot), 1))
            by.setdefault(box, []).append(w)
    out = []
    for box, ws in by.items():
        ws.sort(key=lambda w: (round((w[1] + w[3]) / 2 / 3), w[0]))
        out.append({"box": box, "text": " ".join(w[4] for w in ws)})
    return out


def _captions(lines, n=r"\d+"):
    return [ln for ln in lines if re.match(r"\s*Table\s+%s\b(?!\.\d)" % n, " ".join(w[4] for w in ln["words"]))]


def pick(tabs, lines, cite, prev_lines=None):
    """(table, caption text) of the table under the caption 'Table <n>' the cite names, on this page. A page without
    that caption continues it when the previous page has it and this page's first table sits above every caption
    on the page (ST's newer template prints no '(continued)' caption). With no 'Table <n>' in the cite, the only
    table on the page. (None, "") if none of these."""
    m = re.search(r"\bTable\s+(\d+)\b", cite or "")
    if m:
        caps = _captions(lines, m[1])
        if len(caps) > 1:
            return None, ""
        prev = _captions(prev_lines or [], m[1])
        if not caps and len(prev) == 1 and tabs:
            first = tabs[0]["bbox"][1]
            if not any(min(w[1] for w in ln["words"]) < first for ln in _captions(lines)):
                return tabs[0], " ".join(w[4] for w in prev[0]["words"])
        if caps:
            y0 = min(w[1] for w in caps[0]["words"])
            below = [t for t in tabs if t["bbox"][1] >= y0]
            if not below:
                return None, ""
            t = below[0]
            text = " ".join(w[4] for ln in lines for w in ln["words"]
                            if y0 - 1 <= (w[1] + w[3]) / 2 <= t["bbox"][1])
            return t, text
    return (tabs[0], "") if len(tabs) == 1 else (None, "")


# ---------------------------------------------------------------- the grid

def grid(cs):
    """Annotate cells: header flag, kind (min/typ/max/None) and the header chain above each cell."""
    data = [c for c in cs if as_number(c["text"]) is not None or is_dash(c["text"]) or value_of(c["text"])]
    if not data:
        return None
    top = min(c["box"][1] for c in data)
    heads = [c for c in cs if c["box"][3] <= top + 1]
    for c in cs:
        c["header"] = c in heads
        cx = (c["box"][0] + c["box"][2]) / 2
        c["heads"] = [] if c["header"] else [h for h in heads if h["box"][0] - 1 <= cx <= h["box"][2] + 1]
        kinds = {KINDS[w] for h in c["heads"] for w in re.findall(r"[a-z]+", FOOT.sub(" ", norm(h["text"])))
                 if w in KINDS}
        c["kind"] = kinds.pop() if len(kinds) == 1 else None
        if not kinds and c["kind"] is None and any(re.fullmatch(r"values?", squash(h["text"])) for h in c["heads"]):
            c["kind"] = "value"  # a single Value column (absolute maximum ratings): '-0.3 to 70' or '200'
        c["unit_col"] = any(re.fullmatch(r"units?", squash(h["text"])) for h in c["heads"])
    return cs


def context(v, cs):
    """Text of a value cell's headers, and of each label cell its row band crosses, with that label's headers."""
    cy = (v["box"][1] + v["box"][3]) / 2
    band = [c for c in cs if not c["header"] and c["box"][1] - 1 <= cy <= c["box"][3] + 1 and c is not v]
    labels = [c for c in band if c["kind"] is None]
    parts = [h["text"] for h in v["heads"]] + [t for c in labels for t in [c["text"]] + [h["text"] for h in c["heads"]]]
    return " | ".join(parts), labels


def unit_of(v, labels):
    us = [c["text"] for c in labels if c["unit_col"]]
    if len(us) == 1:
        return us[0]
    own = [m for h in v["heads"] for m in re.findall(r"\(([^()]*[a-zA-Zµμ°Ω%][^()]*)\)", h["text"])]
    return own[-1] if len(own) == 1 else None


def matches(ctx, nums, words, table_text):
    sq, cn = squash(ctx), numbers_in(ctx)
    tn = numbers_in(table_text)
    tsq = squash(table_text)
    return (all(n in cn for n in nums if n in tn)
            and all(holds(sq, w) for w in words if holds(tsq, w)))


def check(row, page_words, lines, rules, prev_lines=None, memo=None):
    """(status, why) of one [param] row against the cited table on its page; rules from page_rules; prev_lines, the
    previous page's lines, for a table continued from there. memo: a dict kept by the caller for this page, so its
    tables and cells are worked out once for all of the page's rows."""
    memo = {} if memo is None else memo
    if "tables" not in memo:
        memo["tables"] = tables(page_words, *rules)
    tabs = memo["tables"]
    t, caption = pick(tabs, lines, row.get("cite", ""), prev_lines)
    if t is None:
        return "UNSURE", "grid: cited table not found once among %d ruled tables on the page" % len(tabs)
    l, tp, r, b = t["bbox"]
    inside = [w for w in page_words if l - 1 <= (w[0] + w[2]) / 2 <= r + 1 and tp - 1 <= (w[1] + w[3]) / 2 <= b + 1]
    if ("cells", id(t)) not in memo:
        memo["cells", id(t)] = grid(cells(t, inside))
    cs = memo["cells", id(t)]
    if not cs:
        return "UNSURE", "grid: no numeric cell in the table"
    nums, words = cite_words(row.get("cite", ""), caption)
    said = nums | numbers_in(" ".join(str(row.get(k, "")) for k in ("conditions", "name", "symbol")))
    if not nums and not words:
        return "UNSURE", "grid: the cite names no row or column after the table title"
    table_text = " | ".join(c["text"] for c in cs)
    found = {}
    for k in ("min", "typ", "max", "value"):
        cands = []
        for v in cs:
            ok = value_of(v["text"]) if k == "value" else (as_number(v["text"]) is not None or is_dash(v["text"]))
            if v["header"] or v["kind"] != k or not ok:
                continue
            ctx, labels = context(v, cs)
            if matches(ctx, nums, words, table_text) and numbers_in(ctx) <= said:
                cands.append((v, labels))
        found[k] = cands
    stored = {k: float(row[k]) for k in ("min", "typ", "max") if k in row}
    if not stored:
        return "UNSURE", "grid: row has no min/typ/max number"
    if not any(found[k] for k in stored) and found["value"]:
        return value_check(row, stored, found["value"], cs)
    for k, val in stored.items():
        c = found[k]
        if len(c) != 1:
            return "UNSURE", "grid: %d %s cells match the cite" % (len(c), k.upper())
        v, labels = c[0]
        p = as_number(v["text"])
        if p is None:
            return "UNSURE", "grid: the %s cell prints no number" % k.upper()
        unit = unit_of(v, labels)
        if unit is None:
            return "UNSURE", "grid: no unit cell for the %s cell" % k.upper()
        if squash(unit) != squash(row.get("unit", "")):
            return "UNSURE", "grid: printed unit %r differs from the stored unit" % unit
        if abs(p - val) > 1e-9 * max(abs(p), abs(val)):
            return "DISAGREE", "grid: %s cell prints %s, committed %s (CHECK ONLY, adjudicate on the page image)" % (
                k.upper(), "%.6g" % p, "%.6g" % val)
    for k in ("min", "typ", "max"):
        if k not in stored and len(found[k]) == 1 and as_number(found[k][0][0]["text"]) is not None:
            return "UNSURE", ("grid: the %s cell of this row prints %s, which the row does not store (another row "
                              "may hold it)" % (k.upper(), "%.6g" % as_number(found[k][0][0]["text"])))
    where = "; ".join("%s cell [%s]" % (k.upper(), clip(context(found[k][0][0], cs)[0])) for k in stored)
    return "AGREE", "grid: one cell per stored column; number and unit equal: " + where


def formula(t):
    """A limit printed as a share of a rail ('0.3V DD(1)', '0.4 x VDD - 0.1') as its sorted characters, or None. Sorted, because a
    subscript set on its own line comes out of the PDF in another place ('0.47V + DD (2) 0.25')."""
    s = re.sub(r"\(\d\)", "", norm(t))
    s = re.sub(r"[\sx*\u00d7]", "", s)
    return "".join(sorted(s)) if re.search(r"\d", s) and "v" in s and re.fullmatch(r"[\d.+\-a-z]+", s) else None


def locate(row, page_words, lines, rules, prev_lines=None):
    """Where a [param] row stands in its ruled table, for a picture: {"table", "head" (bottom of the header cells), "values", "labels"}
    (cells), or None. A cell is found by the cite's words, then by those of the conditions, and by its number only when both leave
    several. So a cell that prints another number than the row is still the one shown; the caller compares."""
    tabs = tables(page_words, *rules)
    t, caption = pick(tabs, lines, row.get("cite", ""), prev_lines)
    stored = {k: float(row[k]) for k in ("min", "typ", "max") if k in row} or ({"text": formula(row["text"])} if formula(row.get("text", "")) else {})
    if t is None or not stored or (not caption and re.search(r"\bTable\s+\d+\b", row.get("cite", ""))):
        return None                                            # the page's only table is not the one the cite names
    l, tp, r, b = t["bbox"]
    cs = grid(cells(t, [w for w in page_words if l - 1 <= (w[0] + w[2]) / 2 <= r + 1 and tp - 1 <= (w[1] + w[3]) / 2 <= b + 1]))
    nums, words = cite_words(row.get("cite", ""), caption)
    if not cs or not (nums or words):
        return None
    table_text = " | ".join(c["text"] for c in cs)
    said = [w for w in _words(" ".join(str(row.get(k, "")) for k in ("conditions", "name")))[1] if holds(squash(table_text), w)]

    plus_minus = "min" in stored and stored["min"] == -stored.get("max", 0) != 0  # one cell, often under Max, prints both

    def printed(v, k):
        if k == "text":
            return formula(v["text"])
        both = re.fullmatch(r"(?:\+/-|\u00b1)(\d+\.?\d*)", squash(v["text"]))
        got = {"min": -float(both[1]), "max": float(both[1])} if both else value_of(v["text"])
        return None if got is None else got.get(k, got.get("one"))

    def best(k, kind):
        found = [(v, context(v, cs)) for v in cs if not v["header"] and v["kind"] in kind and (printed(v, k) is not None or is_dash(v["text"]) and not plus_minus)]
        found = [(v, ctx, labels) for v, (ctx, labels) in found if matches(ctx + (" | " + v["text"] if k == "text" or plus_minus else ""), nums, words, table_text)]
        for score in (lambda v, ctx: sum(holds(squash(ctx), w) for w in said), lambda v, ctx: printed(v, k) == stored[k]):
            top = max((score(v, ctx) for v, ctx, _ in found), default=0)
            found = [f for f in found if score(f[0], f[1]) == top]
        return found

    left = {k: best(k, ("min", "typ", "max")) if k == "text" else best(k, ("min", "max", "value")) if plus_minus else best(k, (k,)) or best(k, ("value",)) for k in stored}
    sure = [f[0][0] for f in left.values() if len(f) == 1]
    same_row = lambda a, b: min(a["box"][3], b["box"][3]) - max(a["box"][1], b["box"][1]) > 1  # noqa: E731
    left = {k: f if len(f) == 1 else [x for x in f if sure and all(same_row(x[0], v) for v in sure)] for k, f in left.items()}
    if any(len(f) != 1 for f in left.values()):
        return None
    hits = {k: f[0] for k, f in left.items()}
    values, labels = [], []
    for v, _, ls in hits.values():
        values += [v] if v not in values else []
        labels += [c for c in ls if c not in labels]
    return {"table": t, "head": max((c["box"][3] for c in cs if c["header"]), default=tp), "values": values, "labels": labels,
            "differs": [k for k in stored if printed(hits[k][0], k) != stored[k]]}


def value_check(row, stored, cands, cs):
    """A row against a Value column cell: 'a to b' must equal the stored min and max (and nothing else stored); a
    single number the row's one stored number."""
    if len(cands) != 1:
        return "UNSURE", "grid: %d Value cells match the cite" % len(cands)
    v, labels = cands[0]
    printed = value_of(v["text"])
    unit = unit_of(v, labels)
    if unit is None:
        return "UNSURE", "grid: no unit cell for the Value cell"
    if squash(unit) != squash(row.get("unit", "")):
        return "UNSURE", "grid: printed unit %r differs from the stored unit" % unit
    if "one" in printed:
        if len(stored) != 1:
            return "UNSURE", "grid: the Value cell prints one number, the row stores %d" % len(stored)
        printed = {next(iter(stored)): printed["one"]}
    elif set(stored) != {"min", "max"}:
        return "UNSURE", "grid: the Value cell prints a range, the row stores %s" % "/".join(sorted(stored))
    for k, val in stored.items():
        p = printed[k]
        if abs(p - val) > 1e-9 * max(abs(p), abs(val)):
            return "DISAGREE", "grid: Value cell prints %s for %s, committed %s (CHECK ONLY, adjudicate on the page " \
                               "image)" % ("%.6g" % p, k.upper(), "%.6g" % val)
    return "AGREE", "grid: one Value cell; number(s) and unit equal: Value cell [%s]" % clip(context(v, cs)[0])


def clip(text, n=110):
    text = re.sub(r"\s+", " ", text)
    return text if len(text) <= n else text[:n - 3] + "..."
