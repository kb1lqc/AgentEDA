"""eda.stress: the fixture board under its stated operating conditions, net voltage algebra, and failing boards."""

import copy
import tomllib
from pathlib import Path

import pytest

from eda import stress
from eda.part import ROOT

BOARD = Path(ROOT) / "tests" / "fixtures" / "netlist"
NET = BOARD / "Fixture.net"


@pytest.fixture
def cond():
    return tomllib.loads((BOARD / "stress.toml").read_text())


def _lines(rep, status=None, what=None):
    return [x for x in rep.lines if (status is None or x["status"] == status) and (what is None or what in x["what"])]


def test_fixture_board_passes_with_every_row_cited(cond):
    rep, problems = stress.check(NET, cond)
    assert problems == [] and rep.count("FAIL") == 0
    assert all(x["cite"] for x in _lines(rep, "PASS"))
    opens = sorted(x["what"] for x in _lines(rep, "OPEN"))
    # no row covers CS and MISO (their notes say why); the ISCP and TMR nets have no rail
    assert opens == ["pin CS", "pin CS", "pin MISO", "pin MISO"] + ["voltage across 1-2"] * 4
    vbus = _lines(rep, "PASS", "vbus_abs VBUS")[0]
    assert vbus["applied"] == "-150 mV to 37.8 V" and vbus["margin"] == "150 mV" and vbus["state"] == "reviewed"
    shunt = _lines(rep, "PASS", "resistor power")
    assert any(x["where"].endswith("WSK25125L000FEA") and x["applied"].startswith("233.5 mW") for x in shunt)
    assert rep.rows["GCM188[GCM188R71H104KA57]"] == "unreviewed"  # catalog rows carry no mark
    assert stress.main([str(NET), str(BOARD / "stress.toml")]) == 0
    text = stress.render(rep, problems, "tests/fixtures/netlist/Fixture.net").splitlines()  # quoted in docs/CLI.md
    left = sorted(k for k, state in rep.rows.items() if state != "reviewed")  # shrinks as the engineer marks rows
    assert len(rep.rows) == 34 and "GCM188[GCM188R71H104KA57]" in left
    assert text[-3] == f"rows the board relies on: 34, reviewed {34 - len(left)}, not reviewed {len(left)}"
    assert text[-2] == "not reviewed: " + ", ".join(left)
    assert text[-1] == "PASS: tests/fixtures/netlist/Fixture.net: 166 checks, 0 FAIL, 8 OPEN, 158 PASS"
    assert ("PASS | /SW1/U102 INA229AIDGSR | vbus_abs VBUS | -150 mV to 37.8 V | abs_max min -300 mV, max 85 V | "
            "margin 150 mV | reviewed | DS p.3, 6.1 Absolute Maximum Ratings, VBUS") in text


def test_a_higher_bus_fails_the_inputs_it_reaches(cond):
    hot = copy.deepcopy(cond)
    hot["rails"]["*/BUS_IN"] = [10.8, 90]
    rep, _ = stress.check(NET, hot)
    failed = {x["what"] for x in _lines(rep, "FAIL")}
    assert {"vbus_abs VBUS", "vcm_abs IN+", "vcm_abs IN-", "vcm_rec IN+"} <= failed


def test_the_ambient_and_derating_policy_apply(cond):
    hot = copy.deepcopy(cond)
    hot["ambient"] = [0, 130]
    hot["derating"]["resistor_power"] = 0.25
    rep, _ = stress.check(NET, hot)
    failed = {(x["where"].split()[1], x["what"]) for x in _lines(rep, "FAIL")}
    assert ("INA229AIDGSR", "ta_rec ambient") in failed and ("GCM188R71H104KA57D", "op_temp_x7r ambient") in failed
    assert ("WSK25125L000FEA", "resistor power") in failed  # 1 W at 70 degC derated to 0.6 W at 130 degC, x 0.25


def test_a_net_with_no_rail_is_open_not_passed(cond):
    bare = copy.deepcopy(cond)
    del bare["rails"]["*/V3V3"]
    rep, _ = stress.check(NET, bare)
    assert rep.count("FAIL") == 0
    assert any(x["what"] == "vs_rec VS" and "no rail" in x["applied"] for x in _lines(rep, "OPEN"))


def test_rail_algebra_keeps_correlated_nets_correlated():
    nets = ["/A/BUS_IN", "/A/BUS_OUT", "/A/GND", "/A/SENSE"]
    r = stress.Rails({"*/GND": 0, "*/BUS_IN": [12, 40], "*/BUS_OUT": {"min": "BUS_IN - 0.061", "max": "BUS_IN"},
                      "/A/SENSE": {"min": "BUS_OUT", "max": "BUS_OUT"}}, nets)
    assert r.problems == []
    assert r.absolute("/A/BUS_OUT") == pytest.approx((11.939, 40))
    assert r.diff("/A/BUS_IN", "/A/SENSE") == pytest.approx((0, 0.061))  # through two named bounds, not 28 V
    assert r.diff("/A/BUS_IN", "/A/GND") == pytest.approx((12, 40))
    assert stress.Rails({"*/X": 1, "/A*": 2}, ["/A/X"]).problems == ["net /A/X: rails */X, /A* disagree"]
    assert stress.Rails({"*": 1, "*/X": 2}, ["/A/X"]).absolute("/A/X") == (2, 2)  # the more specific pattern wins
    assert "names no net" in stress.Rails({"/A": {"min": "NOPE", "max": 1}}, ["/A"]).problems[0]


def _netlist(path, comps, nets):
    """A minimal kicadsexpr netlist: comps [(ref, mpn)], nets {name: [(ref, pin)]}."""
    c = "".join(f'(comp (ref "{r}") (fields (field (name "MPN") "{m}")) (sheetpath (names "/")))' for r, m in comps)
    n = "".join(f'(net (code "{i}") (name "{name}") ' + "".join(f'(node (ref "{r}") (pin "{p}"))' for r, p in nodes)
                + ")" for i, (name, nodes) in enumerate(nets.items(), 1))
    path.write_text(f"(export (version \"E\") (components {c}) (nets {n}))\n")
    return path


def test_mosfet_gate_rides_on_its_source(tmp_path):
    net = _netlist(tmp_path / "q.net", [("Q1", "ISC035N10NM5LF2")],
                   {"/DRAIN": [("Q1", p) for p in "5678"], "/SRC": [("Q1", p) for p in "123"], "/GATE": [("Q1", "4")]})
    ok = {"ambient": [0, 70], "rails": {"/DRAIN": [12, 40], "/SRC": {"min": 0, "max": "DRAIN"},
                                        "/GATE": {"min": "SRC", "max": "SRC + 12"}}}
    rep, problems = stress.check(net, ok)
    assert problems == [] and rep.count("FAIL") == 0
    vgs = _lines(rep, "PASS", "vgs G")[0]
    assert vgs["applied"] == "0 V to 12 V to S" and vgs["margin"] == "8 V"
    assert _lines(rep, "PASS", "vds_rating D")[0]["applied"] == "0 V to 40 V to S"
    ok["rails"]["/GATE"] = {"min": "SRC", "max": "SRC + 25"}
    rep, _ = stress.check(net, ok)
    assert [x["what"] for x in _lines(rep, "FAIL")] == ["vgs G"]


def test_a_stand_alone_capacitor_is_checked_against_its_own_rated_voltage_row(tmp_path):
    net = tmp_path / "x.net"
    _netlist(net, [("C1", "CKG57NX7R2A106M500JJ")], {"/VIN": [("C1", "1")], "/GND": [("C1", "2")]})
    for volts, status in ((60, "PASS"), (90, "FAIL")):
        rep, _ = stress.check(net, {"ambient": [0, 70], "derating": {"capacitor_voltage": 0.8}, "rails": {"/VIN": volts, "/GND": 0}})
        line, = _lines(rep, what="capacitor voltage")
        assert line["status"] == status and "CKG57NX7R2A106M500JJ:rated_v" in rep.rows and "Rated Voltage" in line["cite"]
