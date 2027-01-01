"""eda.roles: a block's MPNs and the [design] numbers its analysis uses must describe the same parts."""

import re
import shutil

import pytest

from eda import block, netcheck, report, roles
from eda.part import ROOT

BLOCK = ROOT / "blocks" / "HighSideSwitchMonitor"


def edited(tmp_path, *subs):
    copy = tmp_path / BLOCK.name
    shutil.copytree(BLOCK, copy, ignore=shutil.ignore_patterns("__pycache__"))
    text = (copy / "topology.toml").read_text()
    for old, new in subs:
        assert old in text, old
        text = text.replace(old, new, 1)
    (copy / "topology.toml").write_text(text)
    return roles.check(copy)[1]


def test_the_block_agrees_and_every_series_role_is_listed():
    lines, problems = roles.check(BLOCK)
    assert problems == [] and len(lines) == 19  # 23 roles less U, U_MON, Q1 and D_OUT


def test_a_connection_to_a_role_that_is_gone_is_found(tmp_path):
    assert any("[[connect]] names GONE" in p for p in edited(tmp_path, ('"R_GATE.2"', '"GONE.2"')))


@pytest.mark.parametrize("old, new, want", [
    ("rshunt_ohm = 0.005", "rshunt_ohm = 0.01", "WSK25125L000FEA has value 0.005, [design] rshunt_ohm is 0.01"),
    ("WSK25125L000FEA", "WSK2512R0500FEA", "WSK2512R0500FEA has value 0.05, [design] rshunt_ohm is 0.005"),
    ('rshunt_tol = "F"', 'rshunt_tol = "D"', "has tolerance F, [design] rshunt_tol is D"),
    ("r_miso_ohm = 33.0", "r_miso_ohm = 330.0", "role R_MISO"),
    ("r_alert_ohm = 10000.0", "r_alert_ohm = 4700.0", "role R_ALERT"),
    (', tolerance = "rshunt_tol"', "", "names no key for the tolerance"),
    ('design = {value = "r_alert_ohm"}\n', "", "role R_ALERT: no design"),
    ('value = "r_alert_ohm"', 'value = "r_alrt_ohm"', "r_alrt_ohm is not in [design]"),
    ('part = "WSK2512"', 'part = "WSK2512-LOW"', "is a WSK2512, the role's part is WSK2512-LOW"),
    ("c1_f = 6.8e-09", "c1_f = 1e-08", "role C_GATE"),
    ("cbst_rated_v = 50.0", "cbst_rated_v = 25.0", "has voltage 50, [design] cbst_rated_v is 25"),
    ('cbst_dielectric = "X7R"', 'cbst_dielectric = "C0G"', "has dielectric X7R"),
    ('cbst_tolerance = "+/-10%"', 'cbst_tolerance = "+/-5%"', "role C_BST"),
])
def test_a_disagreement_is_a_problem(tmp_path, old, new, want):
    problems = edited(tmp_path, (old, new))
    assert problems and want in problems[0]


def test_a_part_the_analysis_does_not_load(tmp_path):
    problems = edited(tmp_path, ('part = "WSK2512"\nmpn = "WSK25125L000FEA"', 'part = "WSK2512-LOW"\nmpn = "WSK25124L000FEA"'),
                      ("rshunt_ohm = 0.005", "rshunt_ohm = 0.004"))
    assert problems == ["role SHUNT: analysis.py does not load its part WSK2512-LOW", "analysis.py loads WSK2512, which no role uses"]


def test_a_design_range_or_choice():
    assert roles.agrees("value", 0.01, [0.005, 0.02]) and not roles.agrees("value", 0.05, [0.005, 0.02])
    assert roles.agrees("dielectric", "X7R", ["C0G", "X7R"]) and not roles.agrees("value", 1.0, True)


def test_a_swapped_shunt_fails_the_report_and_the_netlist_check(tmp_path, monkeypatch, capsys):
    """The case nothing caught: topology and sheet both get a 50 mohm shunt, the analysis still uses 5 mohm."""
    root = tmp_path / "repo"
    root.mkdir()
    shutil.copytree(ROOT / "blocks", root / "blocks", ignore=shutil.ignore_patterns("__pycache__"))
    (root / "parts").symlink_to(ROOT / "parts")
    topo = root / "blocks" / BLOCK.name / "topology.toml"
    topo.write_text(topo.read_text().replace("WSK25125L000FEA", "WSK2512R0500FEA"))
    net = tmp_path / "x.net"
    net.write_text((ROOT / "tests/fixtures/netlist/Fixture.net").read_text().replace("WSK25125L000FEA", "WSK2512R0500FEA"))
    problems = netcheck.check(net, root)[0]
    assert len(problems) == 1 and "rshunt_ohm" in problems[0]
    monkeypatch.setattr(report, "ROOT", root)
    assert report.main([BLOCK.name]) == 1
    out = capsys.readouterr().out
    assert "FAIL parts: role SHUNT" in out and re.search(r"FAIL: \S+ \d+ of \d+ requirements, \d+ of \d+ checks and \d+ of \d+ specifications met, but the margins are not for", out)
    assert "not for the parts of the block" in (root / "out/report" / f"{BLOCK.name}.md").read_text()


def test_a_what_if_only_notes_it(capsys):
    assert report.main([BLOCK.name, "--design", "r_alert_ohm=12000.0"]) == bool(block.known_fails(BLOCK))  # the note itself fails nothing
    assert "NOTE role R_ALERT" in capsys.readouterr().out


def test_a_part_outside_the_ports_is_named_in_external(tmp_path):
    """The analysis may read a part the block does not hold, if topology.toml says which and why."""
    head = "[role.U]"
    assert edited(tmp_path / "a", (head, '[external]\nWSK2512 = "a role already"\n\n' + head)) == []
    assert edited(tmp_path / "b", (head, '[external]\nSTM32H723ZET6 = "the MCU"\n\n' + head)) == ["external STM32H723ZET6: analysis.py does not load it"]
    assert "external NOSUCH is not in the library" in edited(tmp_path / "c", (head, '[external]\nNOSUCH = "x"\n\n' + head))
    assert "external WSK2512 gives no reason" in edited(tmp_path / "d", (head, '[external]\nWSK2512 = ""\n\n' + head))
