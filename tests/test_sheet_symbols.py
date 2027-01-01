"""eda.sheet_symbols: the library's drawings in a sheet, with its wires and fields left alone."""

import re

from eda import kicad, sheet_symbols
from eda.part import ROOT

SHEET = ROOT / "blocks/STM32H723Core/STM32H723Core.kicad_sch"


def outside(text):
    start = text.index("(lib_symbols")
    return text[:start], text[sheet_symbols.span(text, start):]


def test_the_blocks_hold_the_librarys_drawings(tmp_path):
    kicad.build(tmp_path / "kicad")
    lib = sheet_symbols.library(tmp_path / "kicad")
    states = {f"{p.stem}: {name}": state for p in sorted((ROOT / "blocks").glob("*/*.kicad_sch")) for name, state in sheet_symbols.update(p, lib)}
    assert states and set(states.values()) == {"same"}, states


def test_a_foreign_drawing_is_replaced_and_nothing_else(tmp_path):
    text = SHEET.read_text(encoding="utf-8")
    old = re.search(r"\(circle\s+\(center [^)]*\)\s+\(radius [\d.]+\)", text).group(0)
    file = tmp_path / "a.kicad_sch"
    file.write_text(text.replace(old, re.sub(r"radius [\d.]+", "radius 9", old)), encoding="utf-8")
    lib = sheet_symbols.library()
    assert [n for n, s in sheet_symbols.update(file, lib) if s == "differs"] == ["AgentEDA_Misc:PTS810SJK250SMTRLFS"]
    sheet_symbols.update(file, lib, write=True)
    assert file.read_text(encoding="utf-8") == text


def test_a_symbol_whose_pins_or_units_moved_is_refused(tmp_path):
    lib = sheet_symbols.library()
    part, symbol = lib["STM32H723ZET6"]
    flat = kicad.parse(kicad.dump(symbol).replace("STM32H723ZET6_2_1", "STM32H723ZET6_1_1"))
    states = dict(sheet_symbols.update(SHEET, {**lib, "STM32H723ZET6": (part, flat)}))
    assert states["AgentEDA_ICs:STM32H723ZET6"].startswith("refused")


def test_a_pin_that_only_takes_a_new_name_is_drawn_and_named(tmp_path):
    lib = sheet_symbols.library()
    part, symbol = lib["STM32H723ZET6"]
    old = next(p[2] for p in sheet_symbols.pins(symbol).values() if p[2] != "~")
    text = kicad.dump(symbol)
    renamed = kicad.parse(text.replace(f'(name "{old}"', '(name "RENAMED"', 1))
    file = tmp_path / "a.kicad_sch"
    file.write_text(SHEET.read_text(encoding="utf-8"), encoding="utf-8")
    states = dict(sheet_symbols.update(file, {**lib, "STM32H723ZET6": (part, renamed)}, write=True))
    assert states["AgentEDA_ICs:STM32H723ZET6"].startswith("drawn (pin ")
    assert "renamed" in states["AgentEDA_ICs:STM32H723ZET6"]
    assert outside(file.read_text(encoding="utf-8")) == outside(SHEET.read_text(encoding="utf-8"))
    assert '(name "RENAMED"' in file.read_text(encoding="utf-8")


def test_a_pin_that_only_takes_a_new_type_is_drawn_and_named(tmp_path):
    lib = sheet_symbols.library()
    part, symbol = lib["STM32H723ZET6"]
    retyped = kicad.parse(kicad.dump(symbol).replace("(pin bidirectional", "(pin output", 1))
    file = tmp_path / "a.kicad_sch"
    file.write_text(SHEET.read_text(encoding="utf-8"), encoding="utf-8")
    states = dict(sheet_symbols.update(file, {**lib, "STM32H723ZET6": (part, retyped)}, write=True))
    assert " type bidirectional -> output)" in states["AgentEDA_ICs:STM32H723ZET6"]
    assert outside(file.read_text(encoding="utf-8")) == outside(SHEET.read_text(encoding="utf-8"))
