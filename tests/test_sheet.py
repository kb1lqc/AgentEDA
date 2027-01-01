"""eda.sheet raster helpers and eda.review sheet: one labelled picture of rows over their datasheet lines."""

import shutil
import struct
import sys
import zlib

from eda import review, sheet as S
from eda.part import ROOT

sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
import phase3b_pdf as fx  # noqa: E402


def read_png(path):
    """(w, h, rgb) of a PNG this module wrote (8-bit RGB, filter 0)."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    i, idat, w, h = 8, b"", 0, 0
    while i < len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        kind, body = data[i + 4:i + 8], data[i + 8:i + 8 + n]
        if kind == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
        if kind == b"IDAT":
            idat += body
        i += 12 + n
    raw = zlib.decompress(idat)
    return w, h, b"".join(raw[y * (w * 3 + 1) + 1:(y + 1) * (w * 3 + 1)] for y in range(h))


def test_png_round_trip_stack_and_outline(tmp_path):
    a, b = S.blank(4, 2, (10, 20, 30)), S.blank(2, 3, (0, 0, 0))
    img = S.stack([a, b], gap=1)
    assert img[:2] == (4, 6)
    S.outline(img, (0, 0, 3, 5), t=1)
    S.write_png(tmp_path / "x.png", img)
    w, h, px = read_png(tmp_path / "x.png")
    assert (w, h) == (4, 6) and px == bytes(img[2])
    assert px[0:3] == bytes(S.RED)  # the outline's corner
    assert px[(2 * 4 + 1) * 3:(2 * 4 + 1) * 3 + 3] == bytes(S.GREY)  # the gap row, inside the outline
    assert px[(3 * 4 + 3) * 3 - 3:(3 * 4 + 3) * 3] == bytes(S.WHITE)  # right of the narrow image: white


def test_ppm_reader_skips_comments():
    assert S.read_ppm(b"P6\n# c\n2 1\n255\n" + bytes(6)) == (2, 1, bytearray(6))


def test_text_and_footprint_render():
    t = S.text_image(["1  X:vos", "stored: - / 10 / 35 uV"], 600)
    assert t[0] == 600 and t[1] > 20 and min(t[2]) < 100  # some dark text pixels
    fp = S.footprint_image([("1", -1.0, 0.0, 0.6, 0.9), ("2", 1.0, 0.0, 0.6, 0.9)])
    assert fp[0] == 1000 and fp[1] > 50 and S.footprint_image([]) is None


def test_the_land_drawing_is_found_by_its_own_numbers():
    line = lambda *ws: {"words": [(x, y, x + 10, y + 8, t) for x, y, t in ws]}  # noqa: E731
    page = {"w": 600, "h": 800, "lines": [line((50, 50, "0.5"), (400, 90, "2.8")), line((300, 500, "(0.50)"), (340, 520, "2,8"), (320, 560, "[5.2]"))]}
    box, words = review.land_area(page, [0.5, 2.8, 5.2])
    assert sorted(w[:2] for w in words) == [(300, 500), (320, 560), (340, 520)] and box == (240, 440, 410, 628)
    assert review.land_area(page, [0.5, 2.8, 9.9]) is None  # one of three is not printed
    assert len(review.land_area(page, [0.5, 2.8, 5.2, 9.9])[1]) == 3
    assert review.land_area({**page, "lines": [line((50, 50, "0.5"), (500, 700, "2.8"))]}, [0.5, 2.8]) is None  # too far apart


def test_the_pinout_drawing_is_the_one_page_with_every_pin():
    page = lambda *ts: {"w": 600, "h": 800, "lines": [{"words": [(100, 100 + 20 * i, 130, 108 + 20 * i, t) for i, t in enumerate(ts)]}]}  # noqa: E731
    pins = [{"number": n, "name": m} for n, m in (("1", "PA0"), ("2", "VSS"), ("3", "VSS"))]
    full, part = page("1", "2", "3", "PA0", "VSS", "VSS"), page("1", "2", "3", "PA0", "VSS")
    assert review.pinout_page([part, full], pins) == (2, (75, 135, 155, 233))
    assert review.pinout_page([part], pins) is None        # a second VSS is not printed
    assert review.pinout_page([full, full], pins) is None  # two pages fit: never a guess


def test_a_side_of_the_pinout_puts_each_pin_beside_the_makers():
    w = lambda x, y, t, h=6: (x, y, x + 10, y + h, t)  # noqa: E731
    page = {"w": 600, "h": 800, "lines": [{"words": [w(60, 100, "PA0"), w(80, 100, "1"), w(60, 108, "PB9"), w(80, 108, "2"),
                                                     w(100, 140, "3"), w(100, 160, "VSS", 14), w(400, 700, "1")]}]}
    pins = [{"number": n, "name": m} for n, m in (("1", "PA0"), ("2", "PA1"), ("3", "VSS"))]
    turned, strip, rows = review.pin_side(page, (0, 0, 300, 300), pins[:2])
    assert not turned and strip == (54, 94, 96, 120) and [(p["name"], seen) for p, _, seen in rows] == [("PA0", "PA0"), ("PA1", "PB9")]
    assert review.pin_side(page, (0, 0, 300, 300), pins) is None  # round a corner
    assert review.pin_side(page, (0, 0, 600, 800), pins[:2]) is None  # "1" is printed twice


def test_pin_table_rows_are_read_between_their_ruling_lines():
    from eda.extract import pin_grid as P
    w = lambda x, y, t: (x, y, x + 20, y + 8, t)  # noqa: E731
    xs, ys = (0, 40, 80, 140, 180, 220, 400), (0, 30, 60, 100, 130)
    rules = ([(y, 0, 400) for y in ys], [(x, 0, 130) for x in xs])
    words = [w(8, 10, "LQFP100"), w(48, 10, "LQFP144"), w(100, 10, "name"), w(150, 10, "type"), w(190, 10, "structure"), w(280, 10, "Functions"),
             w(8, 40, "1"), w(48, 40, "2"), w(100, 40, "PA0"), w(150, 40, "I/O"), w(190, 40, "FT_h"), w(280, 40, "ADC1_INP16,"),
             w(8, 78, "2"), w(48, 78, "3"), w(100, 72, "PC2_C(2)"), w(150, 68, "AN"), w(150, 84, "A"), w(190, 78, "TT_a"), w(280, 64, "WKUP2,"), w(280, 88, "ADC3_INP0"),
             w(8, 110, "-"), w(48, 110, "4"), w(100, 110, "VSS"), w(150, 110, "S"), w(190, 110, "-"), w(280, 110, "-")]
    rows = P.page_rows(words, rules, "LQFP144")
    assert {k: (r["name"], r["type"], r["structure"]) for k, r in rows.items()} == {
        "2": ("PA0", "I/O", "FT_h"), "3": ("PC2_C", "ANA", "TT_a"), "4": ("VSS", "S", "-")}
    pin = lambda n, name, kind, text: {"number": n, "name": name, "type": kind, "function": text}  # noqa: E731
    pins = [pin("2", "PA0", "bidirectional", "I/O structure FT_h. ADC1_INP16, WKUP2"), pin("3", "PC2_C", "bidirectional", "I/O structure TT_h. ADC3_INP0"),
            pin("4", "VSS", "power_in", "Ground"), pin("5", "VDD", "power_in", "Supply")]
    _, bad = P.check(pins, "LQFP144 (20 x 20 mm)", lambda p: 1, lambda n: words, lambda n: rules)
    assert bad == {"2": ["WKUP2 not in this row"], "3": ["type ANA, ours bidirectional", "I/O structure TT_a, ours TT_h"], "5": ["row not read on the cited page"]}
    assert P.page_rows(words, rules, "TFBGA100") == {}
    assert P.differences(pin("4", "VSS", "power_in", "I/O structure S. TRACECLK"), rows["4"]) == ["I/O structure -, ours S", "TRACECLK not in this row"]


def test_a_row_is_found_by_its_cells_in_a_table_with_merged_labels():
    from eda.extract import grid as G
    w = lambda x, y, t: (x, y, x + 12, y + 8, t)  # noqa: E731
    xs, ys = (0, 50, 110, 150, 190, 230), (20, 40, 60, 80)
    rules = ([(y, 0, 230) for y in (20, 40, 80)] + [(60, 50, 230)], [(x, 20, 80) for x in xs])
    title = [w(60, 5, "Table"), w(75, 5, "4."), w(90, 5, "Supplies")]
    words = [w(10, 26, "Symbol"), w(60, 26, "Conditions"), w(120, 26, "Min"), w(160, 26, "Max"), w(200, 26, "Unit"), w(10, 56, "VUSB"),
             w(55, 46, "USB"), w(80, 46, "used"), w(120, 46, "3.0"), w(160, 46, "3.6"), w(200, 46, "V"),
             w(55, 66, "USB"), w(70, 66, "not"), w(90, 66, "used"), w(120, 66, "0"), w(160, 66, "3.6"), w(200, 66, "V")]
    lines = [{"words": title}] + [{"words": [x for x in words if x[1] == y]} for y in (26, 46, 56, 66)]
    row = {"min": 3.0, "max": 3.6, "cite": "DS p.1, Table 4. Supplies, VUSB, USB used", "conditions": "USB used", "name": "Supply"}
    at = G.locate(row, title + words, lines, rules)
    assert [c["box"] for c in at["values"]] == [(110, 40, 150, 60), (150, 40, 190, 60)] and not at["differs"] and at["head"] == 40
    assert {"VUSB", "USB used"} <= {c["text"] for c in at["labels"]}
    low = G.locate({**row, "min": 2.5, "cite": "DS p.1, Table 4. Supplies, VUSB, not used", "conditions": ""}, title + words, lines, rules)
    assert low["values"][0]["text"] == "0" and low["differs"] == ["min"]  # the cited cell is shown, and said to differ
    assert G.locate({**row, "cite": "DS p.1, Table 5. Other, VUSB"}, title + words, lines, rules) is None


def test_formula_and_plus_minus_cells_are_found():
    from eda.extract import grid as G
    assert G.formula("0.47V + DD (2) 0.25") == G.formula("0.47 x VDD + 0.25") != G.formula("0.7 x VDD") == G.formula("0.7V DD(1)")
    assert G.formula("350") is None and G.formula("see note") is None
    w = lambda x, y, t: (x, y, x + 12, y + 8, t)  # noqa: E731
    rules = ([(y, 0, 230) for y in (20, 40, 60, 80, 100)], [(x, 20, 100) for x in (0, 50, 110, 150, 190, 230)])
    title = [w(60, 5, "Table"), w(75, 5, "4."), w(90, 5, "Levels")]
    body = [("VIL", "all", "-", "0.3VDD(1)", "V"), ("VIL", "all", "-", "0.4VDD-0.1", "V"), ("Ilkg", "FT_u", "-", "+/-350", "nA")]
    words = [w(x, 26, t) for x, t in zip((10, 60, 120, 160, 200), ("Symbol", "Conditions", "Min", "Max", "Unit"))]
    words += [w(x, 46 + 20 * i, t) for i, r in enumerate(body) for x, t in zip((10, 60, 120, 155, 200), r)]
    lines = [{"words": title}] + [{"words": [x for x in words if x[1] == y]} for y in (26, 46, 66, 86)]
    see = lambda row: [c["text"] for c in (G.locate({"name": "", **row}, title + words, lines, rules) or {"values": []})["values"]]  # noqa: E731
    assert see({"text": "0.3 x VDD", "cite": "DS p.1, Table 4. Levels, VIL, all"}) == ["0.3VDD(1)"]
    assert see({"min": -350.0, "max": 350.0, "cite": "DS p.1, Table 4. Levels, Ilkg, FT_u"}) == ["+/-350"]


def test_the_sheet_prints_every_kind_of_stored_limit():
    from eda.review import fmt_values
    assert fmt_values({"min": 3.0, "max": 3.6, "unit": "V"}) == "3.0 / - / 3.6 V"
    assert fmt_values({"text": "0.7 x VDD", "unit": "V"}) == "0.7 x VDD   (unit V)"
    assert fmt_values({"min": -0.4, "min_ref": "VDD", "unit": "V"}) == "VDD -0.4 / - / - V"


def test_rotate_and_beside():
    img = (2, 1, bytearray((1, 1, 1, 2, 2, 2)))
    assert S.rotate_cw(img) == (1, 2, bytearray((1, 1, 1, 2, 2, 2)))
    assert S.rotate_cw(S.rotate_cw(img)) == (2, 1, bytearray((2, 2, 2, 1, 1, 1)))
    assert S.beside(img, S.blank(1, 2, (9, 9, 9))) == (3, 2, bytearray((1, 1, 1, 2, 2, 2, 9, 9, 9) + S.WHITE * 2 + (9, 9, 9)))


def synthetic(tmp_path, monkeypatch):
    pdf = tmp_path / "docs" / "datasheets" / "ds.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(fx.build_pdf(fx.datasheet_pages()))
    d = tmp_path / "parts" / "TexasInstruments" / "X"
    d.mkdir(parents=True)
    (d / "component.toml").write_text(
        '[part]\nvalue = "X"\nmanufacturer = "Texas Instruments"\ndatasheet_file = "docs/datasheets/ds.pdf"\n'
        '[param.vos]\nname = "Input offset voltage"\nsymbol = "VOS"\nkind = "electrical"\nscope = "25C"\n'
        'unit = "uV"\nconditions = ""\ncite = "DS p.2, 6.5 Electrical Characteristics, VOS"\ntyp = 10\nmax = 35\n'
        '[param.ghost]\nname = "Not printed anywhere"\nsymbol = "ZZQ"\nkind = "electrical"\nscope = "25C"\n'
        'unit = "V"\nconditions = ""\ncite = "DS p.2, 6.5 Electrical Characteristics, ZZQ"\ntyp = 98765\n'
        '[[pin]]\nnumber = "1"\nname = "OUT"\ntype = "output"\nfunction = "out"\n'
        'cite = "DS p.4, 5 Pin Configuration and Functions, Pin Functions, OUT"\n')
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.setattr(review, "find", lambda name: (d, None))
    review._PDFS.clear()
    review._CHECKS.clear()
    return d


def test_sheet_finds_the_row_line_and_writes_one_picture(tmp_path, monkeypatch, capsys):
    d = synthetic(tmp_path, monkeypatch)
    hashes = {k: review.review_rows(d)[k]["hash"][:12] for k in ("vos", "ghost", "pins")}
    assert review.cmd_sheet(["X:vos", "X:ghost", "X:pins"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("1 | X:vos | line found: 'VOS Input offset voltage - 10 35")
    assert out[1].startswith("2 | X:ghost | row line not found;")
    assert out[2].startswith("3 | X:pins | pin table: p.4")
    assert out[3] == "sheet: out/review/sheet-x-1.png"
    assert out[5] == "| # | Ref | ours | datasheet | match | xcheck | found | hash |"
    assert out[7].startswith("| 1 | X:vos | VOS: - / 10 / 35 uV | VOS Input offset voltage")
    assert out[7].endswith(f"| line | {hashes['vos']} |")
    assert out[8].startswith("| 2 | X:ghost | ") and "| UNSURE: row not located |" in out[8]
    assert out[8].endswith(f"| not found | {hashes['ghost']} |")
    assert out[10] == f"#3 X:pins@{hashes['pins']}: 1 pins, the script's pin-table check read none of them: UNSURE, compare every pin by eye"
    w, h, px = read_png(tmp_path / "out" / "review" / "sheet-x-1.png")
    assert w >= 1200 and h > 300 and bytes(S.RED) in px  # the found line is outlined


def test_sheet_of_an_unknown_row_fails_without_a_traceback(tmp_path, monkeypatch, capsys):
    synthetic(tmp_path, monkeypatch)
    assert review.cmd_sheet(["X:nope"]) == 2
    assert capsys.readouterr().out.startswith("FAIL: X:nope: no such row")
    assert review.cmd_show(["X:nope"]) == 2


def test_a_row_without_its_page_gets_no_picture(tmp_path, monkeypatch, capsys):
    synthetic(tmp_path, monkeypatch)
    next(tmp_path.rglob("ds.pdf")).unlink()
    assert review.cmd_sheet(["X:vos"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("1 | X:vos | NO PICTURE: ") and "sheet:" not in out
    assert not list(tmp_path.rglob("sheet-*.png"))


def test_rows_go_six_to_a_picture(tmp_path, monkeypatch, capsys):
    synthetic(tmp_path, monkeypatch)
    assert review.cmd_sheet(["X:vos"] * 7 + ["--name", "Big Batch"]) == 0
    out = capsys.readouterr().out
    assert "sheet: out/review/sheet-big-batch-1.png" in out and "sheet: out/review/sheet-big-batch-2.png" in out


def test_a_stored_number_printed_only_as_a_test_condition_is_unsure():
    def line(text):
        return {"found": "line", "text": text, "differs": [], "more": False}
    row = {"typ": 25, "max": 40, "conditions": "TA = 25 degC"}
    text = "IQ Quiescent current VIN = 12 V, TA = 25 degC 30 40 uA"
    assert review.row_match(row, line(text)) == "UNSURE: number also a condition"  # typ 25 was "OK" from the condition
    assert review.row_match({"typ": 12}, line("IQ at VIN = 12 V 30 uA")) == "UNSURE: number also a condition"
    assert review.row_match({"typ": 25}, line("IQ 25 degC 30 uA") | {}) == "OK"  # no condition stated: as before
    assert review.row_match({"typ": 25, "conditions": "25 degC"}, line("IQ 25 degC 30 uA")) == "UNSURE: number also a condition"
    assert review.row_match({"typ": 30, "max": 40, "conditions": "TA = 25 degC"}, line(text)) == "OK"
    assert review.row_match({"typ": 25, "conditions": "TA = 25 degC"}, line("IQ TA = 25 degC 25 uA")) == "OK"  # in the value column too


def test_a_one_package_pin_table_is_read_by_its_name_and_no_columns():
    from eda.extract import pin_grid as P
    w = lambda x, y, t: (x, y, x + 20, y + 8, t)  # noqa: E731
    xs, ys = (0, 60, 100, 180, 400), (0, 30, 60, 90, 120, 150)
    rules = ([(y, 0, 400) for y in ys], [(x, 0, 150) for x in xs])
    words = [w(8, 10, "NAME"), w(70, 10, "NO"), w(110, 10, "TYPE"), w(140, 10, "(1)"), w(200, 10, "DESCRIPTION"),
             w(8, 40, "MDIO"), w(70, 40, "11"), w(110, 34, "Reset:"), w(135, 34, "I,"), w(150, 34, "PU"), w(110, 46, "Active:"), w(135, 46, "I/O,"),
             w(150, 46, "PU"), w(200, 40, "There"), w(225, 40, "is"), w(240, 40, "no"), w(260, 40, "minimum"),
             w(8, 64, "RX_DV/"), w(8, 76, "CRS_DV"), w(70, 70, "18"), w(110, 64, "Active:"), w(135, 64, "O"), w(110, 76, "Strap10"),
             w(8, 100, "IN\u2013"), w(70, 100, "4"), w(110, 100, "A"),
             w(8, 130, "FLT"), w(70, 130, "5"), w(110, 130, "O")]
    rows = P.page_rows(words, rules, None)
    assert {k: (r["name"], r["type"], r["structure"]) for k, r in rows.items()} == {
        "11": ("MDIO", "I/O", None), "18": ("RX_DV/CRS_DV", "O", None), "4": ("IN\u2013", "A", None), "5": ("FLT", "O", None)}
    pin = lambda n, name, kind: {"number": n, "name": name, "type": kind, "function": "NEEDS CLAUDE TYPE"}  # noqa: E731
    pins = [pin("11", "MDIO", "bidirectional"), pin("18", "RX_DV/CRS_DV", "bidirectional"), pin("4", "IN-", "passive"),
            pin("5", "~{FLT}", "open_collector"), pin("6", "VDD", "power_in")]
    _, bad = P.check(pins, "VQFN-32 (RHB), 5 x 5 mm", lambda p: 1, lambda n: words, lambda n: rules)
    assert bad == {"18": ["type O, ours bidirectional"], "6": ["row not read on the cited page"]}
