"""eda.vendor: vendor zips and loose CAD files land under docs/vendor/<Value>/ for eda.newpart."""

import zipfile

from eda import vendor


def make_zip(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return path


def test_zip_and_loose_file_are_filed_and_picked(tmp_path, capsys):
    up = tmp_path / "uploads"
    up.mkdir()
    z = make_zip(up / "ul_INA999.zip", {"KiCad/INA999.kicad_sym": "(kicad_symbol_lib)",
                                        "KiCad/footprints.pretty/DGK0008A.kicad_mod": "(footprint)",
                                        "KiCad/footprints.pretty/DGK0008A-N.kicad_mod": "(footprint)",
                                        "Altium/INA999.SchLib": "x"})
    step = up / "DGK0008A.step"
    step.write_text("ISO-10303-21;")
    assert vendor.main(["INA999", str(z), str(step)], root=tmp_path) == 0
    out = capsys.readouterr().out
    assert f"{z} | unpacked 4 files -> docs/vendor/INA999/ul_INA999/" in out
    assert "symbol | OK | docs/vendor/INA999/ul_INA999/KiCad/INA999.kicad_sym" in out
    assert "footprint | OK | docs/vendor/INA999/ul_INA999/KiCad/footprints.pretty/DGK0008A-N.kicad_mod" in out
    assert "step | OK | docs/vendor/INA999/DGK0008A.step" in out
    assert out.strip().endswith("PASS: docs/vendor/INA999/ is ready for eda.newpart part")
    # The same zip again: its directory exists, so nothing is written.
    assert vendor.main(["INA999", str(z)], root=tmp_path) == 1
    assert "already exists" in capsys.readouterr().out


def test_unsafe_zip_writes_nothing(tmp_path, capsys):
    z = make_zip(tmp_path / "bad.zip", {"../evil.kicad_sym": "x"})
    assert vendor.main(["X1", str(z)], root=tmp_path) == 1
    out = capsys.readouterr().out
    assert "FAIL unsafe member path '../evil.kicad_sym'" in out
    assert not (tmp_path / "docs").exists() and not (tmp_path / "evil.kicad_sym").exists()


def test_kicad5_only_and_missing_files_are_named(tmp_path, capsys):
    z = make_zip(tmp_path / "old.zip", {"lib/X2.lib": "EESchema-LIBRARY", "lib/X2.mod": "PCBNEW-LibModule"})
    assert vendor.main(["X2", str(z)], root=tmp_path) == 1
    out = capsys.readouterr().out
    assert "symbol | FAIL | only KiCad 5 files (X2.lib, X2.mod): ask for a KiCad 6+ export" in out
    assert 'step | UNSURE | none: step = "none"; eda.intake fill draws one from the datasheet sizes' in out
    assert "FAIL: docs/vendor/X2/ is not ready for eda.newpart part" in out
