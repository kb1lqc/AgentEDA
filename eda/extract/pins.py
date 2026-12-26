"""The pins of a part, and their functions, from a datasheet's Pin Functions table.

    python -m eda.extract.pins <Value>
        Prints, per pin, `<number> <name> | OK|ASK | <function> | <cite>` as eda.intake would write it. Writes nothing.

A pin is filled only when one row of the table holds both its number and its name (N.C and one name on several numbers
included); the function is that row's description text as printed, bounded by the ruling lines above and below it. Everything
else is a question.

A part without [[pin]] rows gets them from the table itself (`propose`), all or none: the rows must hold every number from 1 to the
package's pin count exactly once, and the page image must show the same numbers as the text layer. The electrical type follows the
table's I/O column and the name (`kind`); one it cannot tell is a question.
"""

import re
import sys

from . import ds_index as D
from . import grid as G
from . import rows as R

NAME_HEAD = re.compile(r"(?i)^(?:pin\s*)?(?:name|symbol)$")
NUM_HEAD = re.compile(r"(?i)^(?:no\.?|pin|#|number|nr\.?)$")
TYPE_CELL = re.compile(r"(?i)(?:I|O|I/O|P|G|S|PWR|GND|AI|AO|DI|DO|DIO|A|IO|input|output|power|ground|[-\u2013\u2014])(?:\(\d\))?")
DESC_HEAD = re.compile(r"(?i)^(?:descriptions?|functions?)$")


def same(a, b):
    """Pin names equal but for case, blanks, brackets, dots and the dash used."""
    f = lambda t: re.sub(r"[\s().~{}/#*]", "", R.clean(t)).upper()  # noqa: E731
    return f(a) == f(b) and f(a) != ""


def tables(pdf):
    """[{page, printed, title, rows: [{numbers, names, text}]}] of every pin table."""
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", pdf, "-"])
    pgs = D.parse_bbox(xhtml) if rc == 0 else []
    printed, _ = D.printed_pages(pgs)
    out = []
    for pn, pg in enumerate(pgs, 1):
        lines = R.page_lines(pg)
        for i, ln in enumerate(lines):
            near = [w for x in lines if abs(x["ymid"] - ln["ymid"]) < 16 for w in x["words"]]
            name = [w for w in ln["words"] if NAME_HEAD.match(w[4])]
            num = [w for w in near if NUM_HEAD.match(w[4]) and not (name and w == name[0])]
            desc = [w for w in near if DESC_HEAD.match(w[4])]
            if not (len(name) == 1 and num and desc and R.mid(desc[-1]) > R.mid(name[0])):
                continue
            title, _ = R.title_above(lines, {"y0": min(w[1] for w in near), "y1": 0})
            if not re.search(r"(?i)\bpin", title):
                continue
            t = read(lines, G.page_rules(pdf, pn) or ([], []), ln, name[0], pg["h"])
            if t:
                out.append({"page": pn, "printed": printed.get(pn), "title": re.sub(r"\s*\(continued\)", "", title), "rows": t})
            break
    return out


def read(lines, rules, head, name, height):
    top = max(w[3] for w in head["words"])
    end = height * 0.93
    for ln in lines:
        t = " ".join(w[4] for w in ln["words"])
        if ln["ymid"] > top + 6 and (re.match(r"^\(1\)|^\d+(?:\.\d+)*\s+[A-Z][a-z]", t) or D.classify(t) or D.caption(ln)):
            end = min(end, ln["y0"] - 1 if "y0" in ln else ln["ymid"] - 5)
    words = [w for ln in lines if top - 1 < ln["ymid"] < end for w in ln["words"]]
    cols = R.channels(words, 0, 1e9)
    if len(cols) < 3:
        return []
    ncol = min(cols, key=lambda c: 0 if c[0] - 4 <= R.mid(name) <= c[1] + 4 else abs((c[0] + c[1]) / 2 - R.mid(name)))
    numbered = lambda c: sum(bool(re.fullmatch(r"[A-Z]?\d{1,3},?", w[4])) for w in words if c[0] - 1 <= R.mid(w) <= c[1] + 1)  # noqa: E731
    pcol = max((c for c in cols if c != ncol), key=numbered)
    dcol = max(cols, key=lambda c: c[1] - c[0])
    kinds = lambda c: sum(bool(TYPE_CELL.fullmatch(w[4])) for w in words if c[0] - 1 <= R.mid(w) <= c[1] + 1)  # noqa: E731
    tcol = max((c for c in cols if c not in (ncol, pcol, dcol)), key=kinds, default=None)
    several = sum(numbered(c) >= 3 for c in cols if c not in (ncol, dcol)) > 1
    if dcol in (ncol, pcol) or not numbered(pcol):
        return []
    inside = lambda c, lo, hi: [w for w in words if c[0] - 1 <= R.mid(w) <= c[1] + 1 and lo <= R.ymid(w) <= hi]  # noqa: E731
    cuts = sorted({round(r[0], 1) for r in rules[0] if top - 3 < r[0] < end + 6 and min(r[2], dcol[1]) - max(r[1], dcol[0])
                   > 0.5 * (dcol[1] - dcol[0])})
    cuts = [top - 1] + [c for c in cuts if c > top + 3] + [end]
    out = []
    for lo, hi in zip(cuts, cuts[1:]):
        nums = re.findall(r"[A-Z]?\d{1,3}", R.join(inside(pcol, lo, hi)))
        text = R.join(inside(dcol, lo, hi))
        names = R.join(inside(ncol, lo, hi))
        if (nums or PAD_NAME.fullmatch(plain_name(names))) and names and text:
            out.append({"numbers": nums, "names": names, "text": text, "type": R.join(inside(tcol, lo, hi)) if tcol and kinds(tcol) else "",
                        "boxes": inside(pcol, lo, hi), "several": several})
    return out


def plain_name(t):
    """A pin name on one line: words printed once per pin number are one name, no blanks round a slash."""
    words = re.sub(r"\s*/\s*", "/", R.clean(t)).split()
    return words[0] if words and len(set(words)) == 1 else " ".join(words)


def match(pins, tabs):
    """{pin number: (function, cite)} for the pins one row settles, and {number: why} for the rest."""
    from ..intake import plain
    good, bad = {}, {}
    for p in pins:
        num, name = str(p["number"]), p["name"]
        hits = [(t, r) for t in tabs for r in t["rows"] if num in r["numbers"] and
                (same(r["names"], name) or any(same(x, name) for x in r["names"].split()) and len(r["names"].split()) == 1)]
        texts = {r["text"] for _, r in hits}
        if len(texts) == 1:
            t, r = hits[0]
            page = f"p.{t['printed']}" if t["printed"] else f"PDF p.{t['page']}"
            good[num] = (plain(r["text"]).rstrip("."), f"DS {page}, {plain(t['title'])}, {plain(name)} (pin {num})")
        elif texts:
            bad[num] = "several rows of the pin table hold this number and name"
        else:
            here = [r["names"] for t in tabs for r in t["rows"] if num in r["numbers"]]
            bad[num] = f"the pin table names pin {num} {here[0]!r}, the symbol {name!r}" if here else \
                "no row of a pin table holds this number" if tabs else "no pin table found"
    return good, bad


def fill(text, data, pdf, known=None):
    """(component.toml text with empty pin functions and cites filled, pins filled, [question]). known: {(number, name):
    (function, cite)} settled elsewhere (eda.extract.sibling.pins), used in place of the pin table."""
    empty = [p for p in data.get("pin", []) if not p.get("function") or not p.get("cite")]
    if not empty:
        return text, 0, []
    if known is None:
        good, bad = match(empty, tables(pdf))
    else:
        good = {str(p["number"]): known[str(p["number"]), p["name"]] for p in empty if (str(p["number"]), p["name"]) in known}
        bad = {str(p["number"]): "no pin table, and the sister parts do not settle it" for p in empty if str(p["number"]) not in good}
    done = 0
    for p in empty:
        num = str(p["number"])
        if num not in good:
            continue
        m = re.search(r'(?ms)^\[\[pin\]\][^\[]*?^number\s*=\s*"%s"(?=[ \t]*(?:#.*)?$).*?(?=^\[|\Z)' % re.escape(num), text)
        if not m:
            bad[num] = "its [[pin]] table could not be located"
            continue
        block = m[0]
        for field, value in zip(("function", "cite"), good[num]):
            if not re.search(rf"(?m)^{field}\s*=", block):  # after the last field of the table
                last = list(re.finditer(r"(?m)^\w+\s*=.*$", block))[-1]
                block = block[:last.end()] + f'\n{field:<8} = ""' + block[last.end():]
            block = re.sub(r'(?m)^(%s\s*=\s*)""' % field, lambda k: k[1] + '"' + value.replace('"', "'") + '"', block, count=1)
        text = text[:m.start()] + block + text[m.end():]
        done += 1
    names = {str(p["number"]): p["name"] for p in empty}
    return text, done, [{"about": "pin", "page": "-", "table": "pins", "label": f"{n} {names[n]}", "printed": "-", "why": w}
                        for n, w in bad.items()]


SUPPLY = re.compile(r"(?i)[ADP]?(?:GND|VSS|VDD|VCC|VEE|VIN|AVIN|PVIN|VBAT|VS|VSP|VM|VDDIO|VDDA|VSSA)\d*|[+-]V[SC]?C?|V[+-]")
PADDED = re.compile(r"(?i)powerpad|\bQFN|QFN\b|SON\b|\bHV?T?SS?OP|\bHSOIC|exposed pad")
PAD_NAME = re.compile(r"(?i)(?:EP|PAD|DAP|(?:exposed|thermal)\s*(?:thermal\s*)?pad|epad|powerpad)")


def kind(name, column, text):
    """(electrical type, sure) of a pin from its name, the table's I/O column and its description."""
    c = re.sub(r"\(\d\)", "", R.clean(column)).strip().upper()
    if re.fullmatch(r"(?i)(?:N\.?/?C\.?|DNC)\d*", name):
        return "no_connect", True
    if re.search(r"(?i)open[- ](?:drain|collector)", text):
        return "open_collector", True
    if PAD_NAME.fullmatch(name):
        return "passive", True
    if SUPPLY.fullmatch(name) or c in ("P", "G", "PWR", "GND", "POWER", "GROUND", "S") and not re.search(r"(?i)switch|output", text):
        return "power_in", True
    says = {w.lower() for w in re.findall(r"(?i)\b(?:input|output)\b", text)}
    if c in ("I", "AI", "DI", "INPUT"):
        return "input", says != {"output"}
    if c in ("O", "AO", "DO", "OUTPUT"):
        return "output", says != {"input"}
    if c in ("I/O", "IO", "DIO"):
        return "bidirectional", True
    last = re.search(r"(?i)\b(input|output)\b[^.\w]*(?:\.|$)", re.split(r"[.,(]\s", text + " ")[0] + ".")
    if last and len(says) == 1:                            # "SPI digital data input."
        return last[1].lower(), True
    return (says.pop() if len(says) == 1 else "passive"), False


def pin_count(package):
    """The pin count a package name prints (VSSOP-10, 14-pin SOIC, LQFP144), or None."""
    m = re.search(r"(?i)[A-Z]-?(\d{1,3})L?\b(?!\s*[x.])|\b(\d{1,3})[- ]?(?:pins?|lead)", re.sub(r"(?i)\b(?:SOT|SC|TO|DO)-?\d+", "SOT", (package or "").split("(")[0]))
    return int(m[1] or m[2]) if m else None


def propose(data, pdf):
    """([[[pin]] table], [question]) for a part that has no [[pin]] rows: every pin from the pin table, or none with the reason."""
    from . import ink
    from ..intake import plain
    tabs, count = tables(pdf), pin_count(data["part"].get("package"))
    ask = lambda why, label="[[pin]]", page="-": {"about": "pin", "page": page, "table": "pins", "label": label, "printed": "-", "why": why}  # noqa: E731
    if not tabs:
        return [], [ask("no pin table the script can read: write the [[pin]] rows (number, name, type, function, cite) from the page image, then run fill again")]
    groups = []                                            # a table runs on over following pages; a new package starts another
    for t in tabs:
        held = {x for g in groups[-1:] for u in g for r in u["rows"] for x in r["numbers"]}
        if groups and t["page"] == groups[-1][-1]["page"] + 1 and not held & {x for r in t["rows"] for x in r["numbers"]}:
            groups[-1].append(t)
        else:
            groups.append([t])
    fits, why, absent = [], [], []
    for g in groups:
        rows = [(t, r) for t in g for r in t["rows"]]
        nums = [x for _, r in rows for x in r["numbers"]]
        want = count or max((int(x) for x in nums if x.isdigit()), default=0)
        lost = [str(i) for i in range(1, want + 1) if str(i) not in nums]
        page = g[0]["printed"] or f"PDF {g[0]['page']}"
        if any(r["several"] for _, r in rows):
            why.append(f"p.{page}: the table has a number column per package")
        elif any(len(r["numbers"]) > 1 and " " in plain_name(r["names"]) and "," not in r["names"] for _, r in rows):
            why.append(f"p.{page}: rows of the table run together")
        elif len(set(nums)) != len(nums):
            why.append(f"p.{page}: a pin number stands in two rows")
        elif count and len(nums) == count and lost and max(map(int, nums)) <= count + len(lost):
            fits.append(rows)                              # a position without a pin, as TI's DGX0019A
            absent += lost
        elif lost or any(x.isdigit() and int(x) > want + 1 for x in nums):
            why.append(f"p.{page}: read {len(nums)} pins of {want}" + (f", without {', '.join(lost[:8])}" if lost else ""))
        else:
            fits.append(rows)
    if len(fits) != 1:
        return [], [ask(("more than one pin table fits the package" if fits else "; ".join(why)) + ": write the [[pin]] rows from the page image, then run fill again")]
    pages, out = {}, []
    more = [ask(f"the package has no pin {', '.join(absent)}: is that position empty on its outline drawing?")] if absent else []
    for t, r in fits[0]:
        if t["page"] not in pages:
            pages[t["page"]] = ink.gray(pdf, t["page"])
        for w in r["boxes"]:
            if not any(ink.agrees(w[4].rstrip(","), seen) or ink.agrees(w[4], seen) for seen in ink.read_word(pages[t["page"]], w[:4])):
                return [], [ask(f"the page image does not confirm the pin number {w[4]!r} ({plain(r['names'])}): write the [[pin]] rows from the page image")]
        name = plain_name(plain(r["names"]))
        if not r["numbers"] and count and PADDED.search(data["part"]["package"]):
            r = dict(r, numbers=[str(count + 1)])          # the pad's number is the library's choice: the next one
        if not r["numbers"]:
            more.append(ask("a pad without a printed number: if this package has it, add its [[pin]] with the next number and run fill again", name))
            continue
        page = f"p.{t['printed']}" if t["printed"] else f"PDF p.{t['page']}"
        split = name.split(", ") if len(r["numbers"]) > 1 else []
        for i, num in enumerate(r["numbers"]):
            own = split[i] if len(split) == len(r["numbers"]) else name
            typ, sure = kind(own, r["type"], r["text"])
            text = plain(r["text"]).rstrip(".")
            out.append({"number": num, "name": own, "type": typ, "function": text, "cite": f"DS {page}, {plain(t['title'])}, {own} (pin {num})"})
            if not sure:
                more.append(ask(f"the I/O column says {r['type'] or 'nothing'!r} and the description does not settle it: is this pin {typ}?", f"{num} {own}", page[2:]))
            if re.search(r"(?i)active[- ]low", text) and "~" not in own:
                more.append(ask("active low: does the datasheet print a bar over the name? The text layer has none", f"{num} {own}", page[2:]))
            if " " in own:
                more.append(ask("one name for the pin? The table prints several words", f"{num} {own}", page[2:]))
    return sorted(out, key=lambda p: (len(p["number"]), p["number"])), more


def main(argv=None):
    from ..part import ROOT, find, read_toml
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    data = read_toml(find(args[0])[0] / "component.toml")
    good, bad = match(data["pin"], tables(str(ROOT / data["part"]["datasheet_file"])))
    for p in data["pin"]:
        n = str(p["number"])
        print(f"{n} {p['name']} | " + (f"OK | {good[n][0]} | {good[n][1]}" if n in good else f"ASK | {bad[n]} | -"))
    print(f"{len(good)} OK, {len(bad)} ASK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
