"""eda.block: it stops at the first step that is not done, and says DONE only when all are."""

import shutil

from eda import block
from eda.part import ROOT

SRC = ROOT / "blocks" / "HighSideSwitchMonitor"


def test_a_new_block_starts_at_its_requirements(tmp_path, capsys):
    (tmp_path / "blocks" / "New").mkdir(parents=True)
    assert block.main(["New"], tmp_path) == 1
    assert "NEXT: New: requirements, 0 of 14 steps done" in capsys.readouterr().out


def test_steps_run_in_order_and_done_needs_all_of_them(tmp_path, monkeypatch, capsys):
    (tmp_path / "blocks" / "B").mkdir(parents=True)
    monkeypatch.setattr(block, "STEPS", (("a", lambda d, r: []), ("b", lambda d, r: ["do x"]), ("c", lambda d, r: 1 / 0)))
    assert block.main(["B"], tmp_path) == 1
    assert capsys.readouterr().out == "ok | a\nb | do x\nNEXT: B: b, 1 of 3 steps done\n"
    monkeypatch.setattr(block, "STEPS", block.STEPS[:1])
    assert block.main(["B"], tmp_path) == 0 and "DONE: B" in capsys.readouterr().out


def test_both_reviews_are_steps_and_the_page_review_is_the_last():
    names = [n for n, _ in block.STEPS]
    assert names[-1] == "page review" and names.index("design review") < names.index("pages")


def test_only_a_known_fail_may_stay_unmet(tmp_path, monkeypatch):
    d = tmp_path / SRC.name
    shutil.copytree(SRC, d, ignore=shutil.ignore_patterns("__pycache__", "figures"))
    low = type("P", (), {"min": -1.0})()
    monkeypatch.setattr(block.report, "evaluate", lambda *a: [{"id": "A-1", "margin": low}, {"id": "B-2", "margin": low}])
    (d / "requirements.toml").write_text("# KNOWN FAILS: A-1 (the engineer decides). B-2 is not one.\n")
    assert block.analysis(d, ROOT) == ["B-2 is not met: change the design, or ask the engineer"]


def test_a_parallel_part_left_out_stops_the_block(monkeypatch):
    from eda import counted
    monkeypatch.setattr(counted, "check", lambda d, r: ({}, ["PARALLEL NOT COUNTED C2 beside C1 in R-1"]))
    assert block.counted_step(SRC, ROOT) == ["PARALLEL NOT COUNTED C2 beside C1 in R-1: count it, or ask the engineer (docs/BLOCK_ANALYSIS.md)"]
