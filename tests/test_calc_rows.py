"""calc.ROWS: a function that holds a datasheet row's number in its code records that row when it is called."""

import inspect
import shutil

from eda import part
from eda.check import check_calc

STM = part.ROOT / "parts" / "STMicroelectronics" / "STM32H723ZET6"


def test_call_records_the_row():
    mcu = part.load("STM32H723ZET6")
    part.reset_used()
    assert abs(mcu.calc.vil_boot0_max(3.3) - 0.727) < 1e-12
    assert part.USED == {"STM32H723ZET6:io_vil_boot0_max": mcu.review_state("io_vil_boot0_max")}
    assert list(inspect.signature(mcu.calc.vil_boot0_max).parameters) == ["vdd"]
    part.reset_used()
    mcu.calc.tj_max(85.0, 0.5, 44.8)
    assert part.USED == {}
    part.reset_used()


def test_check_names_bad_entries(tmp_path):
    shutil.copy(STM / "calc.py", tmp_path / "calc.py")
    with open(tmp_path / "calc.py", "a") as f:
        f.write('\nROWS = {"gone": ["a_row"], "vil_boot0_max": ["no_such_row"], "tj_max": "a_row"}\n')
    found = [m for m in check_calc(tmp_path, {"a_row": {}}, check_inputs=True) if m.startswith("ROWS")]
    assert found == ["ROWS: function 'gone' does not exist", "ROWS: vil_boot0_max -> unknown param 'no_such_row'",
                     "ROWS: tj_max must name a non-empty list of rows"]
