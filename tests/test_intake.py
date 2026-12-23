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

