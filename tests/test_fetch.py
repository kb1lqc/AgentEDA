"""eda.fetch: every PDF a part cites comes from its recorded URL, checked against the recorded sha256."""

import hashlib
import shutil
from pathlib import Path

from eda import fetch

ROOT = Path(__file__).resolve().parents[1]


def pdf_bytes(tag):
    return b"%PDF-1.4\n% " + tag.encode() + b"\n" + b"0" * 200 + b"\n%%EOF\n"


def make_part(tmp_path, main_url, sources=""):
    """A copy of GCM155 (a main sheet plus a second sheet its cites name) with its URLs replaced."""
    d = tmp_path / "parts" / "Murata" / "GCM155"
    shutil.copytree(ROOT / "parts" / "Murata" / "GCM155", d)
    comp = d / "component.toml"
    text = comp.read_text()
    text = text[:text.index("\n[sources]")] + "\n"
    lines = [f'datasheet_url   = "{main_url}"' if ln.startswith("datasheet_url") else ln for ln in text.split("\n")]
    comp.write_text("\n".join(lines) + sources)
    (d / "lifecycle.toml").write_text((ROOT / "parts/Murata/GCM155/lifecycle.toml").read_text().replace(
        'datasheet_sha256 = ', '# datasheet_sha256 = '))
    return d


def serve(tmp_path, name, data):
    src = tmp_path / "web" / name
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(data)
    return src.as_uri()


def test_needs_lists_the_main_sheet_then_each_cited_second_sheet(tmp_path):
    d = make_part(tmp_path, "https://example.com/a.pdf")
    files = [f for f, _, _ in fetch.needs(d)]
    assert files == ["docs/datasheets/GCM155R71H104KE02-01A-EN.pdf", "docs/datasheets/GCM1555C1H101FA16-01A-EN.pdf"]


def test_fetch_downloads_checks_and_records(tmp_path, capsys):
    main_url = serve(tmp_path, "main.pdf", pdf_bytes("main"))
    second = serve(tmp_path, "second.pdf", pdf_bytes("second"))
    make_part(tmp_path, main_url, f'\n[sources]\n"GCM1555C1H101FA16-01A-EN.pdf" = {{ url = "{second}" }}\n')
    assert fetch.main(["GCM155"], root=tmp_path) == 0
    out = capsys.readouterr().out
    assert "GCM155 | docs/datasheets/GCM155R71H104KE02-01A-EN.pdf | fetched sha256 not recorded" in out
    assert out.strip().endswith("2 fetched")
    assert (tmp_path / "docs/datasheets/GCM1555C1H101FA16-01A-EN.pdf").read_bytes() == pdf_bytes("second")

    assert fetch.main(["GCM155", "--record"], root=tmp_path) == 0
    out = capsys.readouterr().out
    assert "datasheet recorded" in out and "GCM1555C1H101FA16-01A-EN.pdf: sha256 recorded" in out
    comp = (tmp_path / "parts/Murata/GCM155/component.toml").read_text()
    assert f'sha256 = "{hashlib.sha256(pdf_bytes("second")).hexdigest()}"' in comp
    assert hashlib.sha256(pdf_bytes("main")).hexdigest() in (tmp_path / "parts/Murata/GCM155/lifecycle.toml").read_text()

    # Present and matching: nothing downloaded.
    assert fetch.main(["GCM155"], root=tmp_path) == 0
    assert capsys.readouterr().out.strip().endswith("2 present")


def test_a_changed_vendor_file_fails_and_keeps_nothing(tmp_path, capsys):
    url = serve(tmp_path, "main.pdf", pdf_bytes("new revision"))
    old = hashlib.sha256(pdf_bytes("old revision")).hexdigest()
    d = make_part(tmp_path, url)
    lc = d / "lifecycle.toml"
    lc.write_text(lc.read_text().replace('state = "Draft"', f'state = "Draft"\ndatasheet_sha256 = "{old}"', 1))
    assert fetch.main(["GCM155"], root=tmp_path) == 1
    out = capsys.readouterr().out
    assert f"FAIL downloaded sha256 {hashlib.sha256(pdf_bytes('new revision')).hexdigest()[:12]} differs from " \
           f"recorded {old[:12]} (kept in out/fetch/GCM155/GCM155R71H104KE02-01A-EN.pdf)" in out
    assert not (tmp_path / "docs/datasheets/GCM155R71H104KE02-01A-EN.pdf").exists()


def test_no_url_or_a_refusal_asks_for_an_upload(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(fetch, "TRIES", 1)
    make_part(tmp_path, (tmp_path / "web" / "gone.pdf").as_uri())
    assert fetch.main(["GCM155"], root=tmp_path) == 0
    out = capsys.readouterr().out
    assert "GCM155R71H104KE02-01A-EN.pdf | NEEDS UPLOAD vendor refused the download" in out
    assert "GCM1555C1H101FA16-01A-EN.pdf | NEEDS UPLOAD no URL recorded | -" in out


def test_a_page_that_is_not_a_pdf_asks_for_an_upload(tmp_path, capsys):
    make_part(tmp_path, serve(tmp_path, "page.html", b"<html>" + b" " * 300 + b"</html>"))
    fetch.main(["GCM155"], root=tmp_path)
    assert "NEEDS UPLOAD the URL did not give a PDF (not a PDF (no %PDF header))" in capsys.readouterr().out
