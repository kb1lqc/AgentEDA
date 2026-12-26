"""eda.board: draw a board with a repeated block, keep the engineer's top sheet, lock the block sheets."""

import json
import re
import shutil
import subprocess

import pytest

from eda import board, board_docs, board_repo, board_updates, kicad, netcheck, peer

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


def problems_and_changes(folder):
    """check(), without the notes on documents this board has not made."""
    problems, notes = board.check(folder)
    return problems, [n for n in notes if n.startswith("locked/")]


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
    assert problems_and_changes(folder) == ([], [])


def test_new_references_are_not_an_edit(folder):
    edit(folder / "locked" / "HighSideSwitchMonitor.kicad_sch", '(reference "R1001")', '(reference "R7")')
    assert problems_and_changes(folder) == ([], [])


def test_a_newer_block_is_a_note_and_an_edit_to_the_old_one_is_not_overwritten(folder, monkeypatch):
    master = board.Board.master
    monkeypatch.setattr(board.Board, "master", lambda self, b: master(self, b).replace("POWER PATH", "NEW PATH"))
    path = folder / "locked" / "HighSideSwitchMonitor.kicad_sch"
    problems, notes = problems_and_changes(folder)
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


def test_sheets_hash_is_what_the_workflow_computes(folder):
    cmd = next(ln for ln in (folder / ".github/workflows/schematic-pdf.yml").read_text().splitlines() if "sha=$(find" in ln)
    (folder / "edited").mkdir()
    (folder / "edited" / "x.kicad_sch").write_text("x")
    (folder / "_autosave-x.kicad_sch").write_text("x")
    got = subprocess.run(["bash", "-c", cmd.strip() + '; echo "$sha"'], cwd=folder, capture_output=True, text=True, check=True).stdout.strip()
    assert got == board_docs.sheets_hash(folder)


def test_connector_and_processor_tables_follow_the_netlist(folder):
    nets = {"/V24": [("J1", "10", "x"), ("J1", "2", "x")], "/GND": [("J1", "1", "x")], "unconnected-(J1-3)": [("J1", "3", "x")]}
    assert board_docs.connector("J1", nets).splitlines()[2:] == ["| 1 | `GND` |", "| 2, 10 | `V24` |", "| 3 | open |"]
    comps = {"U2001": {"sheet": "/MCU/", "fields": {"Role": "U"}}, "R1011": {"sheet": "/Channels/CH0/", "fields": {}}}
    nets = {"/EN0": [("U2001", "4", "PE5_4"), ("R1011", "2", "2")], "/SCLK": [("U2001", "9", "PF7_9"), ("R1011", "1", "1")],
            "/PG": [("U2001", "5", "PE6_5"), ("R1011", "1", "1")]}
    table = board_docs.processor(board.Board(folder), "MCU", comps, nets)
    assert "| `EN` | `PE5` | open |" in table and "`PG` on `PE6`" in table and "SCLK" not in table


@pytest.mark.skipif(not shutil.which("kicad-cli"), reason="needs KiCad")
def test_the_first_docs_writes_a_draft(folder):
    edit(folder / "board.toml", "[[block]]", '[figures]\npower = ["Supply"]\n\n[[block]]')
    board_docs.docs(board.Board(folder))
    text = (folder / "README.in.md").read_text()
    assert "1000 to 1100 for CH0 to CH1" in text and "{{figure power |" in text and "{{processor MCU}}" in text
    with pytest.raises(ValueError, match="still to write"):
        board_docs.docs(board.Board(folder))


def test_metric_board_dimensions_are_refused():
    bad = lambda text: [p for p in board_docs.problems(text, {}) if "mils" in p]  # noqa: E731
    assert bad("a {{t:g}} mm board") and bad("6 cm² of copper") and not bad("a 62 mil board, 5 mA, 30 mΩ")


def test_board_review_is_recorded_and_goes_out_of_date(folder):
    (folder / "README.in.md").write_text("# T\n\n## Open Risks\n\n- The bus capacitors are missing.\n")
    assert any("no independent review" in n for n in board.check(folder)[1])
    assert "HighSideSwitchMonitor" in peer.board_brief(folder)
    rep = {"block": "TestBoard", "scope": "board", "sha": peer.digest(peer.files(folder, "board")), "reviewer": "x", "checked": ["y"], "findings": []}
    assert peer.refusals(folder, rep) == [] and peer.refusals(folder, rep | {"findings": [{"severity": "must"}]})
    peer.record(folder, rep)
    assert peer.changed(folder, "board") == []
    edit(folder / "README.in.md", "missing", "absent")
    assert any("changed since" in n for n in board.check(folder)[1])


@pytest.mark.skipif(not shutil.which("kicad-cli"), reason="needs KiCad")
def test_docs_follow_the_schematic(folder, monkeypatch):
    monkeypatch.setattr(board_docs, "block_numbers", lambda b: ({"CH": {"design.i_design_a": 6.0}}, [("CH", "HighSideSwitchMonitor", 58, 58)]))
    monkeypatch.setattr(board_docs, "problems", lambda text, comps: [])
    (folder / "README.in.md").write_text("# T\n\n{{status}}\n\n{{CH.design.i_design_a:g}} A\n\n{{processor MCU}}\n")
    board_docs.docs(board.Board(folder))
    page = (folder / "README.md").read_text()
    assert "6 A" in page and "`PE5`" in page and (folder / "TestBoard.pdf").read_bytes()[:4] == b"%PDF"
    assert [n for n in board.check(folder)[1] if "review" not in n] == []
    edit(folder / "TestBoard.kicad_sch", "Test board", "My board")
    assert len([n for n in board.check(folder)[1] if "older" in n]) == 2


def test_the_board_works_under_another_folder_name(folder):
    edit(folder / "board.toml", 'title =', 'name = "TestBoard"\ntitle =')
    moved = folder.rename(folder.parent / "agenteda_testboard")
    assert problems_and_changes(moved) == ([], [])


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


def test_updates_name_what_matters_to_the_board(tmp_path):
    """A small library with one block and one part, changed after the board was drawn."""
    root, folder = tmp_path / "lib", tmp_path / "B"
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=root, check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    blk, prt = root / "blocks" / "Blk", root / "parts" / "Mfr" / "P1"
    blk.mkdir(parents=True), prt.mkdir(parents=True), (folder / "locked").mkdir(parents=True)
    sheet = '(kicad_sch (hierarchical_label "IN" (shape input) (at 0 0 0)){})'
    (blk / "Blk.kicad_sch").write_text(sheet.format(""))
    (blk / "topology.toml").write_text('[role.U]\npart = "P1"\nmpn = "P1"\n[design]\ni_a = 6\n')
    (blk / "requirements.toml").write_text('[[req]]\nid = "A"\nstatement = "a"\nlimit = 1\nunit = "V"\n')
    (blk / "README.in.md").write_text("# Blk\n\n## Firmware\n\nx\n\n## Open Risks\n\ny\n")
    (prt / "component.toml").write_text('[part]\nmpn = "P1"\n[param.v_max]\nmax = 40\nunit = "V"\nnote = "a"\n')
    log = '[[rev]]\nn = 1\nstate = "Draft"\n[[rev.change]]\nn = 0\ndate = "2026-12-01"\ntext = "First version."\n'
    (blk / "lifecycle.toml").write_text(log)
    git("init", "-q"), git("add", "-A"), git("commit", "-qm", "one")
    (folder / "board.toml").write_text('name = "Brd"\n[[block]]\nname = "Blk"\nas = "X"\n')
    (folder / "parts.lock").write_text("# x\nP1@1 /X/ U1\nGONE LFS@1 / J1\n")
    lock = folder / "locked" / "blocks.lock"
    lock.write_text('{"agenteda": "%s"}' % git("rev-parse", "HEAD"))
    assert board_updates.updates(folder, root)[3] == {"Part GONE LFS": ["no longer in the library"]}
    (folder / "parts.lock").write_text("P1@1 /X/ U1\n")
    edit(prt / "component.toml", 'note = "a"', 'note = "b"\nreviewed = "x 2026-01-01"')
    git("commit", "-qam", "a mark and a note")
    assert board_updates.run(folder, root)[1] == 0 and not list((root / "out").rglob("*.md"))
    edit(prt / "component.toml", "max = 40", "max = 36")
    edit(blk / "topology.toml", "i_a = 6", "i_a = 5")
    edit(blk / "requirements.toml", "limit = 1", "limit = 2")
    edit(blk / "README.in.md", "\nx\n", "\nz\n")
    (blk / "Blk.kicad_sch").write_text(sheet.format(' (hierarchical_label "EN" (shape input) (at 0 9 0))'))
    (blk / "lifecycle.toml").write_text(log + '[[rev.change]]\nn = 1\ndate = "2026-12-02"\ntext = "Enable input."\n')
    git("commit", "-qam", "two")
    text = board_updates.run(folder, root)[2]
    for want in ("port `EN` added", "`v_max` changed: max 40 V → max 36 V", "`i_a` changed: 6 → 5", "`A` changed: 1 → 2 V", "README changed in: Firmware\n", "- **1.1** (2026-12-02): Enable input."):
        assert want in text
    assert "First version" not in text
    lock.write_text('{"agenteda": "%s"}' % ("0" * 40))
    with pytest.raises(ValueError, match="not in this AgentEDA clone"):
        board_updates.updates(folder, root)


def test_repository_files_follow_agenteda_and_keep_the_engineers_lines(folder):
    assert board_repo.outdated(folder) == [] and "agenteda-updates" in (folder / ".github/workflows/agenteda-updates.yml").read_text()
    (folder / "CLAUDE.md").write_text((folder / "CLAUDE.md").read_text().replace("never edit", "edit") + "\nMy rule.\n")
    (folder / ".gitignore").write_text("mine/\n")
    edit(folder / ".github/workflows/schematic-pdf.yml", "main", "old")
    assert sum("eda.board repo" in n for n in board.check(folder)[1]) == 3
    board_repo.write(folder)
    text = (folder / "CLAUDE.md").read_text()
    assert "never edit" in text and text.endswith("My rule.\n") and text.count("<!-- agenteda:") == 1
    assert (folder / ".gitignore").read_text().startswith("mine/\nedited/") and board_repo.outdated(folder) == []
    (folder / "CLAUDE.md").write_text("Only mine.\n")
    board_repo.write(folder)
    assert board_repo.outdated(folder) == [] and (folder / "CLAUDE.md").read_text().endswith("Only mine.\n")
    assert board_repo.outdated(board_repo.ROOT / "boards" / "X") == []


def test_repo_starts_git_and_asks_for_a_remote(folder):
    problems, _ = board_repo.repo(folder)
    assert (folder / ".git").is_dir() and "not committed" in problems[0] and "no remote" in problems[1]
    assert board_repo.slug("git@github.com:a/b.c.git") == board_repo.slug("https://github.com/a/b.c") == "a/b.c"


def test_github_side():
    flows = {"workflows": [{"path": f".github/workflows/{f}", "state": "active"} for f in board_repo.WORKFLOWS]}
    good = {"": {"has_issues": True, "default_branch": "main"}, "/actions/workflows?per_page=100": flows}
    run_of = lambda c: {"workflow_runs": [{"status": "completed", "conclusion": c, "html_url": "u"}]}  # noqa: E731
    calls = []

    def github(**over):
        answers = good | {f"/actions/workflows/{f}/runs?per_page=1": run_of("success") for f in board_repo.WORKFLOWS} | over

        def run(*cmd, cwd=None):
            calls.append(cmd)
            return "" if "POST" in cmd else json.dumps(answers.get(cmd[2].removeprefix("repos/o/r")))
        return board_repo.github("o/r", "main", run)
    weekly = "/actions/workflows/agenteda-updates.yml/runs?per_page=1"
    assert github() == ([], []) and not any("POST" in c for c in calls)
    assert "issues are off" in github(**{"": {"has_issues": False, "default_branch": "main"}})[0][0]
    assert "ended with failure" in github(**{weekly: run_of("failure")})[0][0]
    assert "first run started" in github(**{weekly: {"workflow_runs": []}})[1][0] and any("POST" in c for c in calls)
    assert len(github(**{"/actions/workflows?per_page=100": {"workflows": []}})[0]) == 2
