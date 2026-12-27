"""eda.libdraw: symbols and footprints drawn from a part's own rows, and the pins eda.extract.pins reads for a new part."""

import math
import shutil
import sys
import tomllib
from pathlib import Path

import pytest

from eda import intake, kicad, libdraw, newpart
from eda.extract import pins
from eda.part import ROOT, find, part_dirs, read_toml

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import phase3b_pdf as fx  # noqa: E402


def drawn(kind):
    out = []
    for d in part_dirs():
        info = read_toml(d / "component.toml")["part"]
        if libdraw.drew(d / info[f"kicad_{kind}"]):
            out.append(d.name)
    return out


@pytest.mark.parametrize("kind", ["symbol", "footprint"])
def test_every_drawn_file_is_what_its_rows_give(kind):
    names, off = drawn(kind), []
    for name in names:
        folder = find(name)[0]
        data = read_toml(folder / "component.toml")
        if kind == "footprint" and not (data.get("land") or data["part"]["category"] == "tvs_diode"):
            continue                                       # a connector drawn before eda.libdraw
        off += [f"{name}: {ln}" for ln in libdraw.draw(kind, name, dry=True)]
        if kind == "footprint" and libdraw.footprint_text(folder, data)[0] != (folder / data["part"]["kicad_footprint"]).read_text(encoding="utf-8"):
            off.append(f"{name}: body outline, silkscreen or courtyard is not what the rows give; draw it again")
    assert len(names) >= 30 and not off


@pytest.mark.parametrize("value", ["INA229AIDGS", "BSC040N10NS5", "ISC750P10LM", "WSK2512", "SMBJ40A", "GCM188", "STM32H723ZET6", "THVD1452D"])
def test_a_first_symbol_places_every_pin_once_on_the_grid(value, tmp_path):
    folder = find(value)[0]
    data = read_toml(folder / "component.toml")
    places = libdraw.place(data)
    shown = [(x, y) for _, x, y, _, _, hidden in places if not hidden]
    assert len(set(shown)) == len(shown) and all(abs(v / 2.54 - round(v / 2.54)) < 1e-6 for at in shown for v in at)
    f = tmp_path / "a.kicad_sym"
    f.write_text(libdraw.symbol_text(folder, data, places))
    assert sorted(kicad.symbol_pins(f)) == sorted((str(p["number"]), p["name"], p["type"]) for p in data["pin"])


def test_a_p_channel_source_is_up_and_supplies_stand_left():
    at = {n: (x, y) for n, x, y, *_ in libdraw.place(read_toml(find("ISC750P10LM")[0] / "component.toml"))}
    assert at["1"][1] > 0 > at["5"][1]
    at = {n: (x, y) for n, x, y, *_ in libdraw.place(read_toml(find("INA229AIDGS")[0] / "component.toml"))}
    assert at["6"][0] < 0 and at["7"][0] < 0 and at["4"][0] > 0 and at["6"][1] > at["7"][1]


def test_a_missing_row_is_refused_not_copied():
    folder = find("GCM188")[0]
    data = read_toml(folder / "component.toml")
    data["land"].pop("pad_gap")
    with pytest.raises(ValueError):
        libdraw.draw("footprint", "GCM188", dry=True, folder=folder, data=data)


@pytest.mark.parametrize("package, count", [("VSSOP-10 (DGS0010A)", 10), ("8-pin SOIC", 8), ("QFN32L Epad", 32), ("LQFP144", 144), ("USON-10 (DQA), 2.5 x 1.0 mm", 10),
                                            ("SO PowerPAD-8 (DDA0008B)", 8), ("DO-214AA (SMB)", None), ("SOT23-4", 4), ("SOT-23-5", 5),
                                            ("SOT-23", None), ("SC-70-6", 6)])
def test_pin_count_of_a_package_name(package, count):
    assert pins.pin_count(package) == count


@pytest.mark.parametrize("name, column, text, want", [
    ("GND", "G", "Ground.", ("power_in", True)), ("N.C", "-", "No connect.", ("no_connect", True)),
    ("FLT", "O", "Open drain fault output.", ("open_collector", True)), ("MOSI", "", "SPI digital data input.", ("input", True)),
    ("+IN", "O", "Positive (noninverting) input", ("output", False)), ("CS", "", "SPI chip select (Active Low).", ("passive", False))])
def test_pin_type_from_the_table(name, column, text, want):
    assert pins.kind(name, column, text) == want


def pin_page(numbers=("1", "2", "3", "4")):
    out = [(200, 60, 10, "Table 4-1. Pin Functions"), (60, 85, 9, "NAME"), (140, 85, 9, "NO."), (190, 85, 9, "TYPE"), (260, 85, 9, "DESCRIPTION")]
    rows = [("VDD", "P", "Supply of the part, bypass it with a capacitor to GND."), ("GND", "G", "Ground of the part, the reference of every input."),
            ("ENA", "I", "Enable input, the part runs when it is high."), ("VOUT", "O", "Output of the part, it drives a load to GND.")]
    for i, ((name, typ, text), num) in enumerate(zip(rows, numbers)):
        out += [(60, 110 + 24 * i, 9, name), (145, 110 + 24 * i, 9, num), (195, 110 + 24 * i, 9, typ), (260, 110 + 24 * i, 9, text)]
    return [*out, *[(40, 640 + 12 * i, 8, "(1) " * (i == 0) + "This paragraph makes the page long enough to count as a page with a text layer, like any other.") for i in range(3)], fx.footer(1)]


def start(tmp_path, monkeypatch, page, ruled=True):
    f = tmp_path / "in" / "x.pdf"
    f.parent.mkdir()
    f.write_bytes(fx.build_pdf([page], rules=[(1, 55, y, 560, 0) for y in (92, *range(119, 200, 24))] if ruled else ()))
    rc, lines = newpart.new_part("Acme", "X4", None, tmp_path, pdf=str(f))
    assert rc == 0, lines
    folder = tmp_path / "parts/Acme/X4"
    monkeypatch.setattr(intake, "find", lambda v: (folder,))
    toml = folder / "component.toml"
    text = toml.read_text()
    for k, v in (("category", "amplifier"), ("package", "SOT23-4"), ("description", "test")):
        text = text.replace(f"{k:<15} = \"\"", f"{k:<15} = \"{v}\"", 1)
    toml.write_text(text)
    assert tomllib.loads(text)["part"]["package"] == "SOT23-4"
    return folder


def test_a_datasheet_alone_gives_pins_and_symbol(tmp_path, monkeypatch):
    folder = start(tmp_path, monkeypatch, pin_page())
    lines, ask = intake.fill("X4", root=tmp_path)
    data = read_toml(folder / "component.toml")
    assert [(p["number"], p["name"], p["type"]) for p in data["pin"]] == [("1", "VDD", "power_in"), ("2", "GND", "power_in"), ("3", "ENA", "input"), ("4", "VOUT", "output")]
    assert "symbol | OK | drew it" in lines and libdraw.drew(folder / "X4.kicad_sym")
    toml = folder / "component.toml"                       # a corrected pin: the drawing follows
    toml.write_text(toml.read_text().replace('"VOUT"', '"OUT"', 1))
    lines, _ = intake.fill("X4", root=tmp_path)
    assert any(ln.startswith("symbol | OK | redrew it") for ln in lines) and "OUT" in [n for _, n, _ in kicad.symbol_pins(folder / "X4.kicad_sym")]
    assert "symbol | OK | same as the rows give" in intake.fill("X4", root=tmp_path)[0]


def test_a_table_with_a_pin_missing_gives_none(tmp_path, monkeypatch):
    folder = start(tmp_path, monkeypatch, pin_page(("1", "2", "3", "3")))
    lines, ask = intake.fill("X4", root=tmp_path)
    assert "pin" not in read_toml(folder / "component.toml") and not (folder / "X4.kicad_sym").exists()
    assert [q["why"] for q in ask if q["about"] == "pin"][0].startswith("p.1: a pin number stands in two rows")


def test_rows_that_run_together_give_none(tmp_path, monkeypatch):
    folder = start(tmp_path, monkeypatch, pin_page(), ruled=False)
    assert intake.fill("X4", root=tmp_path)[1] and "pin" not in read_toml(folder / "component.toml")


def test_a_file_from_elsewhere_is_compared_and_kept(tmp_path, monkeypatch):
    src = find("INA229AIDGS")[0]
    folder = tmp_path / "INA229AIDGS"
    shutil.copytree(src, folder)
    f = folder / "INA229AIDGS.kicad_mod"
    f.write_text(f.read_text().replace('"agenteda"', '"other"').replace("(at -2.2 -1)", "(at -2.3 -1)", 1))
    was, data = f.read_text(), read_toml(folder / "component.toml")
    assert was != (src / f.name).read_text()
    state, why, ask = intake.drawing("footprint", folder, data)
    assert (state, len(ask)) == ("DIFF", 1) and "pad" in why and f.read_text() == was


@pytest.mark.parametrize("value", ["INA229AIDGS", "TPS48000QDGXQ1", "LM5164", "TPD4E05U06DQA"])
def test_a_real_pin_table_gives_the_librarys_numbers_and_names(value):
    data = read_toml(find(value)[0] / "component.toml")
    f = ROOT / data["part"]["datasheet_file"]
    if not f.is_file():
        pytest.skip("datasheet not on this machine")
    got, _ = pins.propose(data, str(f))
    assert {(p["number"], p["name"]) for p in got} == {(str(p["number"]), p["name"]) for p in data["pin"]}


def test_corner_pads_of_a_crystal():
    data = read_toml(ROOT / "parts/Abracon/ABM8-25.000MHZ-10-D1G-T/component.toml")
    assert libdraw.layout(ROOT, data) == [("1", -1.15, 0.875, 1.3, 1.05), ("2", 1.15, 0.875, 1.3, 1.05), ("3", 1.15, -0.875, 1.3, 1.05), ("4", -1.15, -0.875, 1.3, 1.05)]


@pytest.mark.parametrize("value", ["USB4105-GF-A", "ARJM11A1-009-AB-EW2", "S16N-PC", "ASMPR45-1X2-RK"])
def test_connector_pads_are_the_pins_and_the_holes_have_copper_round_them(value):
    from eda import connector_pads
    from eda.step import Dims
    data = read_toml(find(value)[0] / "component.toml")
    pads, (x0, y0, x1, y1), *_ = connector_pads.pick(data["part"]["category"])(Dims(data), [str(p["number"]) for p in data["pin"]])
    assert {p[0] for p in pads} - {""} == {str(p["number"]) for p in data["pin"]} and x0 < x1 and y0 < y1
    assert all(p[4] > p[6] and p[5] > p[7] for p in pads if p[1] == "thru") and all(p[4] == p[6] for p in pads if p[1] == "hole")


def test_wide_ground_pads_and_switch_pads():
    data = read_toml(find("TPD4E05U06DQA")[0] / "component.toml")
    assert {p[0]: p[4] for p in libdraw.layout(ROOT, data)} == {**{str(i): 0.2 for i in range(1, 11)}, "3": 0.4, "8": 0.4}
    data = read_toml(find("PTS810SJK250SMTRLFS")[0] / "component.toml")
    assert libdraw.layout(ROOT, data)[0] == ("1", -2.075, -1.075, 1.05, 0.65)


def test_a_push_buttons_length_runs_from_lead_to_lead():
    data = read_toml(find("PTS810SJK250SMTRLFS")[0] / "component.toml")
    assert libdraw.body_size(data) == (4.2, 3.2)


def test_a_push_button_has_the_makers_four_terminals():
    """PTS810 p.1: 1 and 2 above, 3 and 4 below on the board; 1 to 2 and 3 to 4 joined in its schematic."""
    data = read_toml(find("PTS810SJK250SMTRLFS")[0] / "component.toml")
    assert [(p[0], p[1] > 0, p[2] > 0) for p in libdraw.layout(ROOT, data)] == [("1", False, False), ("2", True, False), ("3", False, True), ("4", True, True)]
    assert [(p[0], p[1] > 0) for p in libdraw.place(data)] == [("1", False), ("2", False), ("3", True), ("4", True)]


def extent(tree, layer):
    """(x0, y0, x1, y1) of the lines, rectangles, polygons and circles of a footprint on one layer, or None."""
    pts = []
    for g in (c for c in tree if isinstance(c, list) and str(c[0]).startswith("fp_") and ["layer", layer] in [k[:2] for k in c if isinstance(k, list)]):
        at = {k: [(float(c[1]), float(c[2])) for c in kicad.find_all(g, k)] for k in ("start", "mid", "end", "xy", "center")}
        if g[0] == "fp_circle":
            (cx, cy), (ex, ey) = at["center"][0], at["end"][0]
            r = math.hypot(ex - cx, ey - cy)
            pts += [(cx - r, cy - r), (cx + r, cy + r)]
        elif g[0] != "fp_text":
            pts += at["start"] + at["mid"] + at["end"] + at["xy"]
    return pts and (min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts), max(y for _, y in pts)) or None


def test_every_footprint_has_a_courtyard_round_its_pads_and_body():
    """0.25 mm all round, 0.5 mm for a connector (libdraw.COURTYARD, CONNECTOR_ROOM), whoever drew the footprint."""
    off, count = [], 0
    for file in sorted(ROOT.glob("parts/*/*/*.kicad_mod")):
        tree, count = kicad.read(file), count + 1
        yard, body = extent(tree, "F.CrtYd"), extent(tree, "F.Fab")
        if not yard or not body:
            off.append(f"{file.stem}: no {'body outline' if yard else 'courtyard'}")
            continue
        want = libdraw.CONNECTOR_ROOM if "connector" in read_toml(file.parent / "component.toml")["part"]["category"] else libdraw.COURTYARD
        boxes = [body] + [(x - w / 2, y - h / 2, x + w / 2, y + h / 2) for _, x, y, w, h in kicad.pads(file)]
        room = min(min(b[0] - yard[0], b[1] - yard[1], yard[2] - b[2], yard[3] - b[3]) for b in boxes)
        if room < want - 1e-4:
            off.append(f"{file.stem}: {room:.3f} mm, needs {want}")
    assert count > 60 and not off, off


@pytest.mark.parametrize("value, letter, shape", [("150060RS75000", "D", "polyline"), ("ABM8-25.000MHZ-10-D1G-T", "Y", "rectangle"), ("XAL6060", "L", "arc"),
                                                  ("PTS810SJK250SMTRLFS", "SW", "circle"), ("182-009-113R531", "J", "circle"), ("FTSH-105-01-L-DV-K-P", "J", "rectangle")])
def test_a_part_has_the_symbol_of_its_kind(value, letter, shape):
    folder = find(value)[0]
    data = read_toml(folder / "component.toml")
    for places in (libdraw.old_pins(folder / f"{value}.kicad_sym"), libdraw.place(data)):
        if "dsub" in data["part"]["category"] and len({p[3] for p in places}) == 2 and any(p[3] == 180 for p in places):
            continue                                       # a D-sub without a symbol yet: its pins are placed by hand once
        text = libdraw.symbol_text(folder, data, places)
        assert f'(property "Reference" "{letter}"' in text and f"({shape}" in text


def test_a_symbol_in_units_keeps_them(tmp_path):
    folder = find("STM32H723ZET6")[0]
    file, data = folder / "STM32H723ZET6.kicad_sym", read_toml(folder / "component.toml")
    units = libdraw.old_units(file)
    assert set(units.values()) == {1, 2, 3}
    flat = tmp_path / "a.kicad_sym"
    flat.write_text(libdraw.symbol_text(folder, data, libdraw.old_pins(file)))
    assert libdraw.compare(flat, file) and libdraw.symbol_text(folder, data, libdraw.old_pins(file), units) == file.read_text()


def test_names_that_would_collide_lie_flat():
    text = (find("ASE-50.000MHZ-LR-T")[0] / "ASE-50.000MHZ-LR-T.kicad_sym").read_text()
    assert '(text "GND"' in text and "(hide yes)" in text
    assert '(text "' not in (find("LM5164")[0] / "LM5164.kicad_sym").read_text()


def test_a_jack_shows_its_transformers_and_the_capacitor_to_the_chassis():
    folder = find("ARJM11A1-009-AB-EW2")[0]
    data = read_toml(folder / "component.toml")
    text = libdraw.symbol_text(folder, data, libdraw.old_pins(folder / "ARJM11A1-009-AB-EW2.kicad_sym"))
    assert text.count("(arc") == 16 and all(f'(text "{t}"' in text for t in ("TX+", "RX-", "CHS_GND"))
    assert "(arc" not in libdraw.symbol_text(folder, data, libdraw.place(data))        # pins elsewhere: a plain box
