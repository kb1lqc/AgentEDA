"""eda.review list ranking, show evidence (synthetic PDF), mark; eda.newpart."""

import shutil
import sys

import pytest

from eda import newpart, review
from eda.part import ROOT, review_rows

sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
import phase3b_pdf as fx  # noqa: E402

INA = ROOT / "parts" / "TexasInstruments" / "INA229AIDGS"


@pytest.fixture
def ina(tmp_path, monkeypatch):
    d = tmp_path / "parts" / "TexasInstruments" / "INA229AIDGS"
    shutil.copytree(INA, d)
    monkeypatch.setattr(review, "find", lambda name: (d, None))
    monkeypatch.setattr(review, "ROOT", tmp_path)
    return d


def test_ranked_pins_footprint_then_used_then_rest(ina):
    first_row = next(k for k, r in review_rows(ina).items() if r["kind"] == "row" and r["state"] != "reviewed")
    rows = review.ranked([ina], {f"INA229AIDGS:{first_row}": 0.5})
    assert [r[1] for r in rows[:2]] == ["INA229AIDGS:footprint", f"INA229AIDGS:{first_row}"]  # pins already reviewed
    assert rows[1][0] == 1 and all(r[0] == 2 for r in rows[2:])
    assert all(r[2] != "reviewed" for r in rows)


def test_mark_writes_current_hash(ina, capsys):
    assert review.cmd_mark(["INA229AIDGS:footprint", "--who", "tester"]) == 0
    assert review_rows(ina)["footprint"]["state"] == "reviewed"
    assert review.cmd_mark(["INA229AIDGS:footprint"]) == 2  # no who
    with pytest.raises(KeyError):
        review.cmd_mark(["INA229AIDGS:not_a_row", "--who", "tester"])


def test_show_without_datasheet_is_an_open_item(ina, capsys):
    assert review.cmd_show(["INA229AIDGS:vs_abs"]) == 0
    out = capsys.readouterr().out
    assert "[param.vs_abs]" in out and "not on this machine" in out


def test_show_evidence_from_synthetic_datasheet(tmp_path):
    pdf = tmp_path / "docs" / "datasheets" / "ds.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(fx.build_pdf(fx.datasheet_pages()))
    d = tmp_path / "parts" / "TexasInstruments" / "X"
    d.mkdir(parents=True)
    (d / "component.toml").write_text(
        '[part]\nvalue = "X"\nmanufacturer = "Texas Instruments"\ndatasheet_file = "docs/datasheets/ds.pdf"\n'
        '[param.vos]\nname = "n"\nsymbol = "VOS"\nkind = "electrical"\nscope = "25C"\nunit = "uV"\n'
        'conditions = ""\ncite = "DS p.2, 6.5 Electrical Characteristics, VOS"\ntyp = 10\nmax = 35\n')
    old = review.ROOT
    review.ROOT = tmp_path
    try:
        lines = review.evidence(d, "vos", {"symbol": "VOS", "cite": "DS p.2, 6.5 Electrical Characteristics, VOS"},
                                tmp_path / "out")
    finally:
        review.ROOT = old
    text = "\n".join(lines)
    assert "table_xcheck: AGREE" in text and "1 line(s) with symbol 'VOS'" in text
    assert (tmp_path / "out" / "vos.png").exists() and "Electrical Characteristics" in text


def test_newpart_pn_appends_series_used(tmp_path):
    shutil.copytree(ROOT / "parts", tmp_path / "parts")
    (tmp_path / "parts" / "series_used.toml").unlink(missing_ok=True)  # start from an empty list
    rc, lines = newpart.add_pns(["ERJ3EKF1002V", "GCM188R71H104KA57D"], tmp_path)
    assert rc == 0, lines
    assert newpart.read_used(tmp_path / "parts" / "series_used.toml") == {
        "ERJ3EKF1002V": "Panasonic/ERJ-3EKF", "GCM188R71H104KA57D": "Murata/GCM188"}
    assert newpart.add_pns(["NOPE"], tmp_path)[0] == 1


def test_newpart_part_from_vendor_files(tmp_path):
    vend = tmp_path / "docs" / "vendor" / "NEW1"
    vend.mkdir(parents=True)
    shutil.copy(INA / "INA229AIDGS.kicad_sym", vend / "NEW1.kicad_sym")
    shutil.copy(INA / "INA229AIDGS.kicad_mod", vend / "NEW1.kicad_mod")
    rc, lines = newpart.new_part("Acme", "NEW1", "https://example.com/ds.pdf", tmp_path)
    assert rc == 0, lines
    text = (tmp_path / "parts" / "Acme" / "NEW1" / "component.toml").read_text()
    assert 'step            = "none"' in text and "[[pin]]" in text
    assert newpart.new_part("Acme", "NEW1", "https://example.com/ds.pdf", tmp_path)[0] == 1  # exists
    assert newpart.new_part("Acme", "NEW2", "ftp://x", tmp_path)[0] == 1


def test_newpart_std_adds_e96_resistors_and_e12_capacitors(tmp_path):
    shutil.copytree(ROOT / "parts", tmp_path / "parts")
    (tmp_path / "parts" / "series_used.toml").unlink(missing_ok=True)
    rc, lines = newpart.std_pns(["ERJ-2RKF", "GCM188"], tmp_path)
    assert rc == 0, lines
    used = newpart.read_used(tmp_path / "parts" / "series_used.toml")
    res = [pn for pn, s in used.items() if s.endswith("ERJ-2RKF")]
    assert len(res) == 481 and "ERJ2RKF10R0X" in res and "ERJ2RKF1004X" in res
    assert "ERJ2RKF1002X" in res  # 10 kohm
    caps = [pn for pn, s in used.items() if s.endswith("GCM188")]
    assert caps and all(pn.startswith("GCM188") and pn.endswith("D") for pn in caps)
    assert newpart.std_pns(["ERJ-2RKF"], tmp_path)[1][-1].endswith("0 part numbers added, 481 already listed")
    assert newpart.std_pns(["INA229AIDGS"], tmp_path)[0] == 1
