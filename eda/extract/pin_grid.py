"""Check the stored pins of a many-package part against its pin table: one number column per package (ST's "Pin number" group). A
check, never a source: eda.review sheet prints what it finds beside the pins.

A row of the table is what the ruling lines round the pin's own number cell enclose, so nothing is taken from the row above or below.
Compared per pin: the name (up to a bracket), the pin type, the I/O structure, and every function name our text gives
(I2C2_SDA, WKUP4), which must be printed in that row. A type that is a decision of ours (a supply pin drawn passive) is reported as a
difference too: the engineer decides.
"""

import re

from . import grid as G

TYPES = {"S": "power_in", "I": "input", "O": "output", "I/O": "bidirectional", "ANA": "input"}
FUNCTION = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\b[A-Z]{3,}\d+\b|\b(?!GPIO\b)[A-Z]{4,}\b")  # I2C2_SDA, WKUP4, TRACECLK


def _mid(w):
    return (w[0] + w[2]) / 2


def _ymid(w):
    return (w[1] + w[3]) / 2


def package_code(package):
    """The package code that heads a number column (LQFP144, TFBGA100), or None."""
    m = re.match(r"[A-Z]+\d+\b", package or "")
    return m[0] if m else None


def page_rows(words, rules, code):
    """{pin number: {name, type, structure, text}} of one page's pin table for the package column headed `code`; {} when the page has none."""
    out = {}
    for t in G.tables(words, *rules):
        l, tp, r, b = t["bbox"]
        inside = [w for w in words if l - 1 <= _mid(w) <= r + 1 and tp - 1 <= _ymid(w) <= b + 1]
        head = {k: next((w for w in inside if w[4].strip("()").lower() == k), None) for k in (code.lower(), "name", "structure", "type")}
        if not all(head.values()):
            continue
        floor = max(w[3] for w in head.values())
        cells = [c["box"] for c in G.cells(t, inside)]
        cell_of = lambda x, y: next((c for c in cells if c[0] <= x <= c[2] and c[1] <= y <= c[3]), None)  # noqa: E731
        column = lambda w: cell_of(_mid(w), _ymid(w))  # noqa: E731
        cols = {k: column(w) for k, w in head.items()}
        if not all(cols.values()):
            continue
        for n in inside:
            if n[1] < floor or not re.fullmatch(r"\d{1,3}", n[4]) or not cols[code.lower()][0] <= _mid(n) <= cols[code.lower()][2]:
                continue
            box = column(n)
            if not box:
                continue
            row = sorted((w for w in inside if box[1] <= _ymid(w) <= box[3]), key=lambda w: (round(_ymid(w)), w[0]))
            text = lambda k: "".join(w[4] for w in row if cols[k][0] <= _mid(w) <= cols[k][2])  # noqa: E731
            if n[4] in out:
                return {}  # a number twice on a page: the rows were not read right
            out[n[4]] = {"name": re.sub(r"\(\d+\)", "", text("name")).split("(")[0], "type": text("type"), "structure": text("structure"),
                         "text": "".join(w[4] for w in row)}
    return out


def differences(pin, row):
    """What the table row prints otherwise than the stored pin: [text]."""
    out = []
    if row["name"] != pin["name"]:
        out.append(f"name {row['name']}")
    if TYPES.get(row["type"]) != pin["type"]:
        out.append(f"type {row['type'] or '-'}, ours {pin['type']}")
    ours = re.search(r"I/O structure (\w+)", pin["function"])
    if (ours[1] if ours else "") != row["structure"].strip("-"):
        out.append(f"I/O structure {row['structure'] or '-'}, ours {ours[1] if ours else '-'}")
    out += [f"{f} not in this row" for f in FUNCTION.findall(pin["function"]) if f not in row["text"]]
    return out


def check(pins, package, page_of, words_of, rules_of):
    """({number: row or None}, {number: [difference]}); page_of(pin) gives its cited page, words_of and rules_of a page's words and rules."""
    code, seen, rows, bad = package_code(package), {}, {}, {}
    for p in pins:
        pn = page_of(p)
        if code and pn and pn not in seen:
            rules = rules_of(pn)
            seen[pn] = page_rows(words_of(pn), rules, code) if rules else {}
        row = rows[p["number"]] = seen.get(pn, {}).get(p["number"])
        found = differences(p, row) if row else ["row not read on the cited page"]
        if found:
            bad[p["number"]] = found
    return rows, bad
