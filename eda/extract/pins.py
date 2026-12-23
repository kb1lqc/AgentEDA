"""Pin functions from a datasheet's Pin Functions table, matched to the pins the symbol already gave.

    python -m eda.extract.pins <Value>
        Prints, per pin, `<number> <name> | OK|ASK | <function> | <cite>` as eda.intake would write it. Writes nothing.

A pin is filled only when one row of the table holds both its number and its name (N.C and one name on several numbers
included); the function is that row's description text as printed, bounded by the ruling lines above and below it. The
number and name come from the symbol, the pairing from the datasheet, so this is also the pin-table check. Everything
else is a question.
"""

import re
import sys

from . import ds_index as D
from . import grid as G
from . import rows as R

NAME_HEAD = re.compile(r"(?i)^(?:pin\s*)?(?:name|symbol)$")
NUM_HEAD = re.compile(r"(?i)^(?:no\.?|pin|#|number|nr\.?)$")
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
        if nums and names and text:
            out.append({"numbers": nums, "names": names, "text": text})
    return out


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
