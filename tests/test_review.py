"""eda.review list ranking, show evidence (synthetic PDF), mark; eda.newpart."""

import shutil
import sys

import pytest

from eda import kicad, newpart, review, sheet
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
    # pins and footprint first (whichever are not reviewed yet in the live part), then the used row, then the rest
    due0 = [f"INA229AIDGS:{k}" for k in ("pins", "footprint") if review_rows(ina)[k]["state"] != "reviewed"]
    n = len(due0)
    assert [r[1] for r in rows[:n + 1]] == sorted(due0) + [f"INA229AIDGS:{first_row}"]
    assert rows[n][0] == 1 and all(r[0] == 2 for r in rows[n + 1:])
    assert all(r[2] != "reviewed" for r in rows)


def at(folder, key):
    """"<key>@<hash12>" as a command that shows the row prints it."""
    return f"{key}@{review_rows(folder)[key]['hash'][:12]}"


def req_at(folder, rid):
    return f"{rid}@{review.req_rows(folder)[rid]['hash'][:12]}"


def test_mark_needs_the_hash_that_was_shown(ina, capsys):
    f = ina / "component.toml"
    before = f.read_text()
    now = review_rows(ina)["vs_abs"]["hash"][:12]
    fp = f"INA229AIDGS:{at(ina, 'footprint')}"
    assert review.cmd_mark([fp, "INA229AIDGS:vs_abs", "--who", "tester"]) == 1
    assert "FAIL: INA229AIDGS:vs_abs has no @<hash12>" in capsys.readouterr().out
    assert review.cmd_mark([fp, "INA229AIDGS:vs_abs@000000000000", "--who", "tester"]) == 1
    out = capsys.readouterr().out
    assert f"FAIL: INA229AIDGS:vs_abs changed since it was shown (shown 000000000000, now {now}): show it again" in out
    assert f.read_text() == before  # one bad ref: nothing is written for any


def test_mark_writes_current_hash(ina, capsys):
    assert review.cmd_mark([f"INA229AIDGS:{at(ina, 'footprint')}", "--who", "tester"]) == 0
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


# ---------------------------------------------------------------- list summary, table review

TABLE_PART = '''[part]
value = "TBL1"
manufacturer = "Texas Instruments"
datasheet_file = "docs/datasheets/ds.pdf"
kicad_footprint = "TBL1.kicad_mod"
{rows}'''


def _row(key, sym, cite, unit, **vals):
    nums = "".join(f"{k} = {v}\n" for k, v in vals.items())
    return (f'\n[param.{key}]\nname = "n"\nsymbol = "{sym}"\nkind = "electrical"\nscope = "25C"\nunit = "{unit}"\n'
            f'conditions = ""\ncite = "{cite}"\n{nums}')


EC = "DS p.2, 6.5 Electrical Characteristics"


@pytest.fixture
def tbl(tmp_path, monkeypatch):
    """A part whose rows cite a synthetic datasheet: vos AGREEs, ib DISAGREEs, iq is UNSURE (two IQ lines), vn
    cites the '(continued)' page, gone cites a page the PDF lacks, aol is read by an analysis, vs is another table."""
    pdf = tmp_path / "docs" / "datasheets" / "ds.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(fx.build_pdf(fx.datasheet_pages()))
    d = tmp_path / "parts" / "TexasInstruments" / "TBL1"
    d.mkdir(parents=True)
    rows = (_row("vos", "VOS", f"{EC}, VOS", "uV", typ=10, max=35)
            + _row("ib", "IB", f"{EC}, IB", "nA", typ=0.1, max=0.9)
            + _row("iq", "IQ", f"{EC}, IQ", "mA", typ=1.2, max=2)
            + _row("vn", "VN", "DS p.3, 6.5 Electrical Characteristics (continued), VN", "nV/rtHz", typ=5)
            + _row("gone", "X", f"DS p.9, 6.5 Electrical Characteristics, X", "V", max=1)
            + _row("aol", "AOL", f"{EC}, AOL", "dB", min=100)
            + _row("vs", "VS", "DS p.1, 6.1 Absolute Maximum Ratings, VS", "V", max=6))
    (d / "component.toml").write_text(TABLE_PART.format(rows=rows))
    (d / "TBL1.kicad_mod").write_text("(footprint x)")
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.setattr(review, "find", lambda name: (d, None))
    monkeypatch.setattr(review, "part_dirs", lambda: [d])
    monkeypatch.setattr(review, "used_scores", lambda blocks=None: {"TBL1:aol": 0.5})
    return d


def test_table_title_joins_continued_pages_and_keeps_other_pdfs_apart():
    assert review.table_title("DS p.106, Table 29. Peripheral  current, MDMA") == "Table 29. Peripheral current"
    assert review.table_title("DS p.3, 6.5 Electrical Characteristics (continued), VN") == \
        "6.5 Electrical Characteristics"
    assert review.table_title("DS PDF p.3 (other.pdf), Ratings <+/-1 %>, P70") == "Ratings <+/-1 %> (other.pdf)"
    assert review.table_title("DS p.8, Table 5. SPI logic inputs (CSN, SCK, and SDI) specification, IIL (CSN)") == \
        "Table 5. SPI logic inputs (CSN, SCK, and SDI) specification"
    assert review.table_title("[[pin]] table") is None


def test_pick_table_by_title_start_at_a_word_boundary(tbl):
    title, keys = review.pick_table(tbl, "6.5")
    assert title == "6.5 Electrical Characteristics" and set(keys) == {"vos", "ib", "iq", "vn", "gone", "aol"}
    with pytest.raises(KeyError, match="no such table"):
        review.pick_table(tbl, "6.")  # not a word boundary: '6.5' and '6.1' both start with it, neither ends there
    with pytest.raises(KeyError, match="no such table"):
        review.pick_table(tbl, "Table 9")


def test_list_collapses_rows_no_analysis_uses(tbl, capsys):
    assert review.cmd_list([]) == 0
    out = capsys.readouterr().out.strip().split("\n")
    assert "1 | TBL1:aol | unreviewed | 0.5 | DS p.2, 6.5 Electrical Characteristics, AOL" in out
    assert "2 | TBL1 | 6 rows | - | not used by any analysis: not needed for release" in out
    assert out[-1] == ("3 rows due for release: 2 pins/footprint, 1 used by an analysis; "
                       "6 other rows, not used by any analysis, not needed for release")
    assert review.cmd_list(["--unused"]) == 0
    out = capsys.readouterr().out
    assert "2 | TBL1:vos | unreviewed" in out and "| 6 rows |" not in out


def test_tables_counts_and_what_a_table_mark_covers(tbl, capsys):
    assert review.cmd_tables(["TBL1"]) == 0
    out = capsys.readouterr().out.strip().split("\n")
    ec = next(ln for ln in out if "| 6.5 Electrical Characteristics |" in ln)
    assert "| 6 rows | reviewed 0 stale 0 unreviewed 6 | used 1 |" in ec
    assert "xcheck AGREE 1 DISAGREE 1 UNSURE 4 | table mark covers 3 | hash " in ec
    assert out[-1] == "TBL1: 2 tables, 7 rows; table marks would cover 4 rows"


def test_show_table_lists_rows_skips_first_and_crops_each_page(tbl, capsys):
    assert review.cmd_show(["TBL1", "--table", "6.5"]) == 0
    out = capsys.readouterr().out
    rows = review.review_rows(tbl)
    keys = review.tables_of(tbl)["6.5 Electrical Characteristics"]
    assert f'table "6.5 Electrical Characteristics"  6 rows  hash {review.table_hash(keys, rows)}' in out
    lines = [ln for ln in out.split("\n") if ln.split(" | ")[0] in keys]
    assert [ln.endswith("| MARK") for ln in lines] == [False] * 3 + [True] * 3  # skipped rows first
    assert "ib | unreviewed | IB |  | - / 0.1 / 0.9 nA | DISAGREE | SKIP: table_xcheck DISAGREE" in out
    assert "aol | unreviewed | AOL |  | 100 / - / - dB | UNSURE | SKIP: used by a block analysis" in out
    assert "gone | unreviewed | X |  | - / - / 1 V | UNSURE | SKIP: cited page not found once" in out
    for p in (2, 3):
        assert (tbl.parents[2] / "out" / "review" / "TBL1" / f"table-6-5-electrical-characteristics-p{p}.png").exists()


def test_table_mark_needs_the_shown_hash_and_marks_only_the_rows_it_may(tbl, capsys):
    rows = review.review_rows(tbl)
    h = review.table_hash(review.tables_of(tbl)["6.5 Electrical Characteristics"], rows)
    before = (tbl / "component.toml").read_text()
    assert review.cmd_mark(["TBL1", "--table", "6.5", "--hash", "000000000000", "--who", "tester"]) == 1
    assert "it changed since it was shown" in capsys.readouterr().out
    assert (tbl / "component.toml").read_text() == before
    assert review.cmd_mark(["TBL1", "--table", "6.5", "--hash", h]) == 2  # no --who
    assert review.cmd_mark(["TBL1", "--table", "6.5", "--hash", h, "--who", "tester"]) == 0
    out = capsys.readouterr().out
    states = {k: r["state"] for k, r in review.review_rows(tbl).items()}
    assert {k for k, s in states.items() if s == "reviewed"} == {"vos", "iq", "vn"}
    assert "SKIPPED TBL1:ib: table_xcheck DISAGREE" in out and "SKIPPED TBL1:aol: used by a block analysis" in out
    assert out.strip().split("\n")[-1] == ('PASS: 3 marks written for table "6.5 Electrical Characteristics"; '
                                           "3 rows left for row-by-row review, 0 already reviewed")
    h2 = review.table_hash(review.tables_of(tbl)["6.5 Electrical Characteristics"], review.review_rows(tbl))
    assert h2 == h  # marks are not part of a row's hash
    assert review.cmd_mark(["TBL1", "--table", "6.5", "--hash", h, "--who", "tester"]) == 0
    assert capsys.readouterr().out.strip().endswith("0 marks written for table \"6.5 Electrical Characteristics\"; "
                                                    "3 rows left for row-by-row review, 3 already reviewed")


def test_table_mark_without_the_datasheet_writes_nothing(tbl, capsys):
    (tbl.parents[2] / "docs" / "datasheets" / "ds.pdf").unlink()
    rows = review.review_rows(tbl)
    h = review.table_hash(review.tables_of(tbl)["6.5 Electrical Characteristics"], rows)
    assert review.cmd_mark(["TBL1", "--table", "6.5", "--hash", h, "--who", "tester"]) == 1
    assert "needs the page evidence. Nothing marked" in capsys.readouterr().out
    assert all(r["state"] == "unreviewed" for r in review.review_rows(tbl).values())


def test_mark_several_rows_writes_each_file_once(ina, capsys):
    refs = [f"INA229AIDGS:{at(ina, k)}" for k in ("footprint", "vs_abs")]
    assert review.cmd_mark([*refs, "--who", "tester"]) == 0
    rows = review_rows(ina)
    assert rows["footprint"]["state"] == rows["vs_abs"]["state"] == "reviewed"
    assert capsys.readouterr().out.strip().endswith("PASS: 2 marks written")


REQS = '''# A block's requirements: a comment that must survive a mark.

[[req]]
id = "R-ONE"
statement = "First"
limit = 1.0
unit = "V"

[[req]]
id = "R-TWO"
statement = "Second"
limit = "design:vmax"
unit = "V"
reviewed = "someone 2026-01-01 000000000000"
'''


@pytest.fixture
def blk(tmp_path, monkeypatch):
    """A block with two requirements (one with a stale mark) and no analysis."""
    d = tmp_path / "blocks" / "B1"
    d.mkdir(parents=True)
    (d / "requirements.toml").write_text(REQS)
    (d / "topology.toml").write_text('[design]\nvmax = 5.0\n[basis]\nvmax = "rail max, DESIGN CHOICE"\n')
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.setattr(review, "part_dirs", lambda: [])
    monkeypatch.setattr(review, "used_scores", lambda blocks=None: {})
    return d


def test_requirements_are_listed_due_for_release(blk, capsys):
    assert review.cmd_list([]) == 0
    out = capsys.readouterr().out.strip().split("\n")
    assert "R | B1:R-ONE | unreviewed | - | requirement: First" in out
    assert "R | B1:R-TWO | stale | - | requirement: Second" in out
    assert out[-1].startswith("2 rows due for release: 2 block requirements, 0 pins/footprint")


def test_show_requirement_resolves_its_limit(blk, capsys):
    assert review.cmd_show(["B1:R-TWO"]) == 0
    out = capsys.readouterr().out
    assert "== B1:R-TWO  stale" in out
    assert "limit: design value vmax = 5.0 (topology.toml [design]); basis: rail max, DESIGN CHOICE" in out
    assert "analysis: no analysis.py: no margin" in out
    assert review.cmd_show(["B1:R-NONE"]) == 2
    assert "no such requirement" in capsys.readouterr().out


def test_mark_requirement_writes_only_its_mark(blk, capsys):
    from eda.part import mark_state, read_toml, row_hash
    before = (blk / "requirements.toml").read_text()
    assert review.cmd_mark([f"B1:{req_at(blk, 'R-ONE')}", f"B1:{req_at(blk, 'R-TWO')}", "--who", "eng"]) == 0
    assert "PASS: 2 marks written" in capsys.readouterr().out
    text = (blk / "requirements.toml").read_text()
    assert text.startswith("# A block's requirements: a comment that must survive a mark.")
    rows = read_toml(blk / "requirements.toml")["req"]
    assert all(mark_state(r["reviewed"], row_hash(r)) == "reviewed" for r in rows)  # what eda.lc checks
    assert text.count("reviewed =") == 2 and len(text.split("\n")) == len(before.split("\n")) + 1
    # an edit to the row makes its mark stale
    (blk / "requirements.toml").write_text(text.replace('statement = "First"', 'statement = "First, edited"'))
    assert review.req_rows(blk)["R-ONE"]["state"] == "stale"


def test_a_requirement_gets_a_table_and_never_a_picture(blk, capsys):
    assert review.cmd_sheet(["B1:R-ONE"]) == 2
    assert "eda.review reqs B1:R-ONE" in capsys.readouterr().out
    assert not list(blk.parent.parent.rglob("*.png"))
    assert review.cmd_reqs(["B1"]) == 0
    out = capsys.readouterr().out.splitlines()
    h1, h2 = (review.req_rows(blk)[r]["hash"][:12] for r in ("R-ONE", "R-TWO"))
    assert out[2] == f"| 1 | R-ONE | First | 1.0 V | a number in requirements.toml | - | no analysis | {h1} |"
    assert out[3] == f"| 2 | R-TWO | Second | 5.0 V | design value: rail max, DESIGN CHOICE | - | no analysis | {h2} |"
    assert review.cmd_reqs(["B1:R-TWO"]) == 0
    assert "| 1 | R-TWO |" in capsys.readouterr().out
    assert review.cmd_reqs(["B1:R-NONE"]) == review.cmd_reqs(["B2"]) == 2
    assert review.cmd_mark([f"B1:{req_at(blk, 'R-ONE')}", "--who", "eng"]) == 0
    capsys.readouterr()
    assert review.cmd_reqs(["B1"]) == 0  # a bare block: only what is not reviewed
    assert "R-ONE" not in capsys.readouterr().out


def test_row_page_counts_on_past_numbered_pages():
    """TI prints no page number on its package pages; the cite's p.61 is the page after the numbered ones, at the same offset."""
    folder = ROOT / "parts" / "TexasInstruments" / "LM656x5-Q1"
    if review.D.check_file(str(ROOT / "docs" / "datasheets" / "lm65635-q1.pdf")):
        pytest.skip("datasheet not on this machine (eda.fetch)")
    assert review.row_page(folder, {"cite": "DS p.61, RZT0020A Example Board Layout"})[:2] == (ROOT / "docs" / "datasheets" / "lm65635-q1.pdf", 61)
    assert review.row_page(folder, {"cite": "DS p.4, Table 5-1"})[1] == 4


def test_callouts_are_the_lines_that_are_one_dimension():
    def line(*words, y=10, up=False):
        return {"words": [(10 + 20 * i, y, 28 + 20 * i, y + 8, w) for i, w in enumerate(words)]}
    page = {"lines": [line("24X", "(0.25)"), line("(R0.05)", "TYP"), line("2X", "(", "1", ")"), line("0", ".000", "PKG"),
                      line("4X", "0.625"), line("20"), line("WQFN", "-", "0.7", "mm"), line("4228518/C", "06/2022"), line("(2.1)", y=500)]}
    assert [c[0] for c in review.callouts(page)] == ["24X (0.25)", "(R0.05) TYP", "2X (1)", "0.000 PKG", "4X 0.625", "(2.1)"]
    assert [c[0] for c in review.callouts(page, (0, 0, 100, 100))][-1] == "4X 0.625"
    split = {"lines": [line("(R", "0.05", ")", "TYP")]}           # TI's DQA land page: the R stands apart from its number
    assert [c[0] for c in review.callouts(split)] == ["(R0.05) TYP"]


def test_footprint_sheet_puts_our_value_beside_each_callout():
    folder = ROOT / "parts" / "TexasInstruments" / "LM656x5-Q1"
    if not (ROOT / "docs" / "datasheets" / "lm65635-q1.pdf").is_file():
        pytest.skip("datasheet not on this machine (eda.fetch)")
    label = review.sheet_footprint(folder)[0]
    table = [ln.split(" | ") for ln in label[label.index("maker's callout | ours | our value (mm) | check") + 1:] if " | " in ln]
    by = {}
    for callout, what, value, check in table:
        by.setdefault(callout, []).append((what, value, check))
    assert by["24X (0.25)"] == [("pad width; corner pad leg width", "0.25; 0.25", "OK")]
    assert by["(R0.05) TYP"][0][1:] == ("0.05", "OK")
    assert by["3X (R0.223)"] == [("corner radius, pad 21", "0.223", "OK")]
    assert ("pad centre x in the end rows", "0.5", "OK") in by["2X (0.5)"] and ("pad centre y in the side columns", "0.5", "OK") in by["2X (0.5)"]
    assert by["(0.79)"] == [("-", "-", "not compared")]


def test_footprint_drawing_points_a_leader_at_each_radius():
    fp = ROOT / "parts" / "TexasInstruments" / "LM656x5-Q1" / "LM656x5-Q1.kicad_mod"
    pads, arcs, got = kicad.pads(fp), kicad.pad_arcs(fp), []
    sheet.footprint_image(pads, outlines=kicad.pad_outlines(fp), radii=kicad.pad_radii(fp), arcs=arcs, leaders=got)
    assert sorted(t for t, _, _ in got) == ["3X R0.223", "R0.05 TYP", "R0.1"]
    for text, num, tip in got:
        radius = float(text.split("R")[1].split()[0])
        own = next(a for p, a in zip(pads, arcs) if p[0] == num)
        assert (radius, tip) in own, (text, num)


def test_table_text_of_a_variant_with_a_quoted_name():
    """variants.toml quotes a variant name with a dash: [variant."LM65635-Q1".param.rec_iout]."""
    text = review.table_text(ROOT / "parts" / "TexasInstruments" / "LM656x5-Q1", "variant.LM65635-Q1.rec_iout")
    assert "max        = 3.5" in text


def test_mark_target_of_a_variant_with_a_quoted_name():
    from eda.part import _mark_target
    _, header, _ = _mark_target(ROOT / "parts" / "TexasInstruments" / "LM656x5-Q1", "variant.LM65635-Q1.rec_iout")
    assert header == '[variant."LM65635-Q1".param.rec_iout]'


def test_callouts_in_two_units_with_a_decimal_comma():
    """Coilcraft prints inches over mm with a decimal comma ("0.159" over "4,04"): the mm line is compared, the inch line
    says it is the same dimension."""
    folder = ROOT / "parts" / "Coilcraft" / "XAL6060"
    data = review.read_toml(folder / "component.toml")
    pdf, pn, _ = review.row_page(folder, data["param"]["land_w"])
    if pdf is None:
        pytest.skip("datasheet not on this machine (eda.fetch)")
    table = review.callout_table(folder, data, pdf, pn)
    assert "4,04 | pitch | 4.04 | OK" in table and "1,43 | pad width | 1.43 | OK" in table and "5,50 | pad length | 5.5 | OK" in table
    assert "0.159 | inch: the mm callout 4,04 under it | - | -" in table


def test_row_line_prefers_the_part_number_the_cite_names():
    """A table with one line per part: the line of the cited part number wins over the header that prints the symbol."""
    words = lambda t: {"words": [(0, 0, 1, 1, w) for w in t.split()]}  # noqa: E731
    lines = [words("Part number Inductance DCR SRF Isat Irms"), words("XAL6060-472ME_ 4.7 12.0 13.2 22 11.0 9.0 10.4"),
             words("XAL6060-682ME_ 6.8 18.90 20.80 18 9.2 7.0 9.0")]
    row = {"symbol": "Isat", "typ": 9.2, "name": "Isat", "cite": "DS p.1, specification table, XAL6060-682ME_, Isat"}
    assert [i for i, _ in review.find_row_lines(lines, row)] == [2]


def test_score_cache_key_ignores_review_marks(tmp_path):
    """A review mark changes no number, so it must not change the score cache key (docs/IMPROVEMENTS.md 27)."""
    from eda import review
    a = tmp_path / "a.toml"
    b = tmp_path / "b.toml"
    a.write_text('[param.x]\nmax = 1\n')
    b.write_text('[param.x]\nmax = 1\nreviewed = "kb1lqc 2026-12-29 abcdef123456"\n')
    assert review._unmarked(a) == review._unmarked(b)
    b.write_text('[param.x]\nmax = 2\nreviewed = "kb1lqc 2026-12-29 abcdef123456"\n')
    assert review._unmarked(a) != review._unmarked(b)


def test_printed_numbers_and_the_match_column():
    assert review._printed_numbers("VGS 5.32 7 8.48 V") == [5.32, 7.0, 8.48]
    assert review._printed_numbers("\u00b115 %") == [-15.0, 15.0]
    assert set(review._printed_numbers("-55 to 125, 1,000 h, 4,04")) >= {-55.0, 125.0, 1000.0, 4.04}
    assert review._printed_numbers("0.8-0.9") == [0.8, 0.9]  # a range, not a minus sign
    assert -0.3 in review._printed_numbers("EN to PGND \u20130.3 72 V")
    line = lambda text, **kw: {"found": "line", "text": text, "differs": [], "more": False, **kw}  # noqa: E731
    row = {"min": -0.3, "max": 72, "symbol": "VEN"}
    assert review.row_match(row, line("VEN input \u20130.3 72 V")) == "OK"
    assert review.row_match(row, line("VEN VIN = 12 V, VEN = 5 V \u20130.3 72 V")) == "OK"  # a condition is no second row
    assert review.row_match(row, line("EN \u20130.3 65 V")) == "DIFF (max)"
    assert review.row_match(row, line("VEN 72 \u20130.3 V")) == "UNSURE: numbers not in min/typ/max order"
    assert review.row_match(row, line("VEN \u20130.3 72 V VEN \u20130.3 6 V")) == "UNSURE: two rows on one line"
    assert review.row_match(row, line("x", more=True)) == "UNSURE: several lines match"
    assert review.row_match(row, line("", found="whole page")) == "UNSURE: row not located"
    cell = {"found": "exact cell", "text": "65", "differs": ["max"], "more": False}
    assert review.row_match(row, cell) == "DIFF (max)"
    assert review.short_verdict("UNSURE", "not independent: written by a script") == "not independent"
    assert review.short_verdict("UNSURE", "not checked") == "not checked"
    assert review.short_verdict("AGREE", "grid: x") == "AGREE"


def test_pins_summary_counts_matches_mismatches_and_unread():
    unread = ["row not read on the cited page"]
    assert review.pins_summary(3, ({}, {})) == "3 pins, 3 match the pin table, mismatches: none"
    got = review.pins_summary(3, ({}, {"2": ["type S, ours input"], "3": unread}))
    assert got == "3 pins, 1 match the pin table, 1 not read by the script (UNSURE: 3), mismatches: pin 2: type S, ours input"
    assert "read none of them: UNSURE" in review.pins_summary(2, ({}, {"1": unread, "2": unread}))
    assert "not run" in review.pins_summary(2, None)


def test_footprint_summary_lists_what_no_callout_checks():
    calls = ["callouts ...", "maker's callout | ours | our value (mm) | check", "-- left half", "(R0.05) TYP | corner radius, pads 1-2 | 0.05 | OK",
             "(0.79) | - | - | not compared"]
    out = review.footprint_summary(calls, [("pad_w", ["w"], "1 to 2", 1.5, "OK")], [0.05, 0.1], True, "VERIFIED", [])
    assert "| (R0.05) TYP | corner radius, pads 1-2 | 0.05 | OK |" in out and "| pad_w | w | 1 to 2 | 1.5 | OK |" in out
    assert out[-1] == "callouts not compared: (0.79); corner radii of ours that no callout prints (mm): 0.1"
    assert "no callout read" in review.footprint_summary([], [], [], True, "VERIFIED", [])[0]


def _drawing(monkeypatch, tmp_path, rows):
    """A page that prints only the letters (and one stray "1.2" of its table), and a two-pad footprint."""
    words = lambda y, *ts: {"words": [(20 * i, y, 20 * i + 8, y + 8, t) for i, t in enumerate(ts)]}  # noqa: E731
    page = {"w": 600, "h": 800, "lines": [words(100, "a", "b"), words(200, "1.2")]}
    monkeypatch.setattr(review, "pdf_info", lambda pdf: {"pages": [page]})
    monkeypatch.setattr(review, "row_page", lambda folder, row: ("x.pdf", 1, None))
    monkeypatch.setattr(kicad, "measure", lambda fp, tol: ({"pad_gap": 2.2, "pad_w": 1.5}, {}))
    monkeypatch.setattr(kicad, "pads", lambda fp: [])
    monkeypatch.setattr(kicad, "arc_radii", lambda fp: [])
    (tmp_path / "f.kicad_mod").write_text("")
    return {"part": {"kicad_footprint": "f.kicad_mod"}, "land": {"pad_gap": "land_a", "pad_w": "land_b"}, "param": rows}


def test_a_letter_only_drawing_takes_its_callouts_from_the_land_rows(tmp_path, monkeypatch):
    row = lambda sym, lo, hi: {"symbol": sym, "min": lo, "max": hi, "cite": f"DS p.1, 2. Land Dimensions, 3.2x2.5, {sym}"}  # noqa: E731
    data = _drawing(monkeypatch, tmp_path, {"land_a": row("a", 2.0, 2.4), "land_b": row("b", 1.0, 1.2)})
    out = review.callout_table(tmp_path, data, "x.pdf", 1)
    assert out[2:] == ["a = 2 to 2.4 | gap between pads | 2.2 | OK", "b = 1 to 1.2 | pad width | 1.5 | DIFF"]
    data["param"]["land_b"]["symbol"] = ""  # not a letter drawing: the numbers on the page are read as before
    assert review.callout_table(tmp_path, data, "x.pdf", 1)[-1] == "1.2 | - | - | not compared"


# ---------------------------------------------------------------- next and preflight

def queue(tmp_path, monkeypatch, text):
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs" / "review_queue.toml").write_text(text)
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.setattr(review, "used_scores", lambda blocks=None: {})


def fake_rows(monkeypatch, tmp_path, refs):
    """ranked() over made-up refs; a part's folder is its name."""
    monkeypatch.setattr(review, "find", lambda name: (tmp_path / name, None))
    monkeypatch.setattr(review, "ranked", lambda folders, scores, everything=False: [
        (0 if r.split(":")[1] in ("pins", "footprint") else 1, r, "unreviewed", "", None)
        for f in folders for r in refs if r.split(":")[0] == f.name])
    monkeypatch.setattr(review.F, "needs", lambda folder: [])


def test_next_gives_the_whole_part_then_six_rows_at_a_time(tmp_path, monkeypatch, capsys):
    queue(tmp_path, monkeypatch, 'who = "me"\n[[item]]\npart = "A"\n[[item]]\npart = "B"\n')
    refs = ["B:footprint", "B:pins"] + [f"B:r{i}" for i in range(8)]
    fake_rows(monkeypatch, tmp_path, refs)
    assert review.cmd_next([]) == 0
    out = capsys.readouterr().out
    assert "item 2 of 2, part B (who: me)" in out and "batch: B:pins B:footprint B:r0 B:r1 B:r2 B:r3 B:r4 B:r5\n" in out
    assert "left in the queue: 10 rows, 0 requirements" in out
    assert review.batches_of(review.due_rows([tmp_path / "B"], {}))[1:] == [["B:r6", "B:r7"]]


def test_next_takes_a_blocks_parts_before_its_requirements(tmp_path, monkeypatch, capsys):
    queue(tmp_path, monkeypatch, '[[item]]\nblock = "Blk"\nraise = ["ask this"]\n')
    (tmp_path / "blocks" / "Blk").mkdir(parents=True)
    (tmp_path / "blocks" / "Blk" / "topology.toml").write_text("")
    fake_rows(monkeypatch, tmp_path, ["P:r1"])
    monkeypatch.setattr(review, "parts_used_by", lambda block=None, board=None: [tmp_path / "P"])
    reqs = [(f"Blk:R{i}", "unreviewed", "s") for i in range(7)]
    monkeypatch.setattr(review, "req_list_rows", lambda block=None, everything=False: reqs)
    assert review.cmd_next([]) == 0
    out = capsys.readouterr().out
    assert "show: .venv/bin/python -m eda.review sheet P:r1" in out and "- ask this" in out
    fake_rows(monkeypatch, tmp_path, [])
    assert review.cmd_next([]) == 0
    out = capsys.readouterr().out
    assert "show: .venv/bin/python -m eda.review reqs Blk:R0 Blk:R1 Blk:R2 Blk:R3 Blk:R4\n" in out


def test_next_shows_how_far_the_queue_is(tmp_path, monkeypatch, capsys):
    queue(tmp_path, monkeypatch, '[[item]]\npart = "A"\n')
    fake_rows(monkeypatch, tmp_path, ["A:r1"])
    monkeypatch.setattr(review, "ranked", lambda folders, scores, everything=False: [
        (1, f"A:r{i}", "reviewed" if i else "unreviewed", "", None) for i in range(4 if everything else 1)])
    assert review.cmd_next([]) == 0
    out = capsys.readouterr().out
    assert out.startswith("progress: [" + "#" * 22 + "-" * 8 + "] 75% (3 of 4 reviewed)\n")
    assert review.progress_line(0, 0, width=4) == "progress: [####] 100% (0 of 0 reviewed)"


def test_next_without_a_queue_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(review, "ROOT", tmp_path)
    assert review.cmd_next([]) == 2 and "FAIL: no docs/review_queue.toml" in capsys.readouterr().out


def test_classify_sheet_summaries():
    ok = ("row", "1", "1", "OK", "AGREE", "line")
    assert review.classify("line found: 'x'", ok, []) == ("READY", "")
    bad = ("row", "1", "-", "UNSURE: row not located", "DISAGREE", "not found")
    assert review.classify("", bad, []) == ("LOOK", "match UNSURE: row not located; xcheck DISAGREE; not found")
    assert review.classify("", ("pins", "8 pins, 8 match the pin table, mismatches: none"), [])[0] == "READY"
    assert review.classify("", ("pins", "2 pins, the script's pin-table check read none of them: UNSURE"), [])[0] == "LOOK"
    clean = ["| 1.0 | pad width | 1 | OK |", "", "land check: VERIFIED",
             "callouts not compared: none; corner radii of ours that no callout prints (mm): none"]
    assert review.classify("", ("footprint", clean), []) == ("READY", "")
    open_ = ["| 1.2 | - | - | not compared |", "land check: VERIFIED",
             "callouts not compared: 1.2; corner radii of ours that no callout prints (mm): 0.05"]
    assert review.classify("", ("footprint", open_), []) == (
        "LOOK", "callouts not compared: 1.2; radii no callout prints (mm): 0.05")


def test_preflight_reports_tool_errors_and_missing_pdfs_and_goes_on(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.setattr(review, "used_scores", lambda blocks=None: {})
    fake_rows(monkeypatch, tmp_path, ["P:r1", "P:r2", "P:r3"])
    monkeypatch.setattr(review.F, "needs", lambda folder: [("docs/datasheets/a.pdf", "u", "")])
    monkeypatch.setattr(review.F, "fetch_one", lambda *a: ("NEEDS UPLOAD", "refused"))
    monkeypatch.setattr(review, "resolve", lambda ref: (tmp_path / "P", ref.split(":")[1]))
    monkeypatch.setattr(review, "missing_pdf", lambda folder, key: "a.pdf" if key == "r3" else None)

    def item(folder, key):
        if key == "r1":
            raise ValueError("boom")
        return ["label"], (1, 1, bytearray(3)), "line found: 'x'", ("row", "1", "1", "OK", "AGREE", "line"), ""
    monkeypatch.setattr(review, "sheet_item", item)
    monkeypatch.setattr(review, "sheet_blocks", lambda n, label, img: [img])
    monkeypatch.setattr(review, "write_sheet", lambda *a: None)
    assert review.cmd_preflight(["P"]) == 1
    out = capsys.readouterr().out
    assert "TOOL P:r1: ValueError: boom" in out and "NEEDS UPLOAD P:a.pdf: refused" in out
    assert out.splitlines()[-1] == "PREFLIGHT: 1 READY, 0 LOOK, 1 TOOL, 1 NEEDS UPLOAD"
    assert "READY P:r2" in (tmp_path / "out" / "review" / "preflight.md").read_text()


def test_a_check_takes_no_mark_and_is_never_due(blk, capsys):
    """A row with kind = "check" (a part within its own rating) is computed and gated, but never listed, shown or marked for review."""
    (blk / "requirements.toml").write_text((blk / "requirements.toml").read_text()
                                           + '\n[[req]]\nid = "C-ONE"\nkind = "check"\nstatement = "Rating"\nlimit = 1.0\nunit = "V"\n')
    assert "C-ONE" not in review.req_rows(blk)
    assert review.cmd_list([]) == 0
    assert "C-ONE" not in capsys.readouterr().out
    assert review.cmd_show(["B1:C-ONE"]) == 2
    assert "is a check or specification" in capsys.readouterr().out
    assert review.cmd_mark(["B1:C-ONE@000000000000", "--who", "eng"]) != 0
    assert "reviewed =" not in (blk / "requirements.toml").read_text().split("C-ONE")[1]


def test_ours_names_the_symbol_and_conditions():
    # DP83826's timing table prints T1 under MII and again under SMI timing: the row must say which line it is
    row = {"symbol": "T1", "conditions": "SMI Timing", "min": 0, "max": 13, "unit": "ns"}
    assert review.ours_text(row) == "T1 (SMI Timing): 0 / - / 13 ns"
    assert review.ours_text({"typ": 1, "unit": "pF"}) == "- / 1 / - pF"


def test_column_check_places_each_number_under_its_header():
    # each number goes to the MIN, TYP or MAX header nearest it on the page; a condition column left of MIN is not read
    head = [(100, 0, 110, 8, "PARAMETER"), (200, 0, 215, 8, "MIN"), (250, 0, 265, 8, "TYP"), (300, 0, 315, 8, "MAX")]
    line = [(10, 20, 20, 28, "T1"), (120, 20, 135, 28, "25"), (203, 20, 210, 28, "0"), (303, 20, 312, 28, "13"), (330, 20, 340, 28, "ns")]
    assert review.column_check(head, line, {"min": 0, "max": 13}) == "OK (columns)"
    assert review.column_check(head, line, {"typ": 0, "max": 13}) == "DIFF (columns: min, typ)"
    assert review.column_check(head[:3], line, {"min": 0, "max": 13}) is None       # no MAX header: undecided
