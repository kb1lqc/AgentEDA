"""Bring the symbol drawings inside a schematic sheet up to date with the library.

    python -m eda.sheet_symbols <sheet.kicad_sch | Block>...            names each symbol whose drawing differs from its part's; changes nothing
    python -m eda.sheet_symbols --write <sheet.kicad_sch | Block>...    puts the library's drawing in its place

A KiCad sheet holds its own copy of every symbol, so a part's new drawing does not reach it by itself. Only the drawing is replaced: body, pins,
and whether pin names and numbers show. The fields, the wires and the placed parts stay as they are, byte for byte. A symbol whose pins would end
somewhere else, or have another number or unit, is refused, because its wires would come loose. A pin that only takes a new name or type keeps its wires,
so it is drawn and the change is named. A board's locked/ sheets follow their blocks (eda.board
draw): use this on the blocks and on the board's own top sheet. Exit 1 when a drawing differs (without --write) or is refused.
"""

import sys
import tomllib
from pathlib import Path

from . import kicad
from .part import ROOT

DRAWING = ("symbol", "pin_names", "pin_numbers")


def library(built=None):
    """{name in a sheet, without the library's nickname: (part, its symbol)}, from the built library (eda.kicad build) and the parts, for every part and every part number that has a symbol of its own."""
    out = {}
    for file in sorted((ROOT / "parts").glob("*/*/component.toml")):
        info = tomllib.loads(file.read_text(encoding="utf-8"))["part"]
        path = file.parent / info.get("kicad_symbol", "")
        if path.is_file():
            symbol = next(c for c in kicad.read(path) if isinstance(c, list) and c[0] == "symbol")
            out[symbol[1]] = out[file.parent.name] = (file.parent.name, symbol)
    for group in sorted((Path(built) if built else ROOT / "out" / "kicad").glob("AgentEDA_*.kicad_sym")):
        all_of = {c[1]: c for c in kicad.read(group)[1:] if isinstance(c, list) and c[0] == "symbol"}
        for name, symbol in all_of.items():
            base = next((c[1] for c in symbol if isinstance(c, list) and c[0] == "extends"), name)
            out.setdefault(name, (base, all_of[base]))
    return out


def drawing(symbol):
    """The nodes that draw the symbol, without the names of its units and the ids KiCad adds."""
    def bare(node):
        return [bare(c) if isinstance(c, list) else c for c in node if not (isinstance(c, list) and c and c[0] == "uuid")]
    found = [bare(c) for c in symbol if isinstance(c, list) and c[0] in DRAWING]
    return sorted((["symbol", c[1].rsplit("_", 2)[1:], *c[2:]] if c[0] == "symbol" else c for c in found), key=str)


def pins(symbol):
    """{number: (x, y, name, type, unit)}"""
    out = {}
    for unit in kicad.find_all(symbol, "symbol")[1:]:
        for pin in kicad.find_all(unit, "pin"):
            at, name, number = (next(c for c in pin if isinstance(c, list) and c[0] == k) for k in ("at", "name", "number"))
            out[number[1]] = (round(float(at[1]), 3), round(float(at[2]), 3), name[1], pin[1], max(1, int(unit[1].rsplit("_", 2)[1])))
    return out


def span(text, start):
    """The end of the parenthesis that opens at `start`."""
    depth, i, quoted = 0, start, False
    while True:
        c = text[i]
        if quoted:
            i += c == "\\"
            quoted = c != '"'
        elif c == '"':
            quoted = True
        else:
            depth += (c == "(") - (c == ")")
            if not depth:
                return i + 1
        i += 1


def update(path, lib, write=False):
    """[(symbol, "same" | "differs" | "drawn" | "refused: why" | "not in the library")] of one sheet; a rename or new type adds "(pin 1 renamed EN -> STBY)", "(pin 28 type bidirectional -> output)"."""
    text, found = path.read_text(encoding="utf-8"), []
    tree = kicad.parse(text)
    for old in next((c for c in tree if isinstance(c, list) and c[0] == "lib_symbols"), [""])[1:]:
        nickname, _, name = old[1].rpartition(":")
        part, new = lib.get(name, ("", None)) if nickname.startswith("AgentEDA") else ("", None)
        if new is None:
            found.append((old[1], "not in the library"))
            continue
        if drawing(old) == drawing(new):
            found.append((old[1], "same"))
            continue
        was, now = pins(old), pins(new)
        def fixed(p):
            return {k: (x, y, unit) for k, (x, y, _, _, unit) in p.items()}
        if fixed(was) != fixed(now):
            moved = sorted(k for k in was.keys() | now.keys() if fixed(was).get(k) != fixed(now).get(k))
            found.append((old[1], f"refused: pin {', '.join(moved)} differs from the sheet's in place or unit"))
            continue
        renamed = "; ".join([f"pin {k} renamed {was[k][2]} -> {now[k][2]}" for k in sorted(was) if was[k][2] != now[k][2]]
                            + [f"pin {k} type {was[k][3]} -> {now[k][3]}" for k in sorted(was) if was[k][3] != now[k][3]])
        found.append((old[1], ("drawn" if write else "differs") + (f" ({renamed})" if renamed else "")))
        if write:
            keep = [c for c in old if not (isinstance(c, list) and c[0] in DRAWING)]
            heads = [c for c in new if isinstance(c, list) and c[0] in DRAWING[1:]]
            units = [["symbol", kicad.Q(f"{name}_{'_'.join(c[1].rsplit('_', 2)[1:])}"), *c[2:]] for c in new if isinstance(c, list) and c[0] == "symbol"]
            tail = [c for c in keep if isinstance(c, list) and c[0] == "embedded_fonts"]
            node = keep[:2] + heads + [c for c in keep[2:] if c not in tail] + units + tail
            start = text.index(f'(symbol "{old[1]}"', text.index("(lib_symbols"))
            text = text[:start] + kicad.dump(node, 2).lstrip() + text[span(text, start):]
    if write and any(state.startswith("drawn") for _, state in found):
        path.write_text(text, encoding="utf-8")
    return found


def sheet(name):
    path = Path(name)
    return path if path.suffix == ".kicad_sch" else ROOT / "blocks" / name / f"{name}.kicad_sch"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    write = "--write" in args
    names = [a for a in args if a != "--write"]
    if not names or any(a.startswith("-") for a in names):
        print(__doc__)
        return 2
    lib, bad, count = library(), 0, {}
    for name in names:
        for symbol, state in update(sheet(name), lib, write):
            key = state.split(":")[0].split(" (")[0]
            count[key] = count.get(key, 0) + 1
            bad += state.startswith(("differs", "refused"))
            if state != "same":
                print(f"{sheet(name).name} | {symbol} | {state}")
    print(f"{'DIFF' if bad else 'PASS'}: " + ", ".join(f"{v} {k}" for k, v in sorted(count.items())))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
