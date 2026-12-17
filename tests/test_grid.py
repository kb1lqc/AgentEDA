"""eda.extract.grid: ruled grid tables (merged label cells, Typ/Max column groups) read through table_xcheck."""

import sys

import pytest

from eda.extract import grid as G
from eda.extract import table_xcheck as T
from eda.part import ROOT

sys.path.insert(0, str(ROOT / "tests" / "fixtures"))
import phase3b_pdf as fx  # noqa: E402

# x of the column rules: Symbol | Conditions | f (MHz) | Typ | Max TJ=25 | Max TJ=125 | Unit
X = [40, 90, 160, 220, 280, 340, 400, 450]
DATA = [  # (row top, VOS group, f, typ, max 25, max 125)
    (140, "VOS0", "400", "90", "110", "170"), (160, "VOS0", "300", "70", "84", "150"),
    (180, "VOS1", "300", "60", "74", "130"), (200, "VOS1", "200", "42", "53", "140")]


def grid_pdf(second_table=True):
    t = [(150, 80, 10, "Table 7. Supply current in Run mode"),
         (45, 114, 8, "Symbol"), (95, 114, 8, "Conditions"), (165, 114, 8, "f (MHz)"), (235, 114, 8, "Typ"),
         (330, 114, 8, "Max(2)"), (410, 114, 8, "Unit"), (284, 134, 8, "TJ = 25 \xb0C"), (344, 134, 8, "TJ = 125 \xb0C"),
         (50, 184, 8, "IDD"), (100, 174, 8, "VOS0"), (100, 214, 8, "VOS1"), (415, 184, 8, "mA"), fx.footer(1)]
    for top, _vos, f, typ, m25, m125 in DATA:
        t += [(170, top + 14, 8, f), (235, top + 14, 8, typ), (295, top + 14, 8, m25), (355, top + 14, 8, m125)]
    h = [(1, 40, 100, 450, 0), (1, 280, 120, 400, 0), (1, 40, 140, 450, 0), (1, 160, 160, 400, 0),
         (1, 90, 180, 400, 0), (1, 160, 200, 400, 0), (1, 40, 220, 450, 0)]
    v = [(1, x, 120 if x == 340 else 100, 220, 0) for x in X]
    if second_table:  # Table 8 below: a Min/Typ/Max table with gray (0.5) rules; VTH spans two condition rows
        t += [(150, 300, 10, "Table 8. Thresholds"), (45, 334, 8, "Symbol"), (95, 334, 8, "Conditions"),
              (235, 334, 8, "Min"), (295, 334, 8, "Typ"), (355, 334, 8, "Max"), (410, 334, 8, "Unit"),
              (50, 364, 8, "VTH"), (95, 354, 8, "Rising"), (95, 374, 8, "Falling"), (235, 354, 8, "1.1"),
              (295, 354, 8, "1.2"), (355, 354, 8, "1.3"), (235, 374, 8, "0.9"), (355, 374, 8, "1.0"), (415, 364, 8, "V")]
        h += [(1, 40, 320, 450, 0.5), (1, 40, 340, 450, 0.5), (1, 90, 360, 400, 0.5), (1, 40, 380, 450, 0.5)]
        v += [(1, x, 320, 380, 0.5) for x in (40, 90, 220, 280, 340, 400, 450)]
    return fx.build_pdf([t], rules=h, vrules=v)


def row(key, cite, unit="mA", conditions="", **vals):
    nums = "".join(f"{k} = {v}\n" for k, v in vals.items())
    return (f'\n[param.{key}]\nname = "n"\nsymbol = "IDD"\nkind = "electrical"\nscope = "25C"\nunit = "{unit}"\n'
            f'conditions = "{conditions}"\ncite = "{cite}"\n{nums}')


C7 = "DS p.1, Table 7. Supply current in Run mode"
ROWS = {  # key: (row text, expected status, expected reason start)
    "typ_vos0_300": (row("typ_vos0_300", f"{C7}, row VOS0 300 MHz", conditions="VOS0; f 300 MHz", typ=70),
                     "AGREE", "grid: one cell per stored column"),
    "max25_vos1_200": (row("max25_vos1_200", f"{C7}, row VOS1 200 MHz, Max TJ = 25 degC",
                           conditions="VOS1; f 200 MHz; TJ = 25 degC", max=53), "AGREE", "grid: one cell"),
    "max125_vos0_400": (row("max125_vos0_400", f"{C7}, row VOS0 400 MHz, Max TJ = 125 degC",
                            conditions="VOS0; f 400 MHz; TJ = 125 degC", max=170), "AGREE", "grid: one cell"),
    "typ_wrong": (row("typ_wrong", f"{C7}, row VOS1 300 MHz", conditions="VOS1; f 300 MHz", typ=61),
                  "DISAGREE", "grid: TYP cell prints 60, committed 61"),
    "typ_ambiguous": (row("typ_ambiguous", f"{C7}, row 300 MHz", conditions="f 300 MHz", typ=70),
                      "UNSURE", "grid: 2 TYP cells match the cite"),
    "max_unsaid": (row("max_unsaid", f"{C7}, row VOS0 300 MHz, Max", conditions="VOS0; f 300 MHz", max=84),
                   "UNSURE", "grid: 0 MAX cells match the cite"),
    "typ_unit": (row("typ_unit", f"{C7}, row VOS1 200 MHz", unit="uA", conditions="VOS1; f 200 MHz", typ=42),
                 "UNSURE", "grid: printed unit 'mA' differs"),
    "vth_rise": (row("vth_rise", "DS p.1, Table 8. Thresholds, VTH, Rising", unit="V", min=1.1, typ=1.2, max=1.3),
                 "AGREE", "grid: one cell"),  # VTH is on the Falling line's y: the line reader cannot place it
    "vth_fall_lacks_typ": (row("vth_fall_lacks_typ", "DS p.1, Table 8. Thresholds, VTH, Falling", unit="V", min=0.9,
                               max=1.0), "AGREE", "grid: one cell"),
    "vth_fall_wrong": (row("vth_fall_wrong", "DS p.1, Table 8. Thresholds, VTH, Falling", unit="V", min=0.9, max=1.1),
                       "DISAGREE", "grid: MAX cell prints 1, committed 1.1"),
}


@pytest.fixture
def checked(tmp_path):
    pdf = tmp_path / "grid.pdf"
    pdf.write_bytes(grid_pdf())
    toml = tmp_path / "component.toml"
    toml.write_text('[part]\nmanufacturer = "STMicroelectronics"\n' + "".join(r for r, _, _ in ROWS.values()))
    rows, fatal = T.check_rows(str(pdf), str(toml))
    assert fatal is None
    return {k: (s, why) for k, s, why in rows}


@pytest.mark.parametrize("key", sorted(ROWS))
def test_grid_rows(checked, key):
    status, why = checked[key]
    assert status == ROWS[key][1] and ROWS[key][2] in why, why


def test_agree_names_the_cell(checked):
    assert "MAX cell [(2) Max | TJ = 25" in checked["max25_vos1_200"][1] or "MAX cell [Max(2) | TJ = 25" in \
        checked["max25_vos1_200"][1]
    assert "VOS1" in checked["max25_vos1_200"][1] and "200" in checked["max25_vos1_200"][1]


def test_rules_tables_and_merged_cells(tmp_path):
    pdf = tmp_path / "grid.pdf"
    pdf.write_bytes(grid_pdf())
    hs, vs = G.page_rules(str(pdf), 1)
    from eda.extract import ds_index as D
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", str(pdf), "-"])
    page = D.parse_bbox(xhtml)[0]
    words = [w for ln in page["lines"] for w in ln["words"]]
    tabs = G.tables(words, hs, vs)
    near = lambda a, b: all(abs(x - y) <= 1 for x, y in zip(a, b))
    assert len(tabs) == 2 and near(tabs[0]["bbox"], (40, 100, 450, 220)) and near(tabs[1]["bbox"], (40, 320, 450, 380))
    t, caption = G.pick(tabs, page["lines"], "DS p.1, Table 8. Thresholds, VTH")
    assert t is tabs[1] and caption.startswith("Table 8. Thresholds")
    cells = {c["text"]: c["box"] for c in G.cells(tabs[0], words)}
    assert near(cells["VOS0"], (90, 140, 160, 180)) and near(cells["IDD"], (40, 140, 90, 220))  # merged: 2 and 4 rows


def test_cite_words_drop_the_title_wherever_it_sits():
    cap = "Table 52. Output voltage characteristics for all I/Os except PC13, PC14 and PC15(1)"
    assert G.cite_words("DS p.129, 6.3.16 I/O port characteristics, Table 52. Output voltage characteristics for all "
                        "I/Os except PC13, PC14 and PC15, VOL, IIO = 20 mA", cap) == ({20.0}, ["vol", "iio", "ma"])
    assert G.cite_words("DS p.104, Table 29. Peripheral current, row AHB3 MDMA, column VOS0 (note 1)",
                        "Table 29. Peripheral current") == (set(), ["ahb3", "mdma", "vos0"])
    assert G.numbers_in("IIO = -20 mA 2.7 V \u2264 VDD \u2264 3.6 V, VOS0, AHB3 (3)") == {-20.0, 2.7, 3.6}


def test_other_vendors_keep_the_line_reader(tmp_path):
    pdf = tmp_path / "grid.pdf"
    pdf.write_bytes(grid_pdf())
    toml = tmp_path / "component.toml"
    toml.write_text('[part]\nmanufacturer = "Texas Instruments"\n' + ROWS["typ_vos0_300"][0])
    rows, _ = T.check_rows(str(pdf), str(toml))
    assert rows[0][1] == "UNSURE" and "grid" not in rows[0][2]


# ---------------------------------------------------------------- ST's newer template (VNF1248F)
# Header cells filled dark with white text and 1 pt white gaps, light gray body rules, no '(continued)' caption.

def band(page, y, cols, gray=0.1):
    """Filled header cells over [x0, x1) column edges with 1 pt gaps, and their white labels."""
    fills = [(page, a + 0.5, y, b - 0.5, y + 16, gray) for (a, b, _t) in cols]
    text = [(a + 4, y + 11, 8, t, 1) for (a, b, t) in cols]
    return fills, text


def body(page, edges, top, rows_y, extra_h=()):
    """Light rules: a horizontal at every row edge in rows_y (full width unless given in extra_h) and verticals."""
    h = [(page, edges[0], y, edges[-1], 0.75) for y in rows_y if y not in dict(extra_h)]
    h += [(page, x0, y, x1, 0.75) for y, (x0, x1) in extra_h]
    v = [(page, x, top, rows_y[-1], 0.75) for x in edges]
    return h, v


T2 = [(60, 120, "Symbol"), (120, 300, "Parameter"), (300, 420, "Value"), (420, 470, "Unit")]
T3 = [(60, 120, "Symbol"), (120, 240, "Parameter"), (240, 330, "Test conditions"), (330, 370, "Min."),
      (370, 410, "Typ."), (410, 450, "Max."), (450, 490, "Unit")]
E3 = [60, 120, 240, 330, 370, 410, 450, 490]


def new_template_pdf():
    f1, t1 = band(1, 100, T2)
    h1, v1 = body(1, [60, 120, 300, 420, 470], 116, [132, 148, 164])
    t1 += [(150, 90, 10, "Table 2. Absolute maximum ratings"),
           (65, 127, 8, "VS"), (125, 127, 8, "Supply voltage"), (305, 127, 8, "-0.3 to 70"), (425, 127, 8, "V"),
           (65, 143, 8, "-IGND"), (125, 143, 8, "GND reverse current"), (305, 143, 8, "200"), (425, 143, 8, "mA"),
           (65, 159, 8, "VDIAG"), (125, 159, 8, "DIAG voltage"), (305, 159, 8, "-0.3 to V3V3 + 0.3"),
           (425, 159, 8, "V")]
    f3, t3 = band(1, 200, T3)
    # IIH merged over the CSN and SCK rows; the mV unit merged over the VTHR rows
    h3, v3 = body(1, E3, 216, [232, 248, 264, 280], extra_h=[(232, (120, 490)), (264, (60, 450))])
    t3 += [(150, 190, 10, "Table 3. Thresholds"), (65, 245, 8, "IIH"),
           (125, 227, 8, "High level input current (CSN)"), (245, 227, 8, "VIH = 2.1 V"), (335, 227, 8, "-18"),
           (375, 227, 8, "-"), (415, 227, 8, "-10"), (455, 227, 8, "\xb5A"),
           (125, 243, 8, "High level input current (SCK)"), (245, 243, 8, "VIH = 2.1 V"), (335, 243, 8, "-13"),
           (375, 243, 8, "-"), (415, 243, 8, "-3"), (455, 243, 8, "\xb5A"),
           (65, 259, 8, "VTHR_1"), (125, 259, 8, "Threshold"), (245, 259, 8, "THR = 0x1"), (335, 259, 8, "-"),
           (375, 259, 8, "98.76"), (415, 259, 8, "-"), (455, 268, 8, "mV"),
           (65, 275, 8, "VTHR_10"), (125, 275, 8, "Threshold"), (245, 275, 8, "THR = 0xA"), (335, 275, 8, "-"),
           (375, 275, 8, "37.5"), (415, 275, 8, "-"), fx.footer(1)]
    # page 2: a logo, Table 3 continued (header band again, no caption), then a captioned Table 4
    f4, t4 = band(2, 80, T3)
    h4, v4 = body(2, E3, 96, [112])
    f5, t5 = band(2, 160, T3)
    h5, v5 = body(2, E3, 176, [192])
    t4 += [(65, 107, 8, "VTHR_2"), (125, 107, 8, "Threshold"), (245, 107, 8, "THR = 0x2"), (335, 107, 8, "-"),
           (375, 107, 8, "50"), (415, 107, 8, "-"), (455, 107, 8, "mV")]
    t5 += [(150, 150, 10, "Table 4. Other"), (65, 187, 8, "VTHR_2"), (125, 187, 8, "Other"), (335, 187, 8, "1"),
           (375, 187, 8, "2"), (415, 187, 8, "3"), (455, 187, 8, "mV"), fx.footer(2)]
    logo = [(2, 50, 40, 80, 52, 0)]
    return fx.build_pdf([t1 + t3, t4 + t5], rules=h1 + h3 + h4 + h5, vrules=v1 + v3 + v4 + v5,
                        fills=f1 + f3 + f4 + f5 + logo)


def vrow(key, cite, unit, conditions="", **vals):
    nums = "".join(f"{k} = {v}\n" for k, v in vals.items())
    return (f'\n[param.{key}]\nname = "n"\nsymbol = "S"\nkind = "electrical"\nscope = "25C"\nunit = "{unit}"\n'
            f'conditions = "{conditions}"\ncite = "{cite}"\n{nums}')


C2, C3 = "DS p.1, Table 2. Absolute maximum ratings", "DS p.1, Table 3. Thresholds"
NEW = {
    "vs": (vrow("vs", f"{C2}, VS", "V", min=-0.3, max=70), "AGREE", "grid: one Value cell"),
    "ignd": (vrow("ignd", f"{C2}, -IGND", "mA", max=200), "AGREE", "grid: one Value cell"),
    "ignd_wrong": (vrow("ignd_wrong", f"{C2}, -IGND", "mA", max=250), "DISAGREE", "grid: Value cell prints 200"),
    "vdiag_formula": (vrow("vdiag_formula", f"{C2}, VDIAG", "V", min=-0.3, max=4.6), "UNSURE", "grid: 0 MIN cells"),
    "iih_csn": (vrow("iih_csn", f"{C3}, IIH (CSN)", "uA", "VIH = 2.1 V", min=-18, max=-10), "AGREE", "grid: one cell"),
    "iih_sck": (vrow("iih_sck", f"{C3}, IIH (SCK)", "uA", "VIH = 2.1 V", min=-13, max=-3), "AGREE", "grid: one cell"),
    "vthr_1": (vrow("vthr_1", f"{C3}, VTHR_1", "mV", "THR = 0x1", typ=98.76), "AGREE", "TYP cell [Typ. | VTHR_1 |"),
    "vthr_10_ordinal": (vrow("vthr_10_ordinal", f"{C3}, VTHR_10 row 2", "mV", "THR = 0xA", typ=37.5), "AGREE",
                        "TYP cell [Typ. | VTHR_10 |"),
    "vthr_2_continued": (vrow("vthr_2_continued", "DS p.2, Table 3. Thresholds, VTHR_2", "mV", "THR = 0x2", typ=50),
                         "AGREE", ""),
}


@pytest.fixture
def new_checked(tmp_path):
    pdf = tmp_path / "new.pdf"
    pdf.write_bytes(new_template_pdf())
    toml = tmp_path / "component.toml"
    toml.write_text('[part]\nmanufacturer = "STMicroelectronics"\n' + "".join(r for r, _, _ in NEW.values()))
    rows, fatal = T.check_rows(str(pdf), str(toml))
    assert fatal is None
    return {k: (s, why) for k, s, why in rows}


@pytest.mark.parametrize("key", sorted(NEW))
def test_new_template_rows(new_checked, key):
    status, why = new_checked[key]
    assert status == NEW[key][1] and NEW[key][2] in why, why


def test_new_template_header_cells_are_the_filled_blocks(tmp_path):
    pdf = tmp_path / "new.pdf"
    pdf.write_bytes(new_template_pdf())
    from eda.extract import ds_index as D
    rc, xhtml, _ = D.run(["pdftotext", "-bbox-layout", str(pdf), "-"])
    pages = D.parse_bbox(xhtml)
    near = lambda a, b: all(abs(x - y) <= 1.5 for x, y in zip(a, b))
    words = [w for ln in pages[0]["lines"] for w in ln["words"]]
    t, _ = G.pick(G.tables(words, *G.page_rules(str(pdf), 1)), pages[0]["lines"], f"{C3}, VTHR_1")
    cells = {c["text"]: c["box"] for c in G.cells(t, words)}
    assert near(cells["Min."], (330, 200, 370, 216)) and near(cells["IIH"], (60, 216, 120, 248))
    # page 2: the logo is no table; with no caption above it, the first table continues Table 3 from page 1
    words2 = [w for ln in pages[1]["lines"] for w in ln["words"]]
    tabs = G.tables(words2, *G.page_rules(str(pdf), 2))
    assert len(tabs) == 2
    t, cap = G.pick(tabs, pages[1]["lines"], "DS p.2, Table 3. Thresholds, VTHR_2", pages[0]["lines"])
    assert t is tabs[0] and cap.startswith("Table 3. Thresholds")
    assert G.pick(tabs, pages[1]["lines"], "DS p.2, Table 3. Thresholds, VTHR_2") == (None, "")  # no previous page
    assert G.pick(tabs, pages[1]["lines"], "DS p.2, Table 4. Other, VTHR_2")[0] is tabs[1]


def test_identifier_digits_are_not_numbers_and_a_word_ends_before_a_digit():
    assert G.numbers_in("V NTC_THR_10 | field of CR#3 | THR = 0xA | 2.1 V") == {2.1}
    assert not G.holds(G.squash("V NTC_THR_10"), "vntc_thr_1") and G.holds(G.squash("V NTC_THR_1"), "vntc_thr_1")
    assert G.holds(G.squash("(3) Direct channels"), "dir") and not G.holds(G.squash("MDMA2"), "mdma")
    assert G.cite_words("DS p.7, Table 4. Supply, IOUT_ON row 1 (note 2)", "Table 4. Supply") == (set(), ["iout_on"])
    assert G.cite_words("DS p.8, Table 5. SPI, IIH (CSN)", "Table 5. SPI") == (set(), ["iih", "csn"])
