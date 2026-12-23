"""eda.extract.sibling: a new size of a series takes a row only where its own sheet proves it."""

import sys
from pathlib import Path

from eda.extract import sibling as S

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import phase3b_pdf as fx  # noqa: E402


def sheet(length, drift, damp="Within +/-5 %"):
    """One page: a dimension table and two ruled test blocks."""
    items = [(40, 60, 9, "Chip capacitor sheet"), (40, 100, 8, "L"), (140, 100, 8, "W"), (240, 100, 8, "T"),
             (40, 114, 8, length), (140, 114, 8, "0.8+/-0.1"), (240, 114, 8, "0.8+/-0.1"),
             (40, 200, 8, "3"), (60, 200, 8, "High Temperature Exposure"), (240, 200, 8, "Capacitance Change"), (400, 200, 8, drift),
             (40, 240, 8, "4"), (60, 240, 8, "Damp Heat"), (240, 240, 8, "Capacitance Change"), (400, 240, 8, damp), fx.footer(1)]
    return fx.build_pdf([items], rules=[(1, 30, y, 580, 0) for y in (180, 220, 260)])


ROWS = '''
[param.length]
name = "Length"
kind = "mechanical"
scope = "na"
min = {lo}
typ = {typ}
max = {hi}
unit = "mm"
conditions = ""
cite = "DS p.1, Dimension, L ({shown})"
[param.exposure]
name = "Capacitance change, high temperature exposure"
kind = "electrical"
scope = "na"
min = -{d}
max = {d}
unit = "%"
conditions = "150 degC, 1000 h"
cite = "DS p.1, Tests, No. 3 High Temperature Exposure, Capacitance Change"
[param.damp]
name = "Capacitance change, damp heat"
kind = "electrical"
scope = "na"
min = -5
max = 5
unit = "%"
conditions = ""
cite = "DS p.1, Tests, No. 4 Damp Heat, Capacitance Change"
'''


def library(tmp_path):
    (tmp_path / "docs/datasheets").mkdir(parents=True)
    for name, typ, d in (("CAP1", 1.6, 10), ("CAP2", 2.0, 3)):
        folder = tmp_path / "parts" / "Acme" / name
        folder.mkdir(parents=True)
        shown = f"{typ}+/-0.1"
        (folder / "component.toml").write_text(
            f'[part]\nvalue = "{name}"\ncategory = "capacitor_mlcc"\nseries = "capacitor"\n'
            f'datasheet_file = "docs/datasheets/{name}.pdf"\n' + ROWS.format(lo=round(typ - .1, 2), typ=typ, hi=round(typ + .1, 2), shown=shown, d=d))
        (tmp_path / f"docs/datasheets/{name}.pdf").write_bytes(sheet(shown, f"Within +/-{d} %"))


def propose(tmp_path, *args):
    library(tmp_path)
    f = tmp_path / "docs/datasheets/new.pdf"
    f.write_bytes(sheet(*args))
    return S.propose("CAP3", {"part": {"category": "capacitor_mlcc"}}, {"": str(f)}, "Acme", tmp_path)


def test_a_changed_cell_is_reread_and_an_equal_block_is_taken(tmp_path):
    new, ask = propose(tmp_path, "3.2+/-0.2", "Within +/-3 %")
    assert (new["length"]["min"], new["length"]["typ"], new["length"]["max"]) == (3.0, 3.2, 3.4) or \
        (new["length"]["min"], new["length"]["typ"], new["length"]["max"]) == (3, 3.2, 3.4)
    assert new["length"]["cite"] == "DS p.1, Dimension, L (3.2+/-0.2)" and new["length"]["origin"] == "script"
    assert new["exposure"]["max"] == 3 and new["damp"]["max"] == 5 and "reviewed" not in new["damp"]
    assert ask == []


def test_a_block_no_sister_prints_is_a_question(tmp_path):
    new, ask = propose(tmp_path, "3.2+/-0.2", "Within +/-7.5 %")
    assert "exposure" not in new and "damp" in new
    assert [q["label"].split()[0] for q in ask] == ["exposure"]


def test_printed_cells():
    assert S.parse("1.0+0/-0.15") == ({"min": 0.85, "typ": 1.0, "max": 1.0}, "")
    assert S.parse("-55 to 125\u2103")[0] == {"min": -55, "max": 125}
    assert S.parse("0.5 min.") == ({"min": 0.5}, "")
    assert S.parse("see note") is None


def ratings(tmp_path):
    """RES1 and RES2 in one ruled table; the grade cell is merged over both rows."""
    ys = (100, 130, 160, 190)
    items = [(40, 60, 9, "Chip resistor sheet"), (50, 118, 8, "Part No."), (150, 118, 8, "Limiting voltage"), (250, 118, 8, "Overload voltage"),
             (350, 118, 8, "Range"), (450, 118, 8, "Grade"), (50, 148, 8, "RES1A (0402)"), (155, 148, 8, "50"), (255, 148, 8, "100"),
             (355, 148, 8, "10 to 1 M"), (50, 178, 8, "RES2A (0603)"), (155, 178, 8, "75"), (255, 178, 8, "150"),
             (355, 178, 8, "10 to 2.2 M"), (450, 163, 8, "Grade 0"), fx.footer(1)]
    rules = [(1, 40, y, 540, 0) for y in (ys[0], ys[1], ys[3])] + [(1, 40, ys[2], 440, 0)]
    f = tmp_path / "r.pdf"
    f.write_bytes(fx.build_pdf([items], rules=rules, vrules=[(1, x, 100, 190, 0) for x in (40, 140, 240, 340, 440, 540)]))
    return str(f)


def test_the_ruled_cell_under_the_same_heading(tmp_path):
    pdf = ratings(tmp_path)
    pages = S.doc(pdf)

    def read(cite, **row):
        got = S.by_ruling(pdf, pages[0], {"unit": "V", **row}, cite, "RES-1AB", "RES-2AB", pdf, pages, (None, None))
        return got and got[0]
    assert read("Ratings, Limiting voltage (V), RES1A row", max=50) == {"max": 75, "unit": "V"}
    assert read("Ratings, Overload voltage (V), RES1A row", max=100) == {"max": 150, "unit": "V"}
    assert read("Ratings, Range (ohm), RES1A row", min=10, max=1000000, unit="ohm") == {"min": 10, "max": 2200000, "unit": "ohm"}
    assert read("Ratings, Grade, RES1A row", text="Grade 0", unit="") == {"text": "Grade 0", "unit": ""}
    assert read("Ratings, Limiting voltage (V), RES1A row", max=51) is None  # the sister's own number is not in that cell
    assert read("Ratings, Power (W), RES1A row", max=50) is None  # no such heading
    assert S.inch(pdf, "RES-2AB") == "0603"


def test_conditions_that_belong_to_another_type_or_size():
    assert S.for_type("RES3A, 6A : +155 degC", "RES-6AEB") and not S.for_type("RES1A, 2A: +125 degC", "RES-6AEB")
    assert S.for_type("Rated voltage x 2.5, 5 s", "RES-6AEB")
    row = lambda c: {"conditions": c}  # noqa: E731
    assert S.part_bound([row("1.0 kHz"), row("1.0 MHz")], "X1") and S.part_bound([row("max 23.7 V (this size)")], "X1")
    assert not S.part_bound([row("85 degC, 1000 h"), row("85 degC, 1000 h; 24 h rest (DS p.5, No. 17)")], "X1")


def test_series_titles_name_the_part_by_its_longest_code():
    assert S.named_in("RES 1R, 2R series : (D)", "RES-2RKF") == 2 and S.named_in("RES 2RC, 2RK, 3EK series : (F)", "RES-2RKF") == 3
    assert S.named_in("RES 6R series", "RES-2RKF") == 0
