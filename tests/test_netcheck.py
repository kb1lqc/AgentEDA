"""eda.netcheck on a fixture netlist (a real kicad-cli export of a two-block board), and on broken copies of it."""

from pathlib import Path

import pytest

from eda import kicad, netcheck
from eda.part import ROOT

BOARD = Path(ROOT) / "tests" / "fixtures" / "netlist"
NET = BOARD / "Fixture.net"


def test_fixture_board_passes_and_lock_is_current(tmp_path):
    problems, lines, summary, notes = netcheck.check(NET)
    assert problems == notes == [] and summary == "46 components, 2 block instances"
    assert netcheck.main([str(NET), "--lock", str(tmp_path / "parts.lock")]) == 0
    assert (tmp_path / "parts.lock").read_text() == (BOARD / "parts.lock").read_text()


def _comp(tree, ref):
    return next(c for c in kicad.find_all(tree, "comp") if kicad.field(c, "ref") == ref)


def _set_field(tree, ref, name, value):
    f = next(f for f in kicad.find_all(_comp(tree, ref), "field") if f[1][1] == name)
    f[2:] = [kicad.Q(value)]


def _net(tree, name):
    return next(n for n in kicad.find_all(tree, "net") if kicad.field(n, "name") == name)


def _move_node(tree, ref, pin, to):
    for n in kicad.find_all(tree, "net"):
        for x in [x for x in n if isinstance(x, list) and x[:1] == ["node"]]:
            if kicad.field(x, "ref") == ref and kicad.field(x, "pin") == pin:
                n.remove(x)
                _net(tree, to).append(x)
                return


def _problems(tmp_path, edit):
    tree = kicad.read(NET)
    edit(tree)
    (tmp_path / "x.net").write_text(kicad.dump(tree))
    return netcheck.check(tmp_path / "x.net")[0]


@pytest.mark.parametrize("edit, want", [
    (lambda t: _set_field(t, "R112", "MPN", "ERJ3EKF1002V"), ["R112 (R_MISO) MPN ERJ3EKF1002V", "differs from /SW1/"]),
    (lambda t: _set_field(t, "R112", "MPN", "NOPE123"), ["MPN 'NOPE123' is not in the library"]),
    (lambda t: _set_field(t, "C101", "PartRev", "7"), ["PartRev '7', library is at '1'"]),
    (lambda t: _set_field(t, "R211", "Role", "R_ALERT2"), ["Role R_ALERT2, not in topology",
                                                           "role R_ALERT has 0 components"]),
    (lambda t: _move_node(t, "U202", "10", "/SW2/SENSE_N"),
     ["connect CS-P", "connect CS-N is exact but /SW2/SENSE_N also has U202.IN+_10", "differs from /SW1/"]),
    (lambda t: _move_node(t, "C106", "1", "/SW1/GND"), ["connect MON-VS-BYPASS-VS", "differs from /SW1/"]),
])
def test_broken_netlists_fail(tmp_path, edit, want):
    problems = _problems(tmp_path, edit)
    for w in want:
        assert any(w in p for p in problems), (w, problems)


def test_failure_writes_no_lock(tmp_path):
    tree = kicad.read(NET)
    _set_field(tree, "C101", "PartRev", "7")
    (tmp_path / "x.net").write_text(kicad.dump(tree))
    assert netcheck.main([str(tmp_path / "x.net"), "--lock", str(tmp_path / "parts.lock")]) == 1
    assert not (tmp_path / "parts.lock").exists()
