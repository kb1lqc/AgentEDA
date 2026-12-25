"""eda.board: draw a board with a repeated block, keep the engineer's top sheet, lock the block sheets."""

import re
import shutil
import subprocess

import pytest

from eda import board, kicad, netcheck

TOML = """
title = "Test board"
date = "2026-12-25"
rev = "A"
company = "C"
author = "A"
repo = "test"
ground_at = [12, 36]
fed_by_connector = ["BUS_IN"]
[[block]]
name = "LM65635Buck3V3"
as = "Supply"
ref = 3000
at = [30, 12]
nets = {VIN = "V24", EN = "SUPPLY_EN"}
notes = ["{vout_nom_v} V, {iout_max_a} A"]
[[block]]
name = "STM32H723Core"
as = "MCU"
ref = 2000
at = [66, 12]
nets = {PE5 = "EN0", PF3 = "EN1"}
[[block]]
name = "HighSideSwitchMonitor"
as = "CH"
repeat = [0, 1]
sheet = "Channels"
ref = 1000
each = ["EN", "ALERT_N", "FAULT_N", "PGOOD_N", "CS_N", "BUS_OUT"]
pins = ["CS_N", "EN", "ALERT_N", "FAULT_N", "PGOOD_N"]
interrupt = ["ALERT_N", "FAULT_N"]
at = [110, 12]
[[part]]
ref = "R1"
plain = "resistor"
value = "0"
at = [146, 72]
nets = {1 = "V24", 2 = "GND"}
"""


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "TestBoard"
    d.mkdir()
    (d / "board.toml").write_text(TOML)
    assert board.draw(d) == ([], [])
    return d


def edit(path, old, new):
    path.chmod(0o644)
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def test_repeat_and_references(folder):
    text = (folder / "locked" / "HighSideSwitchMonitor.kicad_sch").read_text()
    assert {"R1001", "R1101"} <= set(re.findall(r'\(reference "([^"]+)"\)', text))
    top = kicad.read(folder / "TestBoard.kicad_sch")
    pins = {p[1] for s in top if isinstance(s, list) and s[0] == "sheet" for p in s if isinstance(p, list) and p[0] == "pin"}
    assert {"EN[0..1]", "BUS_OUT[0..1]", "SCLK"} <= pins and "EN0" not in pins
    assert (folder / "locked" / "Channels.kicad_sch").stat().st_mode & 0o222 == 0
    assert "3.3 V, 3 A" in (folder / "TestBoard.kicad_sch").read_text()


def test_top_sheet_is_never_written_again(folder):
    top = folder / "TestBoard.kicad_sch"
    edit(top, "Test board", "My board")
    mine = top.read_text()
    board.draw(folder)
    board.check(folder)
    assert top.read_text() == mine


def test_an_edited_block_is_restored_and_kept(folder):
    path = folder / "locked" / "HighSideSwitchMonitor.kicad_sch"
    good = path.read_text()
    edit(path, "POWER PATH", "MY PATH")
    problems, _ = board.check(folder)
    assert any("restored" in p for p in problems) and path.read_text() == good
    assert "MY PATH" in (folder / "edited" / path.name).read_text()
    assert board.check(folder) == ([], [])


def test_new_references_are_not_an_edit(folder):
    edit(folder / "locked" / "HighSideSwitchMonitor.kicad_sch", '(reference "R1001")', '(reference "R7")')
    assert board.check(folder) == ([], [])


def test_a_newer_block_is_a_note_and_an_edit_to_the_old_one_is_not_overwritten(folder, monkeypatch):
    master = board.Board.master
    monkeypatch.setattr(board.Board, "master", lambda self, b: master(self, b).replace("POWER PATH", "NEW PATH"))
    path = folder / "locked" / "HighSideSwitchMonitor.kicad_sch"
    problems, notes = board.check(folder)
    assert not problems and len(notes) == 1 and "POWER PATH" in path.read_text()
    edit(path, "POWER PATH", "MY PATH")
    problems, _ = board.check(folder)
    assert any("not restored" in p for p in problems) and "MY PATH" in path.read_text()
    assert board.draw(folder) == ([], []) and "NEW PATH" in path.read_text()
    assert "MY PATH" in (folder / "edited" / path.name).read_text()


def test_a_longer_repeat_names_the_pins_to_change(folder):
    edit(folder / "board.toml", "repeat = [0, 1]", "repeat = [0, 2]")
    problems, _ = board.draw(folder)
    assert len(problems) == 1 and "EN[0..2]" in problems[0] and "EN[0..1]" in problems[0]
    assert '"R1201"' in (folder / "locked" / "HighSideSwitchMonitor.kicad_sch").read_text()


def test_the_board_works_under_another_folder_name(folder):
    edit(folder / "board.toml", 'title =', 'name = "TestBoard"\ntitle =')
    moved = folder.rename(folder.parent / "agenteda_testboard")
    assert board.check(moved) == ([], [])


def test_unknown_port_is_refused(folder):
    edit(folder / "board.toml", 'VIN = "V24"', 'VINN = "V24"')
    with pytest.raises(ValueError, match="VINN"):
        board.check(folder)


def test_proposed_pins_keep_enables_safe_and_interrupts_apart(folder):
    got = board.propose_pins(folder)
    assert len(got) == 10
    lines = [re.sub(r"\D", "", p) for p, n in got.items() if n.startswith(("ALERT", "FAULT"))]
    assert len(set(lines)) == 4
    never = board.read_toml(board.ROOT / "blocks" / "STM32H723Core" / "topology.toml")["pinmap"]
    assert not set(got) & {*never["bootloader"], *never["debug"]}


@pytest.mark.skipif(not shutil.which("kicad-cli"), reason="needs KiCad")
def test_kicad_joins_the_channels(folder):
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", folder / "b.net", folder / "TestBoard.kicad_sch"], check=True, capture_output=True)
    nets = netcheck.read_netlist(folder / "b.net")[1]
    refs = lambda n: {x[0] for x in nets[n]}  # noqa: E731
    assert {"U2001", "R1011"} <= refs("/EN0") and {"U2001", "R1111"} <= refs("/EN1") and not refs("/EN0") & refs("/EN1") - {"U2001"}
    assert {"U2001", "U3001", "U1001", "U1101", "R1"} <= refs("GND")
    problems, _, _, notes = netcheck.check(folder / "b.net")
    assert problems == [] and len(notes) == 1
