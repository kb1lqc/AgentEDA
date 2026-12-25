"""eda.extract.rows, ink and pins on small generated datasheets: right values, and a question wherever text and page
image differ or a label does not say enough."""

import sys
from pathlib import Path

import pytest

from eda.extract import ink, pins, rows

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import phase3b_pdf as fx  # noqa: E402

TOP, STEP = 120, 22


def table(body, title="6.5 Electrical Characteristics", note="at TA = 25 \xb0C (unless otherwise noted)"):
    """(items, rules) of a page with one ruled table; body: rows of (symbol, name, condition, min, typ, max, unit)."""
    xs = (40, 90, 250, 370, 420, 470, 520)
    items = [(40, 80, 12, title), (40, 98, 8, note)]
    items += [(x, TOP, 8, h) for x, h in zip(xs[1:], ("PARAMETER", "TEST CONDITIONS", "MIN", "TYP", "MAX", "UNIT"))]
    ys = [TOP - 10, TOP + 6]
    for i, r in enumerate(body, 1):
        y = TOP + i * STEP
        items += [(x, y, 8, *(t if isinstance(t, tuple) else (t,))) for x, t in zip(xs, r) if t]
        ys.append(y + 8)
    filler = "This paragraph makes the page long enough to count as a page with a text layer, like any datasheet page."
    items += [(40, 600 + 12 * i, 8, filler) for i in range(4)]
    return items + [fx.footer(1)], [(1, 38, y, 560, 0) for y in ys]


def read(tmp_path, body, **kw):
    items, rules = table(body, **kw)
    f = tmp_path / "t.pdf"
    f.write_bytes(fx.build_pdf([items], rules=rules))
    return rows.read_pdf(str(f), None, "")


def test_a_printed_row_is_read_with_its_signs_and_unit(tmp_path):
    got = read(tmp_path, [("VCM", "Common-mode range", "", "\x960.3", "", "85", "V"),
                          ("VOS", "Input offset voltage", "VCM = 12 V", "", "\xb110", "\xb135", "\xb5V"),
                          ("IQ", "Quiescent current", "", "", "640", "750", "\xb5A")])
    assert [r["status"] for r in got] == ["READY"] * 3, [r["why"] for r in got]
    assert [r["symbol"] for r in got] == ["VCM", "VOS", "IQ"]
    assert got[0]["cells"]["max"] == "85" and got[0]["cells"]["min"].lstrip("-\u2013\u2212") == "0.3"
    assert got[0]["cells"]["min"] != "0.3" and got[1]["cells"]["max"] == "\u00b135" and got[1]["conditions"] == "VCM = 12 V"
    assert "TA = 25" in got[0]["table_conditions"] and got[0]["table"].endswith("Electrical Characteristics")


def test_a_number_that_is_not_in_the_page_image_is_a_question(tmp_path):
    got = read(tmp_path, [("VA", "Shown", "", "", "", "12", "V"), ("VB", "White on white", "", "", "", ("36", 1), "V")])
    assert got[0]["status"] == "READY"
    assert got[1]["status"] == "ASK" and "page image" in " ".join(got[1]["why"])


def test_a_row_without_a_unit_or_with_twin_labels_is_a_question(tmp_path):
    got = read(tmp_path, [("VA", "No unit", "", "", "", "12", ""), ("VB", "Twin", "", "", "1", "", "V"), ("VB", "Twin", "", "", "2", "", "V")])
    assert [r["status"] for r in got] == ["ASK"] * 3
    assert "no unit" in " ".join(got[0]["why"]) and "same labels" in " ".join(got[1]["why"])


@pytest.mark.parametrize("text", ["-0.35", "40.6", "178", "2.9", "1.05"])
def test_ink_reads_digits_from_the_picture(tmp_path, text):
    f = tmp_path / "n.pdf"
    f.write_bytes(fx.build_pdf([[(100, 100, 9, text)]]))
    row = [{"page": 1, "why": [], "boxes": {"typ": [(99, 90, 101 + 5.2 * len(text), 102, text)]}}]
    ink.confirm(str(f), row)
    assert row[0]["why"] == []
    wrong = text.replace("5", "6").replace("7", "1").replace("4", "9").replace("2", "3")
    row = [{"page": 1, "why": [], "boxes": {"typ": [(99, 90, 101 + 5.2 * len(text), 102, wrong)]}}]
    ink.confirm(str(f), row)
    assert row[0]["why"], f"{wrong!r} passed for {text!r}"


def pin_page():
    items = [(40, 80, 12, "Table 5-1. Pin Functions"), (60, 110, 8, "NAME"), (140, 110, 8, "NO."), (200, 110, 8, "TYPE"),
             (300, 110, 8, "DESCRIPTION")]
    ys, y = [100, 116], 130
    for name, no, kind, lines in (("IN", "1", "I", ["Signal input."]), ("OUT", "2", "O", ["Signal output. Connect a", "capacitor to GND."]),
                                  ("GND", "3", "G", ["Ground."])):
        items += [(60, y + 5 * (len(lines) - 1), 8, name), (140, y + 5 * (len(lines) - 1), 8, no), (200, y + 5 * (len(lines) - 1), 8, kind)]
        items += [(240, y + 10 * i, 8, t) for i, t in enumerate(lines)]
        y += 10 * len(lines) + 8
        ys.append(y - 10)
    return items + [fx.footer(1)], [(1, 38, r, 560, 0) for r in ys]


def test_pin_functions_come_from_the_row_that_holds_number_and_name(tmp_path):
    items, rules = pin_page()
    f = tmp_path / "p.pdf"
    f.write_bytes(fx.build_pdf([items], rules=rules))
    text = "".join(f'[[pin]]\nnumber   = "{n}"\nname     = "{m}"\ntype     = "x"\n\n' for n, m in (("1", "IN"), ("2", "OUT"), ("3", "VEE")))
    import tomllib
    out, done, ask = pins.fill(text, tomllib.loads(text), str(f))
    got = tomllib.loads(out)["pin"]
    assert done == 2 and got[1]["function"] == "Signal output. Connect a capacitor to GND"
    assert got[1]["cite"].endswith("Table 5-1. Pin Functions, OUT (pin 2)")
    assert "function" not in got[2] and "names pin 3 'GND', the symbol 'VEE'" in ask[0]["why"]


def test_a_line_inside_the_condition_paragraph_is_kept():
    top_down = ["PARAMETER", "Limits apply over the temperature range", "Typical values are the most", "likely at TJ = 25 \u00b0C", "heads"]
    assert rows.said(top_down[::-1]) == " ".join(top_down[1:4])


def test_an_ordinal_sign_printed_for_a_degree_sign_is_a_degree_sign():
    assert rows.clean("\u221240 \u00baC") == "-40 \u00b0C"
