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
    moved["param"]["land_fap_pos"]["typ"] = 2.6
    (tmp_path / "component.toml").write_text("")
    moved["part"]["kicad_footprint"] = fp.name
    state, findings = kicad.land_check(tmp_path, moved)
    assert state == kicad.DIFF and findings == ["fap_pos (land_fap_pos): datasheet 2.6 +/- 0.01, footprint 2.52"]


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
    assert {round(r["typ"], 2) for k, r in data["param"].items() if k.startswith("land_") and k != "land_fap_ep_gap"} <= shown
