"""eda.lc: transitions, guards, frozen releases, revise, dscheck, rollup, where-used and a fixture board."""

import re
import shutil

import pytest

from eda import lc
from eda.part import ROOT, review_rows, set_mark

PARTS = [("Panasonic", "ERJ-3EKF"), ("TexasInstruments", "INA229AIDGS"), ("Murata", "GCM188")]


@pytest.fixture
def root(tmp_path):
    for m, v in PARTS:
        shutil.copytree(ROOT / "parts" / m / v, tmp_path / "parts" / m / v)
    return tmp_path


def mark_all(folder, keys):
    for k in keys:
        set_mark(folder, k, f"tester 2026-12-07 {review_rows(folder)[k]['hash'][:12]}")


def release(root, name):
    it = lc.item(name, root)
    assert lc.move(it, "InReview", "tester", "", root) == []
    mark_all(it.folder, ["pins", "footprint"])
    assert lc.move(it, "Released", "tester", "", root) == []
    return it


def test_transition_table_and_who(root):
    it = lc.item("ERJ-3EKF", root)
    assert "not a transition" in lc.move(it, "Released", "tester", "", root)[0]
    assert any("--who" in p for p in lc.move(it, "InReview", "", "", root))


def test_release_needs_pins_and_footprint_reviewed(root):
    it = lc.item("INA229AIDGS", root)
    toml = it.folder / "component.toml"  # take the live footprint mark off the copy: this test starts without it
    toml.write_text(re.sub(r'\n\[footprint\]\nreviewed = "[^"]*"\n', "\n", toml.read_text()))
    assert lc.move(it, "InReview", "tester", "", root) == []
    problems = lc.move(it, "Released", "tester", "", root)
    assert problems == ["footprint not reviewed (unreviewed)"]  # pins carry a migrated mark
    mark_all(it.folder, ["footprint"])
    assert lc.move(it, "Released", "tester", "", root) == []
    rev = it.latest()
    assert rev["state"] == "Released" and rev["hash"] == lc.content_hash(it)
    assert [h["to"] for h in rev["history"]] == ["Draft", "InReview", "Released"]


def test_draft_to_inreview_needs_a_clean_check(root):
    it = lc.item("ERJ-3EKF", root)
    toml = it.folder / "component.toml"
    toml.write_text(toml.read_text().replace('kind       = "', 'kind       = "bogus', 1))
    assert any(p.startswith("eda.check:") for p in lc.move(it, "InReview", "tester", "", root))


def test_frozen_release_breaks_on_edit_not_on_marks_then_revise(root):
    it = release(root, "ERJ-3EKF")
    mark_all(it.folder, ["tol"])  # a review mark is not content
    assert lc.frozen_breaks([it]) == []
    toml = it.folder / "component.toml"
    toml.write_text(toml.read_text() + "\n[param.extra_row]\nname = \"x\"\n")
    assert "content changed" in lc.frozen_breaks([it])[0]
    assert lc.cmd_status(["ERJ-3EKF"], root) == 1
    assert lc.revise(it, "tester", "fix") == []
    assert (it.latest()["n"], it.state()) == (2, "Draft") and lc.frozen_breaks([it]) == []
    assert "only a" in lc.revise(it, "tester", "again")[0]


def test_deprecate_needs_reason(root):
    it = release(root, "ERJ-3EKF")
    assert any("needs --reason" in p for p in lc.move(it, "Deprecated", "tester", "", root))
    assert lc.move(it, "Deprecated", "tester", "superseded by ERJ-3EKF rev 2", root) == []


def test_dscheck(root, tmp_path):
    pdf = tmp_path / "ds.pdf"
    pdf.write_bytes(b"%PDF-1 one")
    it = lc.item("ERJ-3EKF", root)
    lcf = it.folder / "lifecycle.toml"  # start from a part with no datasheet recorded yet
    lcf.write_text("\n".join(ln for ln in lcf.read_text().split("\n") if not ln.startswith("datasheet_sha256")))
    assert "recorded" in lc.dscheck(it, pdf)
    assert "unchanged" in lc.dscheck(it, pdf)
    release(root, "ERJ-3EKF")
    pdf.write_bytes(b"%PDF-1 two")
    assert lc.dscheck(it, pdf).startswith("CHANGED")
    assert (it.latest()["n"], it.state()) == (2, "Draft")


def test_fixture_board_rollup_and_where_used(root):
    release(root, "ERJ-3EKF")
    b = root / "boards" / "Demo"
    b.mkdir(parents=True)
    (b / "parts.lock").write_text("# MPN@rev sheet ref\nERJ3EKF1002V@1 /INA1/ R1\nINA229AIDGSR@1 /INA1/ U1\n")
    state, down, problems = lc.board_state("Demo", root)
    assert (state, down, problems) == ("Draft", [("INA229AIDGS", "Draft")], [])
    assert lc.where_used(lc.item("ERJ-3EKF", root), root) == ["board Demo /INA1/ R1 (ERJ3EKF1002V@1)"]
    release(root, "INA229AIDGS")
    assert lc.board_state("Demo", root)[0] == "Released"
    (b / "parts.lock").write_text("NOPE123@1 / X1\n")
    assert "not in the library" in lc.board_state("Demo", root)[2][0]


def test_block_rollup(root):
    blk = root / "blocks" / "B"
    blk.mkdir(parents=True)
    (blk / "topology.toml").write_text('[role.RSHUNT]\npart = "ERJ-3EKF"\n')
    it = lc.item("B", root)
    lc.start(it)
    assert lc.effective(it, root) == ("Draft", [])
    release(root, "ERJ-3EKF")
    lc.write(it, [{**it.latest(), "state": "Released"}])
    assert lc.effective(it, root) == ("Released", [])
    p = lc.item("ERJ-3EKF", root)
    lc.move(p, "Deprecated", "tester", "end of life", root)
    assert lc.effective(it, root) == ("Deprecated", ["ERJ-3EKF"])
    assert lc.where_used(p, root) == ["block B"]


def test_an_external_part_holds_a_block_down(root):
    """A block whose analysis reads the MCU across its ports cannot be released before that part is."""
    b = root / "blocks" / "Port"
    b.mkdir(parents=True)
    (b / "topology.toml").write_text('[role.U]\npart = "ERJ-3EKF"\n\n[external]\nINA229AIDGS = "the chip at the ports"\n')
    assert [d.name for d in lc.uses(lc.item("Port", root), root)] == ["ERJ-3EKF", "INA229AIDGS"]
    assert lc.where_used(lc.item("INA229AIDGS", root), root) == ["block Port"]


def test_a_block_change_needs_a_changelog_entry(tmp_path):
    d = tmp_path / "blocks" / "Blk"
    d.mkdir(parents=True)
    (d / "topology.toml").write_text("[design]\na = 1\n")
    it = lc.Item(d)
    lc.start(it)
    assert lc.unlogged(it) == [] and lc.version(it) == "1"  # no sheet yet
    (d / "Blk.kicad_sch").write_text("(kicad_sch)")
    assert lc.unlogged(it) and lc.change(it, "x")  # text too short
    assert lc.change(it, "First version, as grilled.") == [] and lc.unlogged(it) == [] and lc.version(it) == "1.0"
    assert "nothing has changed" in lc.change(it, "Not a real change.")[0]
    (d / "topology.toml").write_text("[design]\na = 2\n")
    assert "changelog" in lc.unlogged(it)[0]
    assert lc.change(it, "Value a is 2.") == [] and lc.version(it) == "1.1"
    (d / "topology.toml").write_text("[design]\na = 3\n")
    assert lc.change(it, "Value a is 3.", amend=True) == [] and lc.version(it) == "1.1" and lc.unlogged(it) == []
    revs = it.revs()
    revs[-1]["state"] = "Released"
    lc.write(it, revs)
    assert "revise" in lc.change(it, "Not while it is released.")[0]
    assert lc.revise(it, "eng", "Second revision: more current.") == [] and lc.version(it) == "2.0"
    assert [v for v, *_ in lc.changelog(it.revs())] == ["2.0", "1.1", "1.0"]
