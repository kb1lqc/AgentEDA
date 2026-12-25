"""eda.step reads model sizes from STEP text alone; the numbers here came from OpenCASCADE on the same files."""

import shutil
from pathlib import Path

import pytest

from eda import step
from eda.part import ROOT, find, read_toml

# (lowest corner, highest corner) in mm of the model as it stands in the file
GOLDEN = {
    "ISC035N10NM5LF2": ((-3.11, -2.705, 0), (3.11, 2.705, 1.01)),
    "GCM155": ((-0.521, -0.279, 0), (0.521, 0.279, 0.559)),
    "GCM32E": ((-1.676, -1.321, 0), (1.676, 1.321, 2.642)),
    "ERJ-8ENF": ((-1.6, -0.8, 0), (1.6, 0.8, 0.711)),
    "VNF1248F": ((-2.578, -2.578, 0), (2.578, 2.578, 1.654)),
    "INA229AIDGS": ((-1.5, -0.69, -2.463), (1.5, 0.41, 2.463)),
    "INA241DGK": ((-2.451, -1.499, 0), (2.451, 1.499, 1.1)),
    "TPS48000QDGXQ1": ((-2.45, -2.55, 0), (2.45, 2.55, 1.048)),
}


@pytest.mark.parametrize("value", GOLDEN)
def test_size_matches_a_cad_kernel(value):
    folder = find(value)[0]
    lo, hi = step.bbox(step.Step((folder / f"{value}.step").read_text(errors="replace")).points())
    assert lo == pytest.approx(GOLDEN[value][0], abs=0.002) and hi == pytest.approx(GOLDEN[value][1], abs=0.002)


def broken(tmp_path, value, file, old, new):
    folder = tmp_path / value
    shutil.copytree(find(value)[0], folder)
    text = (folder / file).read_text()
    assert old in text
    (folder / file).write_text(text.replace(old, new))
    return folder


def test_a_model_too_tall_for_the_datasheet_is_a_diff(tmp_path):
    state, _, why = step.check(broken(tmp_path, "ERJ-2RKF", "ERJ-2RKF.kicad_mod", "(scale (xyz 1 1 1))", "(scale (xyz 1 1 2))"))
    assert state == "DIFF" and any("height" in w for w in why)


def test_a_model_on_its_edge_is_a_diff_with_the_turn_that_lays_it_flat(tmp_path):
    state, _, why = step.check(broken(tmp_path, "INA229AIDGS", "INA229AIDGS.kicad_mod", "(rotate (xyz 270 0 90))",
                                      "(rotate (xyz 0 0 0))"))
    assert state == "DIFF" and "rotate (xyz 90 0 90)" in " ".join(why)


def test_stakes_through_the_board_need_their_datasheet_length(tmp_path):
    state, _, why = step.check(find("USB4105-GF-A")[0])
    assert state == "OK", why
    folder = broken(tmp_path, "USB4105-GF-A", "component.toml", 'below_board = "stake_below"\n', "")
    state, _, why = step.check(folder)
    assert state == "DIFF" and "not on the board" in " ".join(why)


def test_stakes_of_another_length_are_a_diff(tmp_path):
    folder = broken(tmp_path, "USB4105-GF-A", "USB4105-GF-A.kicad_mod", "(xyz 0 0 0)", "(xyz 0 0 0.5)")
    state, _, why = step.check(folder)
    assert state == "DIFF" and "datasheet" in " ".join(why)


def test_no_model_is_unchecked(tmp_path):
    folder = find("BSC040N10NS5")[0]
    assert step.check(folder)[0] == "UNCHECKED"


def test_the_whole_library_reads(capsys):
    step.main([])
    out = capsys.readouterr().out
    assert len([ln for ln in out.splitlines() if " | " in ln]) >= len(list(Path(ROOT / "parts").glob("*/*/component.toml")))
    assert read_toml(find("GCM188")[0] / "component.toml")["part"]["step"] == "GCM188.step"


def test_fit_scales_a_block_model_and_refuses_others(tmp_path, monkeypatch):
    folder = tmp_path / "ERJ-2RKF"
    shutil.copytree(find("ERJ-2RKF")[0], folder)
    monkeypatch.setattr(step, "find", lambda v: (folder, None))
    file = folder / "ERJ-2RKF.step"
    raw = file.read_bytes()
    toml = folder / "component.toml"
    toml.write_text(toml.read_text().replace("typ        = 0.35", "typ        = 0.70"))
    was, now = step.fit("ERJ-2RKF")
    assert (round(was, 3), now) == (0.35, 0.70)
    assert file.read_bytes().count(b"\r\n") == raw.count(b"\r\n")
    assert step.bbox(step.Step(file.read_text()).points())[1][2] == pytest.approx(0.70, abs=1e-4)
    file.write_text(file.read_text() + "#9999=CYLINDRICAL_SURFACE('',#1,1.0);")
    with pytest.raises(ValueError, match="flat faces"):
        step.fit("ERJ-2RKF")


def test_draw_makes_closed_solids_at_the_datasheet_size_and_never_replaces_another_file(tmp_path, monkeypatch):
    value = "CKG57NX7R2A106M500JJ"
    folder = tmp_path / value
    shutil.copytree(find(value)[0], folder)
    monkeypatch.setattr(step, "find", lambda v: (folder, None))
    file = folder / f"{value}.step"
    committed = file.read_text()
    assert step.draw(value) == (file, (6.0, 5.0, 5.5))
    text = file.read_text()
    assert text == committed  # the library holds exactly what the script draws
    (x0, y0, z0), (x1, y1, z1) = step.bbox(step.Step(text).points())
    assert (x1 - x0, y1 - y0, z0, z1) == pytest.approx((6.0, 5.0, 0.0, 5.5), abs=1e-6)
    assert text.count("MANIFOLD_SOLID_BREP") == 8
    curves = step.re.findall(r"#(\d+)=EDGE_CURVE", text)
    used = step.re.findall(r"ORIENTED_EDGE\('',\*,\*,#(\d+),\.([TF])\.\)", text)
    assert sorted(used) == sorted((c, way) for c in curves for way in "TF")  # each edge once each way: no gap, no flipped face
    file.write_text("ISO-10303-21; a maker's model")
    with pytest.raises(ValueError, match="not a model this script drew"):
        step.draw(value)
    toml = folder / "component.toml"
    toml.write_text(toml.read_text().replace('draw = "stacked_frame"', 'draw = "box"'))
    with pytest.raises(ValueError, match="name one of stacked_frame"):
        step.draw(value)
