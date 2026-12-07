"""eda.check catches broken parts and passes the library."""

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
    found = _copy(tmp_path, lambda s: s + '\n[footprint]\nreviewed = "me today"\n')
    assert any("[footprint] reviewed mark" in f for f in found)


def test_pin_type_mismatch_with_symbol(tmp_path):
    found = _copy(tmp_path, lambda s: s.replace('type     = "passive"', 'type     = "input"', 1))
    assert any("symbol" in f for f in found)
