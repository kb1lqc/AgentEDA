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
