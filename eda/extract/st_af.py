"""Alternate functions of every GPIO of an ST microcontroller, read from its datasheet's pin description table.

    python -m eda.extract.st_af <Value>            reads the part's datasheet_file; writes parts/<Mfr>/<Value>/alternate_functions.toml
    python -m eda.extract.st_af <Value> --check    the same read, compared with the stored file; writes nothing

ST prints each pin's alternate functions in one cell of the "pin and ball descriptions" table, a comma list that ends in
EVENTOUT, centred on the pin's row. The reader anchors on each I/O row of the table and takes the cell lists in order, between the
"Notes" and "Additional functions" columns; a page whose number of lists differs from its number of rows is refused, so a list is
never given to the wrong pin. Names joined by "/" (SPI1_SCK/I2S1_CK) are one function under each name; "(boot)" is dropped; a name broken
over two lines (ETH_RMII_REF_C, LK) is joined.

One reader only (the PDF text): the file is unreviewed library data, which an analysis may read for pin assignments, not for a
number. Every GPIO of the part's [[pin]] table must get a list, or nothing is written.
"""

import re
import subprocess
import sys
from pathlib import Path

from ..part import ROOT, find, read_toml

TITLE = "pin and ball descriptions"
ANCHOR = re.compile(r"\sI/O\s")
NAME = re.compile(r"^.{15,75}?\b(P[A-K]\d+)\b")
GPIO = re.compile(r"P[A-K]\d+")
FUNC = re.compile(r"[A-Z][A-Z0-9]*_[A-Z0-9_]+")


def pages(pdf):
    """Text of each page of the PDF (pdftotext -layout), from 1."""
    out = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True, text=True).stdout
    return out.split("\f")


def columns(lines):
    """(left, right) character columns of the alternate-function cells: right of "Notes", left of "Additional", in the headers
    under the table's title (a legend above it on the same page has an "Additional" of its own)."""
    lines = lines[next((i for i, ln in enumerate(lines) if TITLE in ln), 0):]
    left = next((ln.index("Notes") + len("Notes") for ln in lines if re.search(r"\bNotes\b", ln)), None)
    right = next((ln.index("Additional") for ln in lines if "Additional" in ln), None)
    if left is None or right is None or right <= left:
        raise ValueError("no Notes and Additional functions headers on the page")
    return left, right - 1


def names(cell):
    """Function names of one joined cell list: "/" pairs are one function under each name, "(boot)" is dropped."""
    out = []
    for item in (x.strip() for x in cell.split(",")):
        for name in item.split("/"):
            name = re.sub(r"\(boot\)$", "", name.strip())
            if FUNC.fullmatch(name):
                out.append(name)
    return out


def page_functions(text):
    """{pin: [function, ...]} of one page of the table; ValueError when rows and cell lists do not pair up."""
    lines = text.splitlines()
    left, right = columns(lines)
    anchors = []
    for i, ln in enumerate(lines):
        if ANCHOR.search(ln) and "structure" not in ln and "NRST" not in ln:
            name = None
            for j in (i, i - 1, i + 1, i - 2, i + 2):
                m = NAME.match(lines[j]) if 0 <= j < len(lines) else None
                if m:
                    name = m.group(1)
                    break
            if name is None:
                raise ValueError(f"no pin name near line {i + 1}: {ln.strip()[:60]}")
            anchors.append(name)
    head = next(i for i, ln in enumerate(lines) if "Alternate functions" in ln and i > next(j for j, x in enumerate(lines) if TITLE in x))
    lists, cur = [], ""
    for ln in lines[head + 1:]:
        cell = ln[left:right]
        if right < len(ln) and ln[right] != " ":  # a word of the next column that starts inside the window
            cell = cell.rsplit(" ", 1)[0] if " " in cell else ""
        if 0 < left <= len(ln) and ln[left - 1] != " ":  # the tail of a word of the column before
            cell = cell.split(" ", 1)[1] if " " in cell else ""
        cell = cell.strip()
        if not cell or cell == "-":
            continue
        # a line that ends inside a name (no comma) is continued on the next: ETH_RMII_REF_C + LK
        cur += cell if not cur or cur.endswith((",", "/")) else cell  # no comma at the end: the name goes on
        if "EVENTOUT" in cell:
            lists.append(names(cur))
            cur = ""
    if len(lists) != len(anchors):
        raise ValueError(f"{len(anchors)} I/O rows but {len(lists)} function lists ending in EVENTOUT")
    return {a: sorted(set(f)) for a, f in zip(anchors, lists)}


def read(pdf):
    """({pin: [function, ...]}, [page numbers]) of the whole table."""
    out, used = {}, []
    for n, text in enumerate(pages(pdf), 1):
        if TITLE in text and "Alternate functions" in text and ANCHOR.search(text):
            try:
                got = page_functions(text)
            except ValueError as e:
                raise ValueError(f"page {n}: {e}") from None
            out.update(got)
            used.append(n)
    return out, used


def toml_text(value, funcs, used, gpios):
    lines = [f"# {value}: alternate functions of each GPIO, read by eda.extract.st_af from the datasheet's pin description table",
             f"# (DS p.{used[0]}-{used[-1]}, column Alternate functions). One reader, unreviewed: pin assignments only, never a number.", ""]
    lines += [f'{p} = [{", ".join(chr(34) + f + chr(34) for f in funcs[p])}]' for p in sorted(gpios, key=lambda s: (s[1], int(s[2:])))]
    return "\n".join(lines) + "\n"


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print(__doc__)
        return 2
    folder = find(args[0])[0]
    part = read_toml(folder / "component.toml")
    pdf = ROOT / part["part"]["datasheet_file"]
    gpios = [n for n in (p["name"].split("-")[0] for p in part["pin"]) if GPIO.fullmatch(n)]  # PC14-OSC32_IN is PC14
    funcs, used = read(pdf)
    missing = [p for p in gpios if p not in funcs]
    if missing:
        print(f"FAIL: no function list for {', '.join(missing)}; nothing written")
        return 1
    text = toml_text(args[0], funcs, used, gpios)
    out = folder / "alternate_functions.toml"
    if "--check" in args:
        same = out.is_file() and out.read_text(encoding="utf-8") == text
        print(f"{'PASS' if same else 'FAIL'}: {out.relative_to(ROOT)} {'matches' if same else 'differs from'} the datasheet")
        return 0 if same else 1
    out.write_text(text, encoding="utf-8")
    print(f"PASS: {len(gpios)} GPIOs, pages {used[0]} to {used[-1]}; wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
