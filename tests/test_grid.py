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
