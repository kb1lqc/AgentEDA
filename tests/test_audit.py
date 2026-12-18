"""eda.audit: printed-cell parsing, the stored/printed comparison, channel verdicts and planted errors."""

import random

import pytest

from eda import audit as A


def cand(unit="V", cond="", table="", **cells):
    return {"cells": cells, "unit": unit, "conditions": cond, "table_conditions": table}


@pytest.mark.parametrize("cell, item", [
    ("2.5", ("num", 2.5)),
    ("\u20130.3", ("num", -0.3)),
    ("\u00b120", ("pm", 20.0)),
    ("Within \u00b110%", ("pm", 10.0)),
    ("1.6\u00b10.1", ("tol", 1.6, 0.1)),
    ("0+/-30", ("tol", 0.0, 30.0)),
    ("0.6 to 0.8", ("range", 0.6, 0.8)),
    ("-55 to +125", ("range", -55.0, 125.0)),
    ("VS + 0.3", ("ref", "VS", 0.3)),
    ("GND \u2013 0.3", ("ref", "GND", -0.3)),
    ("\u2264 5", ("max", 5.0)),
    ("(0.3)", ("num", 0.3)),
    ("10X", ("num", 10.0)),
    ("4.5 (1)", ("num", 4.5)),
    ("DF\u22660.025", ("max", 0.025)),
    ("DC 50", ("num", 50.0)),
    ("below 20", ("max", 20.0)),
    ("-40V to 100", ("range", -40.0, 100.0)),
    ("3.20 - 3.45", ("range", 3.2, 3.45)),
    ("8X (1.4)", ("num", 1.4)),
    ("-55 to \uff0b155", ("range", -55.0, 155.0)),
])
def test_parse_cell(cell, item):
    assert A.parse_cell(cell)[0] == item


def test_parse_cell_blank_and_unit_inside():
    assert A.parse_cell("\u2013")[0] is None
    assert A.parse_cell("100pF") == (("num", 100.0), "pF")
    with pytest.raises(ValueError):
        A.parse_cell("see Figure 7")


def test_compare_min_typ_max_in_si():
    row = {"min": 2.7, "typ": 3.3, "max": 5.5, "unit": "V"}
    assert A.compare(row, cand(min="2.7", typ="3.3", max="5.5"))[0] == "match"
    assert A.compare(row, cand(unit="mV", min="2700", typ="3300", max="5500"))[0] == "match"
    assert A.compare(row, cand(min="2.7", typ="3.3", max="5.0"))[0] == "differ"
    assert A.compare(row, cand(min="2.7", max="5.5"))[0] == "differ"           # a stored column not printed
    assert A.compare(row, cand(unit="A", min="2.7", typ="3.3", max="5.5"))[0] == "differ"
    assert A.compare(row, cand(unit="", min="2.7", typ="3.3", max="5.5"))[0] == "unsure"  # no unit printed


def test_compare_conventions():
    sym = {"typ": 0.1, "max": 2.5, "sym": True, "unit": "nA"}
    assert A.compare(sym, cand(unit="nA", typ="0.1", max="2.5"))[0] == "match"
    assert A.compare(sym, cand(unit="nA", typ="\u00b10.1", max="\u00b12.5"))[0] == "match"
    pm = {"typ": 5, "typ_pm": True, "min": -50, "max": 50, "unit": "uV"}
    assert A.compare(pm, cand(unit="\u00b5V", typ="\u00b15", max="\u00b150"))[0] == "match"
    assert A.compare(pm, cand(unit="\u00b5V", typ="5", max="\u00b150"))[0] == "differ"  # typ_pm needs a +/- TYP
    ref = {"min": -0.3, "min_ref": "GND", "max": 0.3, "max_ref": "VS", "unit": "V"}
    assert A.compare(ref, cand(min="GND - 0.3", max="VS + 0.3"))[0] == "match"
    assert A.compare(ref, cand(min="-0.3", max="VS + 0.3"))[0] == "match"   # GND-relative is absolute
    assert A.compare(ref, cand(min="GND - 0.3", max="0.3"))[0] == "differ"   # VS-relative is not
    diff = {"min": -40, "max": 40, "min_ref": "IN-", "max_ref": "IN-", "unit": "V"}
    assert A.compare(diff, cand(cond="Differential (VIN+) \u2013 (VIN\u2013)", min="\u201340", max="40"))[0] == "match"
    tol = {"typ": 50, "tol_pct": [-10, 10], "unit": "ms"}
    assert A.compare(tol, cand(unit="ms", min="-10%", typ="50", max="+10%"))[0] == "match"


def test_compare_unlabeled_values():
    assert A.compare({"max": 0.125, "unit": "W"}, cand(unit="W", value="0.125"))[0] == "match"
    assert A.compare({"typ": 0.125, "unit": "W"}, cand(unit="W", value="0.125"))[0] == "match"
    assert A.compare({"min": 0.6, "max": 0.8, "unit": "mm"}, cand(unit="mm", value="0.6 to 0.8"))[0] == "match"
    assert A.compare({"min": 1.5, "typ": 1.6, "max": 1.7, "unit": "mm"}, cand(unit="mm", value="1.6\u00b10.1"))[0] \
        == "match"
    assert A.compare({"min": -10, "max": 10, "unit": "%"}, cand(unit="", value="Within \u00b110%"))[0] == "match"
    assert A.compare({"min": 0, "max": 16383, "unit": "ppm/degC"}, cand(unit="ppm/\u00b0C", value="16383"))[0] \
        == "differ"


def test_compare_text_rows():
    row = {"text": "More than 500 ohm*F (printed 'More than 500 Ohm.F'), IR x C", "unit": ""}
    assert A.compare(row, cand(unit="", value="More than 500\u03a9\u00b7F"))[0] == "match"
    assert A.compare(row, cand(unit="", value="More than 50\u03a9\u00b7F"))[0] == "differ"
    assert A.compare({"text": "Continuous", "unit": ""}, cand(unit="", value="Continuous"))[0] == "match"
    assert A.compare({"text": "Continuous", "unit": ""}, cand(unit="", value="10 s"))[0] == "differ"


def test_conditions_numbers_must_be_printed():
    row = {"typ": 1, "unit": "V", "conditions": "VS = 48 V, TA = 25 degC (footnote *1)"}
    assert A.conditions_ok(row, cand(cond="VS = 48 V", table="TA = 25\u00b0C")) is None
    assert "48" in A.conditions_ok(row, cand(cond="VS = 12 V", table="TA = 25\u00b0C"))


def test_channel_verdict_picks_one_candidate():
    row = {"max": 10, "unit": "uA", "conditions": "TA = 125 degC"}
    two = {"status": "found", "candidates": [cand(unit="\u00b5A", cond="TA = 25\u00b0C", max="2"),
                                             cand(unit="\u00b5A", cond="TA = 125\u00b0C", max="10")]}
    assert A.channel_verdict(row, two)[0] == "match"
    same = {"status": "found", "candidates": [cand(unit="\u00b5A", cond="TA = 125\u00b0C", max="10")] * 2}
    assert A.channel_verdict(row, same)[0] == "unsure"
    assert A.channel_verdict(row, {"status": "not_found", "candidates": []})[0] == "unsure"


def test_combine():
    m = ("match", "")
    assert A.combine({"image": m, "text": m}, None)[0] == "CORROBORATED"
    assert A.combine({"image": m, "text": m}, ("DISAGREE", "x"))[0] == "MISMATCH"
    assert A.combine({"image": m, "text": ("differ", "x")}, None)[0] == "MISMATCH"
    assert A.combine({"image": m, "text": ("unsure", "x")}, None)[0] == "UNSURE"
    assert A.combine({"image": m, "text": ("none", "no read")}, None)[0] == "UNSURE"
    assert A.combine({"image": ("none", ""), "text": ("none", "")}, None)[0] == "NO READ"


def test_planted_errors_are_caught():
    row = {"min": 2.7, "typ": 3.3, "max": 5.5, "unit": "V", "conditions": "VS = 48 V"}
    good = [cand(cond="VS = 48 V", min="2.7", typ="3.3", max="5.5")]
    read = {"status": "found", "candidates": good}
    assert A.channel_verdict(row, read)[0] == "match"
    muts = A.mutations(row, {"min": 1, "max": 2, "unit": "V"}, random.Random(1))
    kinds = {k for k, _r in muts}
    assert {"digit", "prefix x1000", "swapped columns", "dropped bound", "neighbour row", "condition number"} <= kinds
    for kind, changed in muts:
        assert A.channel_verdict(changed, read)[0] != "match", kind


def test_check_read_format():
    assert A.check_read("k", {"status": "found", "candidates": [cand(max="1")]}) is None
    assert A.check_read("k", {"status": "maybe"})
    assert A.check_read("k", {"status": "found", "candidates": []})
    assert A.check_read("k", {"status": "found", "candidates": [{"cells": {"lo": "1"}}]})


def test_negative_bounds_in_numeric_order_and_siemens():
    vth = {"min": -2, "typ": -1.6, "max": -1, "unit": "V", "note": "Stored in numeric order"}
    assert A.compare(vth, cand(min="-1", typ="-1.6", max="-2"))[0] == "match"
    assert A.compare(vth, cand(min="-2", typ="-1.6", max="-1"))[0] == "match"
    assert A.compare(vth, cand(min="-1", typ="-1.7", max="-2"))[0] == "differ"
    idss = {"min": -1, "typ": -0.1, "unit": "uA", "note": "numeric order (the bound)"}
    assert A.compare(idss, cand(unit="\u00b5A", typ="-0.1", max="-1"))[0] == "match"
    assert A.compare({"min": 50, "typ": 100, "unit": "S"}, cand(unit="S", min="50", typ="100"))[0] == "match"


def test_numbers_split_chip_sizes():
    assert A.numbers("chip 3.2x2.5, code 32") == {3.2, 2.5, 32.0}
    assert A.numbers("Chip(L\u00d7W) 3.2\u00d72.5") == {3.2, 2.5}


def test_parse_cell_refuses_doubtful_ranges():
    with pytest.raises(ValueError):
        A.parse_cell("-1 - 2")
    assert A.norm_unit("nV/\u221aHz") == "nV/rtHz" and A.norm_unit("V/V") == ""


def test_conditions_left_out_by_the_reader_are_checked_on_the_page():
    row = {"min": -10, "max": 10, "unit": "%", "conditions": "150 degC, 1000 h; after 24 h at room temperature"}
    read = {"status": "found", "candidates": [cand(unit="%", cond="150+/-3\u2103, 1000+/-12h", value="Within \u00b110%")]}
    assert A.channel_verdict(row, read)[0] == "unsure"                    # no page: 24 left out, nothing changed
    page = [[3.0], [10.0], [150.0, 3.0], [1000.0, 12.0], [24.0]] + [[]] * 10 + [[48.0]]
    assert A.channel_verdict(row, read, page)[0] == "match"              # 24 printed near the 10 % line
    row48 = {**row, "conditions": row["conditions"].replace("24", "48")}
    assert A.channel_verdict(row48, read, page)[0] == "unsure"           # 48 is printed, but far from it
    two = {"status": "found", "candidates": read["candidates"] * 2}
    assert A.channel_verdict(row, two, page)[0] != "match"               # the page cannot single one out
    row151 = {**row, "conditions": row["conditions"].replace("150", "151")}
    assert A.channel_verdict(row151, read, page + [[151.0]])[0] == "unsure"  # 151 printed far away: not this line
    assert A.channel_verdict(row151, read, page)[0] == "differ"              # 151 printed nowhere on the page


def test_ground_reference_and_bidirectional_rating():
    abs_row = {"min": -40, "max": 100, "unit": "V", "min_ref": "GND", "max_ref": "GND"}
    assert A.compare(abs_row, cand(min="-40", max="100"))[0] == "match"
    cap = {"min": -50, "max": 50, "unit": "V", "min_ref": "2", "max_ref": "2"}
    assert A.compare(cap, cand(value="DC 50"))[0] == "match"
    assert A.compare(cap, cand(value="DC 25"))[0] == "differ"
    assert A.compare({"min": -50, "max": 40, "unit": "V"}, cand(value="50"))[0] != "match"


def test_left_out_conditions_are_unsure_and_changed_ones_differ():
    row = {"typ": 1, "unit": "V", "conditions": "VS = 48 V, 1000 h"}
    left_out = {"status": "found", "candidates": [cand(cond="VS = 48 V", typ="1")]}
    changed = {"status": "found", "candidates": [cand(cond="VS = 12 V", typ="1")]}
    assert A.channel_verdict(row, left_out)[0] == "unsure"
    assert A.channel_verdict(row, changed)[0] == "differ"


def test_pin_spellings_compound_cells_and_prose():
    assert A.ground("-VS") == A.ground("V-") and A.ground("VOUT") == A.ground("OUT")
    assert A.ground("VISNS_P") == A.ground("ISNSP") and A.ground("GND") is None
    row = {"min": -0.3, "max": 0.3, "max_ref": "V3V3", "unit": "V"}
    cell = {"status": "found", "candidates": [cand(value="-0.3 to V3V3 + 0.3, < 4.6")]}
    assert A.channel_verdict(row, cell)[0] == "match"
    assert A.channel_verdict({"min": -0.3, "max": 4.6, "unit": "V"}, cell)[0] == "match"
    wsk = {"status": "found", "candidates": [cand(unit="", value="\u00b1 0.5 % + 0.0005 \u03a9")]}
    assert A.channel_verdict({"min": -0.5, "max": 0.5, "unit": "%"}, wsk)[0] == "match"
    assert A.channel_verdict({"min": -0.0005, "max": 0.0005, "unit": "ohm"}, wsk)[0] == "match"
    zic = {"status": "found", "candidates": [cand(unit="G\u03a9 || pF", typ="100 || 7")]}
    assert A.channel_verdict({"typ": 7, "unit": "pF"}, zic)[0] == "match"
    assert A.parse_cell("95% of the terminations is to be soldered evenly.")[0] == ("num", 95.0)
    assert A.parse_cell("Capacitance Change:Within \u00b15")[0] == ("pm", 5.0)
    assert A.parse_cell("VS - 0.3 to VS + 20")[0] == ("rrange", ("ref", "VS", -0.3), ("ref", "VS", 20.0))
    with pytest.raises(ValueError):
        A.parse_cell("47 to 1 M")                       # the M belongs to one end only
    assert A.norm_unit("g/1000pcs") == "mg" and A.norm_unit("\u00d710-6/K") == "ppm/degC"
    assert A.norm_unit("KSample/s") == "kHz" and A.norm_unit("uVPP") == "uVpp"
