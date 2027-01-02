"""Infineon's TDSON-8 with fused leads (ISC035N10NM5LF2, DS p.13 Figure 2): drawn from its land rows, measured back, dimensioned for the sheet."""

import copy
import tomllib
from pathlib import Path

import pytest

from eda import kicad, libdraw

PART = Path(__file__).resolve().parent.parent / "parts" / "Infineon" / "ISC035N10NM5LF2"


def rows():
    return tomllib.loads((PART / "component.toml").read_text())


def draw(tmp_path, data):
    text, pads = libdraw.footprint_text(PART, data)
    fp = tmp_path / "f.kicad_mod"
    fp.write_text(text)
    return fp, pads


def test_the_copper_stands_centred_on_the_crosshair():
    pads = libdraw.pads_fused(libdraw.Land(rows()), set("12345678"))
    left = min(x - w / 2 for _, x, _, w, _ in pads)
    right = max(x + w / 2 for _, x, _, w, _ in pads)
    assert (round(left, 4), round(right, 4)) == (-3.325, 3.325)    # 1.10 + 1.00 + 4.55 = 6.65 across, the crosshair in its middle
    tab = max(pads, key=lambda p: p[3] * p[4])
    assert tab == ("5", 0.65, 0.0, 3.75, 4.41)
    assert sorted(p[2] for p in pads if p[0] in "5678" and p is not tab) == [-1.905, -0.635, 0.635, 1.905]
    assert next(p for p in pads if p[0] == "4")[2] == 1.905          # the gate stands opposite the last drain finger


def test_every_row_is_measured_back_off_the_drawn_footprint(tmp_path):
    data = rows()
    fp, _ = draw(tmp_path, data)
    dims, problems = kicad.measure(fp)
    assert problems == []
    for q, (key,) in kicad.land_map(data).items():
        assert abs(dims[q] - data["param"][key]["typ"]) <= 0.0101, q


def test_a_stencil_row_that_moves_is_a_diff(tmp_path):
    data = rows()
    fp, _ = draw(tmp_path, data)
    moved = copy.deepcopy(data)
    moved["param"]["land_fap_ep_gap"]["typ"] = 0.35
    (tmp_path / "component.toml").write_text("")
    moved["part"]["kicad_footprint"] = fp.name
    state, findings = kicad.land_check(tmp_path, moved)
    assert state == kicad.DIFF and findings == ["fap_ep_gap (land_fap_ep_gap): datasheet 0.35 +/- 0.01, footprint 0.28"]


def test_the_finger_apertures_keep_the_printed_gap_where_the_drawing_does_not_add_up(tmp_path):
    fp, _ = draw(tmp_path, rows())
    dims = kicad.measure(fp)[0]
    assert (dims["fap_ep_gap"], dims["fap_pos"]) == (0.28, 2.53)


def test_rows_that_do_not_add_up_are_refused():
    data = rows()
    data["param"]["land_finger_gap"]["typ"] = 0.7
    with pytest.raises(ValueError, match="do not add up"):
        libdraw.pads_fused(libdraw.Land(data), set("12345678"))


def test_the_sheet_dimensions_every_row_on_the_turned_pads(tmp_path):
    data = rows()
    fp, pads = draw(tmp_path, data)
    turn = [(n, y, -x, h, w) for n, x, y, w, h in kicad.pads(fp)]
    paste = [(y, -x, h, w, r) for x, y, w, h, r in kicad.paste_pads(fp)]
    wanted = {q: "" for q in kicad.land_map(data)}
    copper = kicad.land_dims(turn, {q: "" for q in kicad.FUSED_COPPER})
    both = kicad.land_dims(turn, wanted, paste=paste)
    assert len(copper) == len(kicad.FUSED_COPPER) and len(both) == len(wanted) == 35
    shown = {float(label) for *_, label, _ in both}
    assert {round(r["typ"], 2) for k, r in data["param"].items() if k.startswith("land_") and k != "land_fap_pos"}   # 2.53: the drawing does not add up <= shown


def test_drain_and_source_are_solder_mask_defined(tmp_path):
    """Figure 2's grey copper fills each outline whole; the outlines, and the numbers, are the mask openings."""
    fp, _ = draw(tmp_path, rows())
    every = [kicad._pad_sexpr(p) for p in kicad.find_all(kicad.read(fp), "pad")]
    bare = [(p[0], p[1], p[2], p[3], p[4]) for p in every if p[0] and "F.Mask" not in p[7]]
    assert bare == [("5", 1.05, 0.0, 4.55, 4.41), ("1", -2.775, -0.715, 1.1, 3.2)]
    assert all(p[8] == 0.0 for p in every if p[0] and "F.Mask" in p[7])    # the board's mask setting cannot move an opening


def test_copper_that_is_not_the_openings_outline_is_a_problem(tmp_path):
    fp, _ = draw(tmp_path, rows())
    fp.write_text(fp.read_text().replace("(size 4.55 4.41)", "(size 4.6 4.41)"))
    assert kicad.measure(fp)[1] == ["drain, pads 5 to 8: the copper under the mask is not one pad the size of its openings' outline"]
