"""Package outlines read by script, and the 3D model a new part gets from them without a reader."""

import shutil
import sys
import tomllib
from pathlib import Path

import pytest

from eda import intake, step, step_shapes
from eda.extract import outline
from eda.part import ROOT, find, part_dirs, read_toml

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import phase3b_pdf as fx  # noqa: E402

FILLER = [(40, 640 + 12 * i, 8, "This paragraph makes the page long enough to count as a page with a text layer, like any datasheet page.") for i in range(3)]
# where a Texas Instruments outline prints its numbers: (x, y, size, text)
DRAWING = [(400, 40, 10, "PACKAGE OUTLINE"), (60, 60, 10, "DGK0008A"), (380, 60, 10, "VSSOP - 1.1 mm max height"),
           (212, 160, 8, "5.05"), (231, 164, 8, "TYP"), (212, 169, 8, "4.75"), (93, 260, 8, "3.1"), (93, 269, 8, "2.9"), (88, 278, 8, "NOTE 3"),
           (223, 342, 8, "3.1"), (223, 351, 8, "2.9"), (218, 360, 8, "NOTE 4"), (366, 260, 8, "6X"), (380, 260, 8, "0.65"),
           (366, 330, 8, "8X"), (380, 326, 8, "0.38"), (380, 335, 8, "0.25"), (372, 346, 8, "0.13"), (394, 346, 8, "C A B"),
           (350, 420, 8, "0.23"), (350, 429, 8, "0.13"), (520, 420, 8, "1.1 MAX"), (418, 577, 8, "0.7"), (418, 586, 8, "0.4"),
           (510, 577, 8, "0.15"), (510, 586, 8, "0.05"), (40, 620, 8, "NOTES:")]


def table_page(package="LQFP48", inches=True):
    rows = [("A", "", "", "1.60"), ("A1", "0.05", "", "0.15"), ("b", "0.17", "0.22", "0.27"), ("c", "0.09", "", "0.20"), ("D", "", "9.00", ""),
            ("D1", "", "7.00", ""), ("E", "", "9.00", ""), ("E1", "", "7.00", ""), ("L", "0.45", "0.60", "0.75")]
    out = [(200, 60, 9, f"Table 9. {package} - Mechanical data"), (250, 80, 8, "millimeters")]
    for x0 in (200, 380) if inches else (200,):
        out += [(x0 + 60 * i, 95, 8, h) for i, h in enumerate(("Min", "Typ", "Max"))]
    for i, (name, *vals) in enumerate(rows):
        out += [(140, 115 + 15 * i, 8, name)]
        out += [(200 + 60 * k, 115 + 15 * i, 8, v or "-") for k, v in enumerate(vals)]
        if inches:
            out += [(380 + 60 * k, 115 + 15 * i, 8, "0.0" + v.replace(".", "") if v else "-") for k, v in enumerate(vals)]
    return out


def pdf(tmp_path, *pages):
    f = tmp_path / "x.pdf"
    f.write_bytes(fx.build_pdf([[*p, *FILLER, fx.footer(n)] for n, p in enumerate(pages, 1)]))
    return str(f)


def two_rows(n=8, reach=2.2, pitch=0.65):
    side = lambda k: (k - (n / 2 - 1) / 2) * pitch  # noqa: E731
    return {str(k + 1): [(-reach if k < n // 2 else reach, -side(k % (n // 2)), 1.4, 0.45)] for k in range(n)}


def four_rows(per=12, reach=4.25, pitch=0.5):
    at = [(k - (per - 1) / 2) * pitch for k in range(per)]
    out = [(-reach, -v, 1.5, 0.3) for v in at] + [(v, -reach, 0.3, 1.5) for v in at] + [(reach, v, 1.5, 0.3) for v in at] + [(-v, reach, 0.3, 1.5) for v in at]
    return {str(i + 1): [p] for i, p in enumerate(out)}


def values(rows):
    return {k: tuple(r.get(c) for c in ("min", "typ", "max")) for k, r in rows.items()}


def test_a_drawing_gives_each_size_its_meaning(tmp_path):
    data = {"part": {"package": "VSSOP-8 (DGK0008A)"}}
    rows, _, why = outline.read(data, pdf(tmp_path, DRAWING), "gullwing", two_rows())
    assert not why and values(rows) == {
        "height": (None, None, 1.1), "lead_span": (4.75, None, 5.05), "body_l": (2.9, None, 3.1), "body_w": (2.9, None, 3.1),
        "lead_w": (0.25, None, 0.38), "foot_l": (0.4, None, 0.7), "lead_t": (0.13, None, 0.23), "stand_off": (0.05, None, 0.15)}
    assert all(r["origin"] == "script" and "reviewed" not in r and "DGK0008A" in r["cite"] for r in rows.values())


def test_two_candidates_are_left_out(tmp_path):
    more = [*DRAWING, (300, 480, 8, "0.8"), (300, 489, 8, "0.5")]
    rows, _, _ = outline.read({"part": {"package": "VSSOP-8 (DGK0008A)"}}, pdf(tmp_path, more), "gullwing", two_rows())
    assert "foot_l" not in rows and "lead_span" in rows


def test_the_height_must_equal_the_one_in_the_title(tmp_path):
    page = [(x, y, s, t.replace("1.1 mm", "1.2 mm")) for x, y, s, t in DRAWING]
    rows, _, _ = outline.read({"part": {"package": "VSSOP-8 (DGK0008A)"}}, pdf(tmp_path, page), "gullwing", two_rows())
    assert "height" not in rows


def test_a_letter_table_is_read_in_millimetres(tmp_path):
    rows, _, why = outline.read({"part": {"package": "LQFP48 (7 x 7 mm)"}}, pdf(tmp_path, table_page()), "gullwing", four_rows())
    assert not why and values(rows) == {
        "height": (None, None, 1.6), "stand_off": (0.05, None, 0.15), "lead_w": (0.17, 0.22, 0.27), "lead_t": (0.09, None, 0.2),
        "span_l": (None, 9.0, None), "lead_span": (None, 9.0, None), "body_l": (None, 7.0, None), "body_w": (None, 7.0, None), "foot_l": (0.45, 0.6, 0.75)}


def test_another_package_is_a_question_never_a_row(tmp_path):
    f = pdf(tmp_path, table_page("LQFP100"))
    rows, _, why = outline.read({"part": {"package": "UFBGA144"}}, f, "gullwing", four_rows())
    assert not rows and "which outline is this package?" in why[0]
    rows, _, why = outline.read({"part": {"package": "LQFP100"}}, f, "gullwing", four_rows(reach=8))
    assert not rows and "does not fit a footprint" in why[0]


HELD = {"lead_span": ("lead_span", "mech_e"), "body_l": ("body_l", "mech_d1"), "height": ("height", "mech_a"), "lead_w": ("lead_w", "mech_b"),
        "foot_l": ("mech_l",), "ep_w": ("ep_w",), "ep_l": ("ep_l",), "lead_l": ("lead_l",)}


@pytest.mark.parametrize("value", ["INA821IDGK", "LM5164", "TCAN3404DQ1", "THVD1452D", "XTR111AIDGQ", "TPS48000QDGXQ1", "VNF1248F", "STM32H723ZET6"])
def test_a_real_sheet_gives_the_rows_a_reader_found(value):
    folder = find(value)[0]
    data = read_toml(folder / "component.toml")
    f = ROOT / data["part"]["datasheet_file"]
    if not f.is_file():
        pytest.skip("datasheet not on this machine")
    rows, _, _ = outline.read(data, str(f), step_shapes.pick(data["part"]["category"], data["part"]["package"]), outline.pads_of(folder, data))
    pairs = [(rows[k], data["param"][h]) for k, held in HELD.items() for h in held if k in rows and h in data["param"]]
    assert len(pairs) >= 2 and all(a.get(c) == b.get(c) for a, b in pairs for c in ("min", "typ", "max"))


@pytest.fixture
def part(tmp_path, monkeypatch):
    (tmp_path / "docs/datasheets").mkdir(parents=True)
    pdf(tmp_path / "docs/datasheets", DRAWING)
    folder = tmp_path / "parts/Acme/X1"
    folder.mkdir(parents=True)
    shutil.copy(find("INA821IDGK")[0] / "INA821IDGK.kicad_mod", folder / "X1.kicad_mod")
    (folder / "component.toml").write_text('[part]\nvalue = "X1"\nmanufacturer = "Acme"\ncategory = "amplifier"\npackage = "VSSOP-8 (DGK0008A)"\n'
                                           'step = "none"  # none came\nkicad_footprint = "X1.kicad_mod"\ndatasheet_file = "docs/datasheets/x.pdf"\n')
    monkeypatch.setattr(intake, "find", lambda v: (folder,))
    return folder


def test_import_draws_the_missing_model_by_itself(part, tmp_path):
    lines, ask = intake.fill("X1", dry=True, root=tmp_path)
    assert any("would draw X1.step (gullwing)" in ln for ln in lines) and not (part / "X1.step").exists()
    lines, ask = intake.fill("X1", root=tmp_path)
    assert any(ln.startswith("step | OK | drew X1.step (gullwing)") for ln in lines) and not [q for q in ask if q["about"] == "step"]
    text = (part / "component.toml").read_text()
    data = tomllib.loads(text)
    assert data["part"]["step"] == "X1.step" and data["model"] == {"length": "lead_span", "width": "body_l", "draw": "gullwing"}
    assert "reviewed" not in text and step.check(part)[0] == "OK"
    made = (part / "X1.step").read_text()
    intake.fill("X1", root=tmp_path)
    assert (part / "component.toml").read_text() == text and (part / "X1.step").read_text() == made
    (part / "component.toml").write_text(text.replace("max        = 1.1", "max        = 1.0"))   # a corrected row: the old drawing is out of date
    assert (part / "component.toml").read_text() != text
    state, _, why = step.check(part)
    assert state == "DIFF" and "draw it again" in why[0]


def test_what_is_missing_is_one_question(part, tmp_path):
    page = [w for w in DRAWING if w[3] not in ("0.38", "0.25")]
    pdf(tmp_path / "docs/datasheets", page)
    _, ask = intake.fill("X1", root=tmp_path)
    mine = [q for q in ask if q["about"] == "step"]
    assert len(mine) == 1 and mine[0]["why"].startswith("drawing it as gullwing (eda/step_shapes.py) still needs the rows lead_w")
    assert tomllib.loads((part / "component.toml").read_text())["part"]["step"] == "none"


def test_a_makers_model_stays_and_gets_its_size_rows(part, tmp_path):
    shutil.copy(find("INA821IDGK")[0] / "INA821IDGK.step", part / "X1.step")
    toml = part / "component.toml"
    toml.write_text(toml.read_text().replace('"none"', '"X1.step"'))
    was = (part / "X1.step").read_bytes()
    lines, _ = intake.fill("X1", root=tmp_path)
    assert "step | OK | ok" in lines and (part / "X1.step").read_bytes() == was
    assert "draw" not in read_toml(toml)["model"]


def test_a_package_without_a_shape_is_a_question(part, tmp_path):
    toml = part / "component.toml"
    toml.write_text(toml.read_text().replace('"amplifier"', '"connector"').replace("VSSOP-8 (DGK0008A)", "USB jack"))
    _, ask = intake.fill("X1", root=tmp_path)
    assert [q["why"] for q in ask if q["about"] == "step"][0].startswith("no shape in eda/step_shapes.py fits")


def test_every_drawn_part_asks_only_for_the_rows_its_shape_names():
    for d in part_dirs():
        data = read_toml(d / "component.toml")
        shape = (data.get("model") or {}).get("draw")
        if shape in step_shapes.NEEDS:
            names = data["model"]
            assert all(names.get(k, k) in data["param"] for k in step_shapes.needs(shape, outline.pads_of(d, data))), d.name
    assert set(step_shapes.NEEDS) <= set(step_shapes.SHAPES) and {s for s, *_ in step_shapes.KINDS} <= set(step_shapes.NEEDS)


@pytest.mark.parametrize("category, package, shape", [
    ("resistor_thick_film", "0603 (1608 metric)", "chip_resistor"), ("capacitor_mlcc", "1608M (0603)", "chip_capacitor"),
    ("tvs_diode", "DO-214AA (SMB J-Bend)", "j_bend"), ("mosfet", "PG-TDSON-8-59", "tdson8_fused"), ("mosfet", "PG-TDSON-8 (SuperSO8)", "tdson8"), ("regulator", "WQFN-20", "qfn"),
    ("amplifier", "SOT-23-5", "gullwing"), ("microcontroller", "LQFP144", "gullwing"), ("regulator", "SOT-223", None), ("connector_usb_c", "USB4105", "usb_c_receptacle"), ("connector_banana", "S16N-PC, right angle through-hole", "banana_socket")])
def test_shape_of_a_package(category, package, shape):
    assert step_shapes.pick(category, package) == shape
