"""eda.pkgdoc: a part whose datasheet prints no package drawing gets the maker's own, whoever the maker is, and nobody else's."""

import json
import re
import shutil
import sys
import urllib.error
from pathlib import Path

import pytest

from eda import pkgdoc
from eda.extract import land
from eda.part import ROOT, read_toml

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import phase3b_pdf as fx  # noqa: E402
from test_landdraw import qfn  # noqa: E402

FILLER = [(40, 500 + 12 * i, 8, "This paragraph makes the page long enough to count as a page with a text layer, like any datasheet page.") for i in range(4)]
NUMBERS = ["0.65", "0.30", "0.60", "2.80", "1.60", "2.40"]
PART = '''[part]
value = "Q1"
mpn = "Q1-TR"
manufacturer = "Acme Devices"
category = "regulator"
package = "DFN8 (3x3)"
datasheet_url = "https://www.acme.com/q1.pdf"
datasheet_file = "docs/datasheets/q1.pdf"

[model]
draw = "qfn"
''' + "".join(f'\n[[pin]]\nnumber = "{n}"\nname = "P{n}"\ntype = "passive"\n' for n in range(1, 10))


def sheet(line):
    return fx.build_pdf([[(60, 80, 9, "Q1 regulator"), (60, 100, 9, line), *FILLER, fx.footer(1)]])


@pytest.fixture
def acme(tmp_path):
    """A part of a maker nobody taught the script about, and that maker's web site."""
    d = tmp_path / "parts" / "Acme" / "Q1"
    d.mkdir(parents=True)
    (d / "component.toml").write_text(PART)
    (tmp_path / "docs/datasheets").mkdir(parents=True)
    web = {}

    def download(url, dest):
        if url not in web:
            return "HTTP 404"
        Path(dest).write_bytes(web[url])

    def look(line, dry=False, page=lambda url: "", **kw):
        (tmp_path / "docs/datasheets/q1.pdf").write_bytes(sheet(line))
        return pkgdoc.look("Q1", dry, tmp_path, download=download, page=page, pause=0, **kw)
    return tmp_path, web, look, download


def test_the_drawing_a_datasheet_points_to_is_filed_and_read(acme):
    root, web, look, _ = acme
    web["https://www.acme.com/pack/dfn8.pdf"] = qfn(NUMBERS)
    line = "For the land pattern drawing see www.acme.com/pack/dfn8.pdf"
    lines, done = look(line, dry=True)
    assert done and "dfn8.pdf | WOULD FILE | gives the land pattern" in "\n".join(lines) and "sources" not in read_toml(root / "parts/Acme/Q1/component.toml")
    lines, done = look(line)
    assert done and "dfn8.pdf | FILED | gives the land pattern" in "\n".join(lines)
    data = read_toml(root / "parts/Acme/Q1/component.toml")
    assert data["sources"]["dfn8.pdf"]["url"] == "https://www.acme.com/pack/dfn8.pdf" and len(data["sources"]["dfn8.pdf"]["sha256"]) == 64
    text, keys, ask = land.propose(data, root / "docs/datasheets/q1.pdf", [root / "docs/datasheets/dfn8.pdf"])
    assert not ask and "land_ep_w" in keys and "DS PDF p.1 (dfn8.pdf), " in text.replace("DS p.1", "DS PDF p.1")


def test_a_page_on_the_makers_site_leads_to_its_drawing(acme):
    root, web, look, _ = acme
    web["https://www.acme.com/files/77.pdf"] = qfn(NUMBERS)
    page = '<a href="/files/12.pdf">Price list</a> <a href="/files/77.pdf">DFN8 <b>package drawing</b></a> <a href="https://www.snapeda.com/dfn8.pdf">package drawing</a>'
    assert pkgdoc.from_links(read_toml(root / "parts/Acme/Q1/component.toml")["part"], _pdf(root, "Package information: www.acme.com/packages"), lambda u: page, 0) == [
        ("77.pdf", "https://www.acme.com/files/77.pdf")]


def _pdf(root, line):
    f = root / "x.pdf"
    f.write_bytes(sheet(line))
    return f


def test_nothing_found_names_the_missing_document_and_where_the_datasheet_points(acme):
    lines, done = acme[2]("For the land pattern refer to our web site")
    assert not done and lines[-1].startswith("MISSING | Acme Devices's own drawing of package DFN8 (3x3) with the land pattern (for Q1-TR)")
    assert any(ln.startswith("named | READ | PDF p.1: For the land pattern refer to") for ln in lines)


def test_a_drawing_that_is_printed_but_not_readable_is_not_asked_for(acme):
    lines, done = acme[2]("Recommended land pattern")
    assert done and any(ln.startswith("land pattern | READ BY EYE | docs/datasheets/q1.pdf PDF p.1") for ln in lines)


def test_a_learned_address_serves_the_makers_next_part(acme):
    root, web, look, download = acme
    url = "https://www.acme.com/drawings/{package_lc}.pdf"
    assert not pkgdoc.learn("Q1", url, root, download)[1]    # it must give this part's drawing first
    web["https://www.acme.com/drawings/dfn8.pdf"] = qfn(NUMBERS)
    assert pkgdoc.learn("Q1", url, root, download)[1]
    assert pkgdoc.learned("Acme Devices", root) == [url]
    lines, done = look("Nothing about packages here")
    assert done and "dfn8.pdf | FILED" in "\n".join(lines)


def test_only_the_makers_own_site_is_a_source(acme):
    root, _, _, download = acme
    for url in ("https://www.ultralibrarian.com/acme/dfn8.pdf", "https://www.example.org/dfn8.pdf"):
        assert not pkgdoc.file("Q1", url, "", root, download)[1]
        assert not pkgdoc.learn("Q1", url, root, download)[1]
    given = root / "from the engineer.pdf"
    given.write_bytes(qfn(NUMBERS))
    lines, done = pkgdoc.file("Q1", str(given), "", root)
    assert done and "scripts read the land pattern" in lines[0] and (root / "docs/datasheets/from_the_engineer.pdf").is_file()


ROW = ('<tr><td><a href="//www.ti.com/product/{0}" >{1}</a></td><td>DSK|10</td><td><a href="https://webench.ti.com/x/{2}.stp" ></a></td>'
       '<td><a href="//www.ti.com/lit/pdf/MPDS326A" ></a></td></tr>')


def test_ti_names_the_drawing_and_other_parts_that_print_it():
    pages = {"orderablePartNumber": ROW.format("TPS1", "TPS1DSKR", "DSK0010A") + ROW.format("TPS1", "TPS1DSKR.A", "DSK0010A"),
             "packageDesignator": ROW.format("INA223", "INA223AIDSKR", "DSK0010A") + ROW.format("TPS9", "TPS9DSKR", "DSK0010C")}
    page = lambda url: '<table id="resultspage">' + next(v for k, v in pages.items() if k in url)  # noqa: E731
    code, docs, _ = pkgdoc.ti({"mpn": "TPS1DSKR"}, page, 0)
    assert code == "DSK0010A" and [n for n, _ in docs] == ["mpds326a.pdf", "ina223.pdf"]
    assert pkgdoc.ti({"mpn": "TPS1"}, page, 0)[1] == []      # not an orderable number
    assert 'package = "WSON-10 (DSK0010A)"' in pkgdoc.with_code('package = "WSON-10 (DSK)"\n', code)


def pages(**by):
    """A site: the page whose key is in the address, 404 for the rest."""
    def page(url):
        for k, v in by.items():
            if k in url:
                return v
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    return page


def test_infineon_names_the_package_and_its_drawings():
    home = "https://www.infineon.com/assets/row/public/packages/"
    doc = lambda name, file, ext="pdf": {"documentDisplayName": name, "assetExtension": ext, "confidentialityLevel": "Public", "assetDmPath": home + file}  # noqa: E731
    held = json.dumps({"documents": {"data": {"getDocumentDetails": {"content": [
        doc("PG-X-8-7_Footprint Drawing", "f.pdf"), doc("PG-X-8-7_Package Outline", "o.pdf"), doc("PG-X-8-7_Tape and Reel", "t.pdf"), doc("PG-X-8-7_Package Outline", "o.stp", "stp")]}}}})
    page = pages(**{"/part/Q7": '<a href="/package/PG-Y-3-1">other</a><a data-package-flag="true" href="/package/PG-X-8-7">', "/part/Q8": "<p>PG-X-8</p>",
                    "product-document": held, "/package/PG-X-8-7": '<div data-api="/dataApi/en/package.product-document.en.json?path=/a&amp;packageId=9">'})
    code, docs, _ = pkgdoc.infineon({"mpn": "Q7"}, page, 0)
    assert code == "PG-X-8-7" and docs == [("f.pdf", home + "f.pdf", {"land pattern"}), ("o.pdf", home + "o.pdf", {"package outline"})]
    assert len(pkgdoc.infineon({"mpn": "Q8", "package": "PG-X-8-7"}, page, 0)[1]) == 2    # the datasheet names the package, the page does not
    assert pkgdoc.infineon({"mpn": "Q9", "package": "PG-X-8"}, page, 0)[:2] == ("", [])


def test_samtec_vishay_and_panasonic_offer_drawings():
    button = '<a href="https://suddendocs.samtec.com/{0}" class="x doc-button m-4"><span>{1}</span></a>'
    docs = pkgdoc.samtec({"mpn": "AB-1"}, pages(**{"/ab-1": button.format("p/ab-mkt.pdf", "Print") + button.format("p/ab-footprint.pdf", "Footprint") + button.format("c.pdf", "Catalog Page")}))[1]
    assert [(n, *k) for n, _, k in docs] == [("ab-mkt.pdf", "package outline"), ("ab-footprint.pdf", "land pattern")]
    row = '<tr role="row"><td>{0}</td><td><a href="/docs/{1}">{2}</a></td><td>{3}</td></tr>'
    page = pages(**{"/product/68807/": row.format("Datasheet", "68807/a.pdf", "A", "MOSFET") + row.format("Pad Guidelines", "72599/land.pdf", "PAD Pattern", "Minimum PADs")
                    + row.format("Package Drawings", "71655/pack.pdf", "Package Information", "SO-8") + row.format("Packaging Information", "1/reel.pdf", "Reel", "")})
    docs = pkgdoc.vishay({"mpn": "A", "datasheet_url": "https://www.vishay.com/doc?68807"}, page)[1]
    assert [(n, *k) for n, _, k in docs] == [("land.pdf", "land pattern"), ("pack.pdf", "package outline")]
    model = "https://industrial.panasonic.com/ww/products/pt/chips/models/ERX1"
    page = pages(**{"search": f'<a href="{model}">ERX1</a>', "models/ERX1": '<a href="https://industrial.panasonic.com/a.pdf"><span>Recommended land pattern dimensions</span></a><a href="/b.pdf">Data</a>'})
    assert pkgdoc.panasonic({"mpn": "ERX1"}, page, 0)[1] == [("a.pdf", "https://industrial.panasonic.com/a.pdf", {"land pattern"})]
    assert pkgdoc.panasonic({"mpn": "ERX"}, page, 0)[1] == []


def test_the_list_is_compared_with_the_part(acme):
    root, web, look, _ = acme
    toml = root / "parts/Acme/Q1/component.toml"
    line = lambda ask: pkgdoc.compare_all((), root, {"Acme": ask}, 0)[0].split(" | ")[1]  # noqa: E731
    says = lambda code, docs=(): lambda part: (code, list(docs), "why")  # noqa: E731

    def broken(part):
        raise OSError("HTTP 429")
    assert [line(says("DSK0010A")), line(says("", [("a.pdf", "u")])), line(says("")), line(broken)] == ["ADDS", "LISTED", "NOTHING", "NO ANSWER"]
    toml.write_text(pkgdoc.with_code(toml.read_text(), "DSK0010A"))
    assert line(says("DSK0010A")) == "SAME" and line(says("DSK0010C")) == "DIFFERS"
    assert pkgdoc.compare_all((), root, {}, 0) == ["Q1 | NO LIST | Acme Devices"]


def test_a_drawing_the_maker_lists_is_filed_though_it_names_no_part(acme):
    root, web, look, _ = acme
    web["https://www.acme.com/9.pdf"] = qfn(NUMBERS)
    lines, done = look("Nothing about packages here", lists={"Acme": lambda part: ("", [("9.pdf", "https://www.acme.com/9.pdf", {"land pattern"})], "1 drawing")})
    assert done and "9.pdf | FILED | gives the land pattern" in "\n".join(lines)


def test_exact_package_names():
    assert pkgdoc.with_code('package = "PG-TDSON-8 (SuperSO8)"', "PG-TDSON-8-7") == 'package = "PG-TDSON-8-7 (SuperSO8)"'
    assert pkgdoc.with_code('package = "PG-TDSON-8-59"', "PG-TDSON-8-7") == 'package = "PG-TDSON-8-59"'
    assert pkgdoc.orderable(ROOT / "parts/TexasInstruments/INA241DGK", {}) == "INA241A1IDGKR"
    assert pkgdoc.orderable(ROOT / "parts/Panasonic/ERA-3AEB", {}).startswith("ERA3AEB")


def test_saved_addresses_are_on_the_makers_site():
    for f in sorted((ROOT / "rules").glob("*.toml")):
        makers = {read_toml(c)["part"].get("manufacturer") for c in ROOT.glob("parts/*/*/component.toml")}
        maker = next(m for m in makers if m and re.sub(r"[^A-Za-z0-9]+", "", m) == f.stem)
        for d in read_toml(f).get("drawing", []):
            assert set(d) == {"url", "seen"} and pkgdoc.own_site({"manufacturer": maker}, d["url"]), f


W = (0, 0, 1, 1, "x")
DSK = [(10, 0.6, W), (None, 1.2, W), (10, 0.25, W), (None, 2.0, W), (8, 0.5, W), (None, 0.75, W), (None, 0.35, W), (None, 2.3, W)]


def box(x, y, w, h, k=60):
    """The four sides of a rectangle in mm around (300, 300), as edges() gives them."""
    x0, x1, y0, y1 = (300 + k * v for v in (x - w / 2, x + w / 2, y - h / 2, y + h / 2))
    return [(x0, y0, y1), (x1, y0, y1)], [(y0, x0, x1), (y1, x0, x1)]


def drawing(*boxes):
    return [s for b in boxes for s in b[0]], [s for b in boxes for s in b[1]]


PADS = [box(x, (i - 2) * 0.5, 0.6, 0.25) for x in (-1.15, 1.15) for i in range(5)]


def test_an_exposed_pad_is_measured_and_takes_the_number_that_fits():
    got, why = land.measure(DSK, {"copper": drawing(*PADS, box(0, 0, 1.2, 2.0)), "mask": ([], [])}, 11)
    assert why == "" and {q: v for q, (v, _) in got.items()} == {
        "pad_count": 11, "pad_w": 0.25, "pad_l": 0.6, "pitch": 0.5, "row_span": 2.3, "ep_w": 1.2, "ep_l": 2.0}
    got, _ = land.measure([*DSK, (None, 1.0, W), (None, 1.5, W)], {"copper": drawing(*PADS, box(0, 0, 1.2, 2.0)), "mask": drawing(box(0, 0, 1.0, 1.5))}, 11)
    assert (got["ep_mask_w"][0], got["ep_mask_l"][0]) == (1.0, 1.5)  # copper larger than the opening in the solder mask


def test_a_drawing_that_does_not_fit_is_a_question():
    none = ([], [])
    tabs = drawing(*PADS, box(0, 0, 1.2, 1.6), box(0, 0, 0.4, 2.0))
    assert "not a plain rectangle" in land.measure(DSK, {"copper": tabs, "mask": none}, 11)[1]
    assert "no single printed number" in land.measure(DSK, {"copper": drawing(*PADS, box(0, 0, 1.2, 1.7)), "mask": none}, 11)[1]
    assert land.measure(DSK, {"copper": drawing(*PADS[1:], box(0, 0, 1.2, 2.0)), "mask": none}, 11)[0]  # one pad left out: DGX0019A
    assert not land.measure([d for d in DSK if d[0] != 8], {"copper": drawing(*PADS), "mask": none}, 10)[0]


def test_reviewed_rows_of_the_library_are_what_the_drawing_measures():
    """Exposed pads read by eye before this reader existed: skipped where the PDFs are not downloaded."""
    done = 0
    for value in ("XTR111AIDGQ", "LM5163", "DP83826ERHB"):
        data = read_toml(ROOT / "parts/TexasInstruments" / value / "component.toml")
        pdf = ROOT / data["part"]["datasheet_file"]
        if not pdf.is_file():
            continue
        got = {}
        for d in land.drawings(str(pdf)):
            if d["code"] in data["part"]["package"]:
                got, _ = land.measure(d["dims"], land.edges(land.C.strokes(str(pdf), d["page"]), d["title_y"]), len(data["pin"]))
        for q in ("pad_w", "pad_l", "pitch", "row_span", "ep_w", "ep_l"):
            assert got[q][0] == data["param"][data["land"][q]]["typ"], (value, q)
        done += 1
    if not done:
        pytest.skip("no datasheet PDFs on this machine")


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="poppler")
def test_inches_with_millimetres_under_them():
    dims = [(8, 0.061, (100, 100, 120, 107, "(.061")), (None, 0.213, (200, 100, 220, 107, "(.213)"))]
    words = [(103, 109, 123, 116, "[1.55]"), (203, 109, 220, 116, "[5.4]"), (300, 109, 320, 116, "[0.05]")]
    assert [d[:2] for d in land.millimetres(dims, words)] == [(8, 1.55), (None, 5.4)]
    assert land.millimetres(dims, [(103, 109, 123, 116, "[1.65]")]) == []  # the two readings disagree


def test_a_footprint_drawn_before_its_body_was_read_is_drawn_again(tmp_path):
    from eda import intake, libdraw
    d = tmp_path / "INA821IDGK"
    shutil.copytree(ROOT / "parts/TexasInstruments/INA821IDGK", d)
    now = read_toml(d / "component.toml")
    now.pop("footprint", None)
    before = {**now, "param": {k: p for k, p in now["param"].items() if k not in ("body_w", "body_l", "length", "width")}}
    libdraw.draw("footprint", d.name, folder=d, data=before)
    file = d / now["part"]["kicad_footprint"]
    assert "fp_poly" not in file.read_text()                # no body outline yet
    assert intake.libdraw_again(d, before, now) and "fp_poly" in file.read_text()
    assert not intake.libdraw_again(d, now, now)
