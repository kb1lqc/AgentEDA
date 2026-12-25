"""eda.intake: rows it writes read back as printed, answers become rules, and every saved rule still parses."""

import sys
import tomllib
from pathlib import Path

import pytest

from eda import audit, intake
from eda.part import ROOT, read_toml

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import phase3b_pdf as fx  # noqa: E402
from test_rows import table  # noqa: E402

NONE = {"unit": {}, "kind": {}, "scope": {}}


def printed(**kw):
    return {"symbol": "VX", "name": "Thing", "conditions": "", "cells": {"max": "5"}, "unit": "V", "why": [], "status": "READY",
            "page": 7, "printed": "5", "table": "6.5 Electrical Characteristics", "table_conditions": "at TA = 25 \u00b0C", **kw}


@pytest.mark.parametrize("cells, want", [
    ({"min": "\u20130.3", "max": "85"}, {"min": -0.3, "max": 85}),
    ({"max": "\u00b135"}, {"sym": True, "max": 35}),
    ({"min": "-10%", "typ": "50", "max": "+10%"}, {"typ": 50, "tol_pct": [-10, 10]}),
    ({"min": "-1", "typ": "-1.6", "max": "-2"}, {"min": -2, "typ": -1.6, "max": -1}),
    ({"min": "GND - 0.3", "max": "VS + 0.3"}, {"min": -0.3, "max_ref": "VS", "max": 0.3}),
])
def test_a_printed_row_becomes_a_stored_row(cells, want):
    row, why = intake.to_param(printed(cells=cells), ["VS", "OUT"], NONE, (-40, 125))
    assert why == "", why
    assert {k: v for k, v in row.items() if k in ("min", "typ", "max", "sym", "tol_pct", "min_ref", "max_ref")} == want
    assert row["scope"] == "25C" and row["origin"] == "script" and row["cite"].startswith("DS p.5, 6.5 Electrical")


@pytest.mark.parametrize("change, question", [
    ({"cells": {"max": "see note"}}, "judgement"), ({"cells": {"min": "9", "max": "5"}}, "min above max"),
    ({"table_conditions": ""}, "temperature"), ({"why": ["unknown unit 'zorks'"]}, "unknown unit"),
])
def test_what_the_page_does_not_say_is_a_question(change, question):
    row, why = intake.to_param(printed(**change), [], NONE, (-40, 125))
    assert row is None and (question in why or question == "judgement" and why)


def test_temperature_scope():
    s = lambda c, t="": intake.scope_of(printed(conditions=c, table_conditions=t), "electrical", NONE, (-40, 125))  # noqa: E731
    assert s("TA = \u201340\u00b0C to +125\u00b0C", "at TA = 25 \u00b0C") == "full"
    assert s("TA = 0\u00b0C to 70\u00b0C") == "partial" and s("", "at TA = 25 \u00b0C") == "25C" and s("") is None
    assert s("", "All typical values refer to TJ = 25 \u00b0C") is None  # says nothing about the limits
    ti = ("Limits apply over the recommended operating junction temperature (TJ) range of \u201340\u00b0C to +150\u00b0C, unless otherwise "
          "stated. Typical values represent the most likely parametric norm at TJ = 25\u00b0C")
    assert s("", ti) == "full" and s("TJ = 25\u00b0C", ti) == "25C" and s("TJ = 125\u00b0C", ti) == "partial"
    tj = ("Typical values correspond to TJ = 25\u00b0C. Minimum and maximum limits apply over the full \u201340\u00b0C to 150\u00b0C junction "
          "temperature range unless otherwise indicated.")
    assert s("", tj) == "full" and s("TJ = 25\u00b0C", tj) == "25C" and s("", tj.replace("\u201340", "0")) == "partial"
    assert intake.scope_of(printed(cells={"typ": "5"}, table_conditions=tj), "electrical", NONE, (-40, 150)) == "25C"
    assert intake.scope_of(printed(cells={"typ": "5"}, table_conditions=ti), "electrical", NONE, (-40, 150)) == "25C"


def test_operating_range_from_the_line_above_the_operating_table():
    line = "Over the recommended operating junction temperature range of \u201340\u00b0C to +150\u00b0C (unless otherwise noted)"
    row = printed(name="Input voltage", symbol="VIN", unit="V", cells={"min": "6", "max": "100"})
    assert intake.span_of([{**row, "table": "5.3 Recommended Operating Conditions", "table_conditions": line}]) == (-40, 150)
    assert intake.span_of([{**row, "table": "5.5 Electrical Characteristics", "table_conditions": line}]) is None


@pytest.fixture
def part(tmp_path, monkeypatch):
    items, rules = table([("VA", "Input voltage", "", "", "3", "5", "V"), ("IQ", "Current", "", "", "", "7", "mA"),
                          ("tX", "Delay", "", "", "4", "", "zorks")], title="6.7 Odd Things")
    (tmp_path / "docs/datasheets").mkdir(parents=True)
    (tmp_path / "docs/datasheets/x.pdf").write_bytes(fx.build_pdf([items], rules=rules))
    folder = tmp_path / "parts/Acme/X1"
    folder.mkdir(parents=True)
    (folder / "component.toml").write_text('[part]\nvalue = "X1"\nmanufacturer = "Acme"\npackage = "QFN"\nstep = "none"\n'
                                           'datasheet_file = "docs/datasheets/x.pdf"\n\n[param.mine]\nname = "Mine"\n')
    monkeypatch.setattr(intake, "find", lambda v: (folder,))
    return folder


def test_fill_writes_once_asks_the_rest_and_a_rule_answers_for_good(part, tmp_path, capsys):
    assert intake.main(["fill", "X1"], root=tmp_path) == 0
    first = (part / "component.toml").read_text()
    rows = tomllib.loads(first)["param"]
    assert set(rows) == {"mine", "va_25c", "iq_25c"} and "reviewed =" not in first
    assert "unknown unit" in capsys.readouterr().out
    assert intake.main(["fill", "X1"], root=tmp_path) == 0
    assert (part / "component.toml").read_text() == first  # nothing twice
    assert intake.main(["rule", "X1", "unit", "zorks", "us"], root=tmp_path) == 0
    assert tomllib.loads((part / "component.toml").read_text())["param"]["tx_25c"]["unit"] == "us"
    assert intake.load_rules("Acme", tmp_path)["unit"] == {"zorks": "us"}
    assert intake.main(["rule", "X1", "unit", "zorks", "ms"], root=tmp_path) == 1  # already answered


def test_a_dropped_question_stays_away(part, tmp_path, capsys):
    intake.main(["fill", "X1"], root=tmp_path)
    q = [q for q in intake.load_queue("X1", tmp_path)["open"] if "zorks" in q["printed"]][0]
    assert intake.main(["drop", "X1", q["id"], "--why", "not a unit"], root=tmp_path) == 0
    intake.main(["fill", "X1"], root=tmp_path)
    assert q["id"] not in [x["id"] for x in intake.load_queue("X1", tmp_path)["open"]]


def test_an_answer_for_this_part_only_is_not_a_rule(part, tmp_path):
    assert intake.main(["rule", "X1", "scope", "*", "full", "--this-part"], root=tmp_path) == 0
    assert not (tmp_path / "rules").exists()
    assert intake.main(["rule", "X1", "scope", "*", "full"], root=tmp_path) == 1


def test_saved_rules_are_valid():
    for f in sorted((ROOT / "rules").glob("*.toml")):
        seen = set()
        for r in read_toml(f).get("rule", []):
            assert set(r) == {"about", "printed", "answer", "seen"}, f
            assert (r["about"], r["printed"]) not in seen, f
            seen.add((r["about"], r["printed"]))
            if r["about"] == "unit":
                audit.unit_scale(r["answer"])
            else:
                assert r["answer"] in intake.ANSWERS[r["about"]]


def test_a_script_row_is_not_confirmed_by_the_cross_check(tmp_path):
    from eda.extract import table_xcheck
    f = tmp_path / "ds.pdf"
    f.write_bytes(fx.build_pdf(fx.datasheet_pages()))
    t = tmp_path / "component.toml"
    t.write_text('[part]\nvalue = "X"\nmanufacturer = "Texas Instruments"\n[param.vos]\nname = "n"\nsymbol = "VOS"\nkind = "electrical"\n'
                 'scope = "25C"\ntyp = 10\nmax = 35\nunit = "uV"\nconditions = ""\ncite = "DS p.2, 6.5 Electrical Characteristics, x"\norigin = "script"\n')
    ((_, state, why),), _ = table_xcheck.check_rows(str(f), str(t))
    assert state == "UNSURE" and "not independent" in why


def test_a_row_stored_in_another_form_is_not_new():
    rules = {"unit": {}, "kind": {}, "scope": {}}
    stored = {"rec_vs": {"name": "VS voltage to GND, operating", "symbol": "VS", "min": 3.5, "max": 95, "min_ref": "GND",
                         "unit": "V", "cite": "DS p.5, 5.3 Recommended Operating Conditions, Input Pins, VS to GND"}}
    row = printed(name="VS to GND", symbol="Input Pins", cells={"min": "3.5", "max": "95"}, unit="V")
    assert intake.held(row, stored, rules) == "rec_vs"
    assert intake.held({**row, "cells": {"min": "3.5", "max": "96"}}, stored, rules) is None  # another number
    assert intake.held({**row, "name": "BST to SRC", "symbol": "Output"}, stored, rules) is None  # another label
    assert intake.held({**row, "page": 19, "printed": "17"}, stored, rules) is None


SHEET = """
   Unless otherwise specified, the parameters given in Table 76 and Table 78 for OCTOSPI
   are derived from tests performed under the ambient temperature, and VDD
   conditions summarized in Table 12: General operating conditions, with the
   following configuration:
   \u2022    Output speed is set to 11
   \u2022    Capacitive load CL = 30 pF
   Refer to Section 6 for more.

   Table 77. OCTOSPI characteristics
   tv(OUT)   Data output valid time    7(6)   ns
   5. Delay block bypassed.
   6. Using PC2 or PC3 I/O in the data bus adds 4 ns
      to this timing value.

   Figure 32. Timing
"""


def test_the_setup_above_a_table_and_the_notes_under_it_reach_the_row():
    known = intake.setups(SHEET)
    assert known == {76: ("Output speed is set to 11; Capacitive load CL = 30 pF", True),
                     78: ("Output speed is set to 11; Capacitive load CL = 30 pF", True)}
    row = intake.with_setup(printed(table="Table 78. OCTOSPI", table_conditions=""), known)
    assert intake.scope_of(row, "electrical", {"scope": {}}, None) == "full"
    notes = intake.footnotes(SHEET)
    assert notes == {(1, 77): {5: "Delay block bypassed.",
                               6: "Using PC2 or PC3 I/O in the data bus adds 4 ns to this timing value."}}
    assert intake.with_notes(printed(table="Table 77. X", page=1, marks=[6]), notes)["notes"] == [
        "(6) Using PC2 or PC3 I/O in the data bus adds 4 ns to this timing value."]
    assert "another page" in intake.with_notes(printed(table="Table 77. X", page=1, marks=[2]), notes)["notes"][0]


def test_other_packages_and_running_text_are_not_rows():
    assert intake.other_package(printed(name="Thermal resistance LQFP100 - 14 x 14"), "LQFP144 (20 x 20 mm)")
    assert not intake.other_package(printed(name="Thermal resistance LQFP144 - 20 x 20"), "LQFP144 (20 x 20 mm)")
    assert not intake.other_package(printed(name="Supply voltage"), "LQFP144")
    assert intake.prose(printed(cells={"max": "to 56 uA............ 6"}))
    assert not intake.prose(printed(cells={"max": "VS + 0.3"}))


def test_two_modes_with_one_number_are_two_rows():
    rows = [printed(symbol="fSCK", name="SPI clock frequency", conditions=c, cells={"max": "68.5"}, unit="MHz",
                    table="Table 1. Electrical characteristics", table_conditions="TA = 25 degC")
            for c in ("Master mode", "Slave receiver mode", "Slave receiver mode", "Slave mode (SITP =")]
    new, ask = intake.propose({"part": {}, "param": {}}, rows, {"unit": {}, "kind": {}, "scope": {}})
    assert [p["conditions"].split(";")[0] for p in new.values()] == ["Master mode", "Slave receiver mode"]
    assert ["cut off" in q["why"] for q in ask] == [True]
