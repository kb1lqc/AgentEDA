"""eda.roles: a block's MPNs and the [design] numbers its analysis uses must describe the same parts."""

import re
import shutil

import pytest

from eda import netcheck, report, roles
from eda.part import ROOT

INA = ROOT / "blocks" / "INA229HighSideMonitor"
TPS = ROOT / "blocks" / "TPS48000HighSideSwitch"


def edited(tmp_path, block, *subs):
    copy = tmp_path / block.name
    shutil.copytree(block, copy, ignore=shutil.ignore_patterns("__pycache__"))
    text = (copy / "topology.toml").read_text()
    for old, new in subs:
        assert old in text, old
        text = text.replace(old, new, 1)
    (copy / "topology.toml").write_text(text)
    return roles.check(copy)[1]


def test_the_blocks_agree_and_every_series_role_is_listed():
    for block, n in ((INA, 4), (TPS, 15)):
        lines, problems = roles.check(block)
        assert problems == [] and len(lines) == n


@pytest.mark.parametrize("block, old, new, want", [
    (INA, "rshunt_ohm = 0.01", "rshunt_ohm = 0.005", "WSK2512R0100DEA has value 0.01, [design] rshunt_ohm is 0.005"),
    (INA, "WSK2512R0100DEA", "WSK2512R0500DEA", "WSK2512R0500DEA has value 0.05, [design] rshunt_ohm is 0.01"),
    (INA, 'rshunt_tol = "D"', 'rshunt_tol = "F"', "has tolerance D, [design] rshunt_tol is F"),
    (INA, "r_miso_ohm = 33.0", "r_miso_ohm = 330.0", "role R_MISO"),
    (INA, "r_alert_ohm = 10000.0", "r_alert_ohm = 4700.0", "role R_ALERT"),
    (INA, ', tolerance = "rshunt_tol"', "", "names no key for the tolerance"),
    (INA, 'design = {value = "r_alert_ohm"}\n', "", "role R_ALERT: no design"),
    (INA, 'value = "r_alert_ohm"', 'value = "r_alrt_ohm"', "r_alrt_ohm is not in [design]"),
    (INA, 'part = "WSK2512"', 'part = "WSK2512-LOW"', "is a WSK2512, the role's part is WSK2512-LOW"),
    (TPS, "ctmr_f = 6.8e-09", "ctmr_f = 1e-08", "role C_TMR"),
    (TPS, "cbst_rated_v = 50.0", "cbst_rated_v = 25.0", "has voltage 50, [design] cbst_rated_v is 25"),
    (TPS, 'cbst_dielectric = "X7R"', 'cbst_dielectric = "C0G"', "has dielectric X7R"),
    (TPS, 'cbst_tolerance = "+/-10%"', 'cbst_tolerance = "+/-5%"', "role C_BST"),
])
def test_a_disagreement_is_a_problem(tmp_path, block, old, new, want):
    problems = edited(tmp_path, block, (old, new))
    assert problems and want in problems[0]


def test_a_part_the_analysis_does_not_load(tmp_path):
    problems = edited(tmp_path, INA, ('part = "WSK2512"\nmpn = "WSK2512R0100DEA"', 'part = "WSK2512-LOW"\nmpn = "WSK25124L000DEA"'),
                      ("rshunt_ohm = 0.01", "rshunt_ohm = 0.004"))
    assert problems == ["role SHUNT: analysis.py does not load its part WSK2512-LOW", "analysis.py loads WSK2512, which no role uses"]


def test_a_design_range_or_choice():
    assert roles.agrees("value", 0.01, [0.005, 0.02]) and not roles.agrees("value", 0.05, [0.005, 0.02])
    assert roles.agrees("dielectric", "X7R", ["C0G", "X7R"]) and not roles.agrees("value", 1.0, True)


def test_a_swapped_shunt_fails_the_report_and_the_netlist_check(tmp_path, monkeypatch, capsys):
    """The case nothing caught: topology and sheet both get a 50 mohm shunt, the analysis still uses 10 mohm."""
    root = tmp_path / "repo"
    root.mkdir()
    shutil.copytree(ROOT / "blocks", root / "blocks", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "parts").symlink_to(ROOT / "parts")
    topo = root / "blocks" / INA.name / "topology.toml"
    topo.write_text(topo.read_text().replace("WSK2512R0100DEA", "WSK2512R0500DEA"))
    net = tmp_path / "x.net"
    net.write_text((ROOT / "tests/fixtures/netlist/Fixture.net").read_text().replace("WSK2512R0100DEA", "WSK2512R0500DEA"))
    problems = netcheck.check(net, root)[0]
    assert len(problems) == 1 and "rshunt_ohm" in problems[0]
    monkeypatch.setattr(report, "ROOT", root)
    assert report.main([INA.name]) == 1
    out = capsys.readouterr().out
    assert "FAIL parts: role SHUNT" in out and re.search(r"FAIL: \S+ 8 of 8 requirements met, but the margins are not for", out)
    assert "not for the parts of the block" in (root / "out/report" / f"{INA.name}.md").read_text()


def test_a_what_if_only_notes_it(capsys):
    assert report.main([INA.name, "--design", "rshunt_ohm=0.005"]) == 0
    assert "NOTE role SHUNT" in capsys.readouterr().out
