"""eda.report --design: a what-if run on a temporary copy of a block with [design] values replaced."""

import pytest

from eda import report

TOPO = '[role.U]\npart = "X"\n\n[design]\nta_max_c = 40.0\nl_uh = [0.5, 1.0]\n\n[basis]\nta_max_c = "x"\n'


def test_with_design_replaces_only_design_values():
    out = report.with_design(TOPO, {"ta_max_c": "85.0", "l_uh": "[2.0]"})
    assert "ta_max_c = 85.0\nl_uh = [2.0]\n" in out
    assert '[basis]\nta_max_c = "x"\n' in out


def test_with_design_rejects_unknown_key_and_bad_value():
    with pytest.raises(KeyError):
        report.with_design(TOPO, {"nope": "1"})
    with pytest.raises(ValueError):
        report.with_design(TOPO, {"ta_max_c": "abc"})


def test_what_if_moves_a_margin(capsys):
    block = report.ROOT / "blocks" / "HighSideSwitchMonitor"
    base = {r["id"]: r["margin"].min for r in report.evaluate(block)}
    hot = {r["id"]: r["margin"].min for r in report.what_if(block, {"ta_max_c": "85.0"})}
    assert hot["SHUNT-ELEM-T"] < base["SHUNT-ELEM-T"]
    assert report.main(["HighSideSwitchMonitor", "--design", "nope=1"]) == 1
    assert capsys.readouterr().out.strip() == "FAIL: nope is not in topology.toml [design]"
