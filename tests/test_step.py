"""eda.step reads model sizes from STEP text alone; the numbers here came from OpenCASCADE on the same files."""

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


def test_a_model_too_tall_for_the_datasheet_is_a_diff():
    state, _, why = step.check(find("ERJ-2RKF")[0])
    assert state == "DIFF" and any("height" in w for w in why)


def test_a_model_on_its_edge_is_a_diff_with_the_turn_that_lays_it_flat():
    state, _, why = step.check(find("INA229AIDGS")[0])
    assert state == "DIFF" and "rotate (xyz 90 0 90)" in " ".join(why)


def test_no_model_is_unchecked(tmp_path):
    folder = find("BSC040N10NS5")[0]
    assert step.check(folder)[0] == "UNCHECKED"


def test_the_whole_library_reads(capsys):
    step.main([])
    out = capsys.readouterr().out
    assert len([ln for ln in out.splitlines() if " | " in ln]) >= len(list(Path(ROOT / "parts").glob("*/*/component.toml")))
    assert read_toml(find("GCM188")[0] / "component.toml")["part"]["step"] == "GCM188.step"
