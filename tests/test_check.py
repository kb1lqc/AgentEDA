"""eda.check catches broken parts and passes the library."""

import re
import shutil

from eda.check import check_folder, main
from eda.part import ROOT

ERJ = ROOT / "parts" / "Panasonic" / "ERJ-3EKF"


def test_library_passes():
    assert main([]) == 0


def _copy(tmp_path, edit):
    d = tmp_path / "ERJ-3EKF"
    shutil.copytree(ERJ, d)
    toml = d / "component.toml"
    toml.write_text(edit(toml.read_text()))
    return check_folder(d)


def test_bad_cite_and_order(tmp_path):
    found = _copy(tmp_path, lambda s: s.replace('cite       = "DS', 'cite       = "datasheet', 1))
    assert any("cite" in f for f in found)


def test_malformed_mark(tmp_path):
    # replace the live part's footprint mark if it has one, else add the table
    bad = lambda s: (re.sub(r'(\[footprint\]\nreviewed = )"[^"]*"', r'\1"me today"', s) if "\n[footprint]\n" in s
                     else s + '\n[footprint]\nreviewed = "me today"\n')
    found = _copy(tmp_path, bad)
    assert any("[footprint] reviewed mark" in f for f in found)


def test_pin_type_mismatch_with_symbol(tmp_path):
    found = _copy(tmp_path, lambda s: s.replace('type     = "passive"', 'type     = "input"', 1))
    assert any("symbol" in f for f in found)


def test_category_must_name_a_library_group(tmp_path):
    for n in "abc":
        (tmp_path / n).mkdir()
    found = _copy(tmp_path / "a", lambda s: s.replace('category       = "resistor_thick_film"', 'category       = "gizmo"', 1))
    assert any("category 'gizmo' names no library group" in f for f in found)
    found = _copy(tmp_path / "b", lambda s: s.replace('category       = "resistor_thick_film"', 'category       = ""', 1))
    assert any("category ''" in f for f in found)
    assert not any("category" in f for f in _copy(tmp_path / "c", lambda s: s))


def test_land_map_entries():
    """[land] names one row or a non-empty list of rows; each must exist with an mm unit and numbers."""
    from eda.check import check_land
    params = {"a": {"unit": "mm", "min": 0.6, "max": 0.8}, "b": {"unit": "mm", "typ": 0.7}, "n": {"unit": "", "typ": 2}}
    assert check_land({"pad_gap": "a", "pad_w": ["a", "b"], "pad_count": "n", "tol": 0.01}, params) == []
    assert check_land({"pad_w": []}, params) == ["[land] pad_w: must name a row or a non-empty list of rows"]
    assert check_land({"pad_w": ["a", "x"]}, params) == ['[land] pad_w = "x": no [param.x]']
    assert check_land({"pad_count": ["a"]}, params) == [
        '[land] pad_count = "a": the row needs unit "" and typ or min and max']
