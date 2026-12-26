"""The worked examples in docs/EXAMPLES.md, run for real (numbers and output lines quoted there)."""

import shutil
from pathlib import Path

from eda import newpart, part, series
from eda.param import Param
from eda.wca import sensitivity, sweep, wca

ROOT = Path(__file__).resolve().parents[1]


def test_series_part_numbers_section3(tmp_path):
    for sub in ("Panasonic/ERJ-3EKF", "Murata/GCM188"):
        shutil.copytree(ROOT / "parts" / sub, tmp_path / "parts" / sub)
    rc, lines = newpart.add_pns(["ERJ3EKF1002V", "GCM1885C1H101JA16D", "GCM188R71H104KA57D"], root=tmp_path)
    assert rc == 0
    assert lines[0] == "ERJ3EKF1002V | OK | Panasonic/ERJ-3EKF: 10000 ohm"
    assert lines[-1] == "PASS: 3 part numbers, 0 FAIL"
    assert (tmp_path / "parts" / "series_used.toml").read_text().count("[[part]]") == 3
    rc, lines = newpart.add_pns(["ERJ3EKF1002V", "GCM1885C1H101JA16"], root=tmp_path)  # no package letter
    assert rc == 1 and lines[-1] == "FAIL: 2 part numbers, 1 FAIL"
    d = series.decode("ERJ3EKF1002V")
    assert (d.pn, d.series, d.value) == ("ERJ3EKF1002V", "ERJ-3EKF", 10000.0)


def test_new_part_section2(tmp_path):
    rc, lines = newpart.new_part("TI", "FOO", "https://x.com/a.pdf", root=tmp_path)  # a datasheet is all it takes
    assert rc == 0 and "symbol | OK | eda.intake fill draws it from the datasheet" in lines and not (tmp_path / "docs/vendor").exists()
    assert "[[pin]]\n" not in (tmp_path / "parts/TI/FOO/component.toml").read_text()
    src = ROOT / "parts" / "TexasInstruments" / "INA821IDGK"
    vend = tmp_path / "docs" / "vendor" / "INA821COPY"
    vend.mkdir(parents=True)
    shutil.copy(src / "INA821IDGK.kicad_sym", vend / "INA821COPY.kicad_sym")
    shutil.copy(src / "INA821IDGK.kicad_mod", vend / "INA821COPY.kicad_mod")
    rc, lines = newpart.new_part("TexasInstruments", "INA821COPY", "https://www.ti.com/lit/ds/symlink/ina821.pdf",
                                 root=tmp_path)
    assert rc == 0
    assert "step | OK | eda.intake fill draws it from the datasheet" in lines
    assert lines[-1] == "PASS: newpart TexasInstruments/INA821COPY, 0 FAIL"
    text = (tmp_path / "parts" / "TexasInstruments" / "INA821COPY" / "component.toml").read_text()
    assert 'number   = "1"\nname     = "-IN"\ntype     = "input"' in text
    assert newpart.new_part("TexasInstruments", "INA821COPY", "https://x.com/a.pdf", root=tmp_path)[0] == 1


def test_new_part_with_datasheet_pdf_checks_pins(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
    import phase3b_pdf as fx
    vend = tmp_path / "docs" / "vendor" / "GOOD1"
    vend.mkdir(parents=True)
    shutil.copy(ROOT / "tests/fixtures/pins_from_sym/good.kicad_sym", vend / "GOOD1.kicad_sym")
    shutil.copy(ROOT / "parts/TexasInstruments/INA821IDGK/INA821IDGK.kicad_mod", vend / "GOOD1.kicad_mod")
    (tmp_path / "docs" / "datasheets").mkdir()
    (tmp_path / "docs" / "datasheets" / "good.pdf").write_bytes(fx.build_pdf(fx.datasheet_pages()))
    url = "https://example.com/ds.pdf"

    rc, lines = newpart.new_part("Acme", "GOOD1", url, tmp_path, pdf="docs/datasheets/missing.pdf")
    assert rc == 1 and lines[0].startswith("datasheet | FAIL | docs/datasheets/missing.pdf: file missing")
    assert not (tmp_path / "parts").exists()

    rc, lines = newpart.new_part("Acme", "GOOD1", url, tmp_path, pdf="docs/datasheets/good.pdf")
    assert rc == 0, lines
    assert any(ln.startswith("datasheet | OK | indexed docs/datasheets/good.pdf") for ln in lines)
    assert "pins | OK | 3 OK, 0 UNSURE, 0 FAIL" in "\n".join(lines)
    text = (tmp_path / "parts" / "Acme" / "GOOD1" / "component.toml").read_text()
    assert 'datasheet_file  = "docs/datasheets/good.pdf"' in text
    assert (tmp_path / "out" / "ds" / "GOOD1" / "index.json").exists()


def _vendor_good(root, value="GOOD1"):
    vend = root / "docs" / "vendor" / value
    vend.mkdir(parents=True)
    shutil.copy(ROOT / "tests/fixtures/pins_from_sym/good.kicad_sym", vend / f"{value}.kicad_sym")
    shutil.copy(ROOT / "parts/TexasInstruments/INA821IDGK/INA821IDGK.kicad_mod", vend / f"{value}.kicad_mod")


def _fixture_pdf(path):
    import sys
    sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
    import phase3b_pdf as fx
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(fx.build_pdf(fx.datasheet_pages()))


def test_dropped_pdf_from_anywhere_is_copied_and_url_is_optional(tmp_path):
    root, dropped = tmp_path / "repo", tmp_path / "Downloads" / "INA 821 (rev D).pdf"
    _vendor_good(root)
    _fixture_pdf(dropped)
    rc, lines = newpart.new_part("Acme", "GOOD1", None, root, pdf=str(dropped))
    assert rc == 0, lines
    assert any(ln.startswith("datasheet | OK | copied and indexed docs/datasheets/INA_821__rev_D_.pdf") for ln in lines)
    assert (root / "docs" / "datasheets" / "INA_821__rev_D_.pdf").read_bytes() == dropped.read_bytes()
    text = (root / "parts" / "Acme" / "GOOD1" / "component.toml").read_text()
    assert 'datasheet_file  = "docs/datasheets/INA_821__rev_D_.pdf"' in text and 'datasheet_url   = ""' in text
    assert "3 OK, 0 UNSURE" in "\n".join(lines)


def test_dropped_pdf_name_collision_and_missing_source_fail(tmp_path):
    root, dropped = tmp_path / "repo", tmp_path / "x" / "ds.pdf"
    _vendor_good(root)
    _fixture_pdf(dropped)
    (root / "docs" / "datasheets").mkdir()
    (root / "docs" / "datasheets" / "ds.pdf").write_bytes(b"%PDF-other" + b"x" * 200 + b"%%EOF")
    rc, lines = newpart.new_part("Acme", "GOOD1", None, root, pdf=str(dropped))
    assert rc == 1 and "docs/datasheets/ds.pdf already exists with different content" in lines[0]
    assert not (root / "parts").exists()
    assert newpart.new_part("Acme", "GOOD1", None, root)[1][0] == "datasheet_url | FAIL | give --datasheet-url or --datasheet-pdf"
    assert newpart.new_part("Acme", "GOOD1", None, root, pdf=str(tmp_path / "nope.pdf"))[0] == 1


def test_newpart_cli_accepts_either_option(monkeypatch):
    seen = []
    monkeypatch.setattr(newpart, "new_part", lambda m, v, u=None, root=None, pdf=None: (seen.append((u, pdf)), (0, ["ok"]))[1])
    assert newpart.main(["part", "A", "B", "--datasheet-pdf", "/x/y.pdf"]) == 0
    assert newpart.main(["part", "A", "B", "--datasheet-url", "https://e.com/a.pdf", "--datasheet-pdf", "/x/y.pdf"]) == 0
    assert newpart.main(["part", "A", "B"]) == 2
    assert seen == [(None, "/x/y.pdf"), ("https://e.com/a.pdf", "/x/y.pdf")]


def test_review_attach_copies_a_dropped_pdf_to_the_part_datasheet_path(tmp_path, monkeypatch, capsys):
    from eda import review
    monkeypatch.setattr(review, "ROOT", tmp_path)  # the copy lands here; the part itself is the real ERJ-3EKF
    dropped = tmp_path / "Downloads" / "some file.pdf"
    _fixture_pdf(dropped)
    assert review.main(["attach", "ERJ-3EKF", str(dropped)]) == 0
    assert capsys.readouterr().out.strip() == "PASS: ERJ-3EKF datasheet at docs/datasheets/AOA0000C304.pdf"
    assert (tmp_path / "docs/datasheets/AOA0000C304.pdf").read_bytes() == dropped.read_bytes()
    assert review.main(["attach", "ERJ-3EKF", str(dropped)]) == 0  # same file again is fine
    other = tmp_path / "other.pdf"
    other.write_bytes(dropped.read_bytes() + b"\n")
    assert review.main(["attach", "ERJ-3EKF", str(other)]) == 1
    assert "already exists with different content" in capsys.readouterr().out
    (tmp_path / "notpdf.pdf").write_text("hello" * 40)
    assert review.main(["attach", "ERJ-3EKF", str(tmp_path / "notpdf.pdf")]) == 1
    assert review.main(["attach", "ERJ-3EKF"]) == 2


def test_review_pdfs_lists_missing_datasheets(capsys, monkeypatch):
    from eda import review
    monkeypatch.setattr(review.D, "check_file", lambda path: "file missing")  # whatever PDFs this machine has
    assert review.main(["pdfs", "ERJ-3EKF", "INA821IDGK"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("ERJ-3EKF | ") and "docs/datasheets/AOA0000C304.pdf" in out[0]
    assert out[-1] == "2 parts, 2 datasheets missing"


def test_use_a_part_sections5_7_8():
    r = part.load("ERJ-3EKF")
    assert r.param("p70").max == 0.1 and r.param("tol").max == 0.01
    assert r.mpn(10000.0) == "ERJ3EKF1002V"
    assert r.inputs("rated_voltage") == {"p70": 0.1, "v_limit": 75.0}
    assert abs(r.calc.rated_voltage(10e3, 0.1, 75.0) - 31.622776601683793) < 1e-12
    v = part.load("INA241DGK", variant="INA241A2IDGK")
    assert v.value == "INA241A2IDGK" and v.info["mpn"] == "INA241A2IDGKR" and v.param("gain").typ == 20
    s = part.load("GCM188").select(100e-12, 50, "C0G", "±5%")
    assert s.mpn == "GCM1885C1H101JA16D" and s.tolerance == "±5%"


def test_worst_case_section6():
    def vout(vin, r1, r2):
        return vin * r2 / (r1 + r2)

    vin, r1, r2 = Param.tol(5, 0.02, "V"), Param.tol(10, 0.01, "kohm"), Param.tol(10, 0.01, "kohm")
    p = wca(vout, unit="V", vin=vin, r1=r1, r2=r2)
    assert (round(p.min, 3), round(p.typ, 3), round(p.max, 3)) == (2.425, 2.5, 2.575)
    s = sensitivity(vout, vin=vin, r1=r1, r2=r2)
    assert list(s) == ["vin", "r1", "r2"] and round(s["vin"], 3) == 0.1
    pts = sweep(vout, "vin", [4.5, 5, 5.5], r1=r1, r2=r2)
    assert [round(q.max, 3) for _, q in pts] == [2.272, 2.525, 2.777]


def test_review_attach_source_files_a_second_sheet(tmp_path, monkeypatch, capsys):
    """--source files a second sheet under its [sources] name; the name must be listed and a recorded sha256 match."""
    import hashlib
    from eda import review
    monkeypatch.setattr(review, "ROOT", tmp_path)
    dropped = tmp_path / "up" / "fp.pdf"
    _fixture_pdf(dropped)
    real = review.read_toml

    def with_source(path, sha=""):
        data = real(path)
        if path.name == "component.toml":
            data = {**data, "sources": {**data.get("sources", {}), "fp-sheet.pdf": {"url": "https://e.com/fp.pdf", "sha256": sha}}}
        return data
    monkeypatch.setattr(review, "read_toml", with_source)
    assert review.main(["attach", "ISC750P10LM", str(dropped), "--source", "fp-sheet.pdf"]) == 0
    assert capsys.readouterr().out.strip() == "PASS: ISC750P10LM second sheet at docs/datasheets/fp-sheet.pdf"
    assert (tmp_path / "docs/datasheets/fp-sheet.pdf").read_bytes() == dropped.read_bytes()
    assert review.main(["attach", "ISC750P10LM", str(dropped), "--source", "other.pdf"]) == 1
    assert "no [sources] line for 'other.pdf'" in capsys.readouterr().out
    monkeypatch.setattr(review, "read_toml", lambda path: with_source(path, "0" * 64))
    assert review.main(["attach", "ISC750P10LM", str(dropped), "--source", "fp-sheet.pdf"]) == 1
    assert "differs from the one recorded" in capsys.readouterr().out
    monkeypatch.setattr(review, "read_toml", lambda path: with_source(path, hashlib.sha256(dropped.read_bytes()).hexdigest()))
    assert review.main(["attach", "ISC750P10LM", str(dropped), "--source", "fp-sheet.pdf"]) == 0
    assert review.main(["attach", "ISC750P10LM", str(dropped), "--source"]) == 2
