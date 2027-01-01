"""eda.second: the brief holds no result of the first analysis, and differences are found by script."""

import shutil

import pytest

from eda import second
from eda.part import ROOT

NAME = "LM65635Buck3V3"


def test_agreement_is_held_to_the_margin_as_well_as_the_limit():
    v = second.verdict
    assert v(1.0, 1.04, 1.0) == "AGREE" and v(1.0, 1.2, 1.0) == "HIGHER" and v(1.0, 0.8, 1.0) == "LOWER"
    assert v(0.07, 0.03, 10.6) == "LOWER"  # 5 % of the limit would hide it
    assert v(0.01, -0.01, 10.0) == "OPPOSITE" and v(0.0, 0.0, 60.0) == "AGREE" and v(1.0, None, 1.0) == "NONE"


@pytest.fixture
def root(tmp_path):
    for d in ("parts", "eda"):
        (tmp_path / d).symlink_to(ROOT / d)
    shutil.copytree(ROOT / "blocks" / NAME, tmp_path / "blocks" / NAME, ignore=shutil.ignore_patterns("figures", "__pycache__", "second.toml"))
    return tmp_path


def test_the_brief_holds_the_inputs_and_no_result(root):
    out = second.brief(NAME, root)
    names = {f.name for f in out.rglob("*") if f.is_file()}
    assert {"TASK.md", "requirements.json", "design.toml", "component.toml"} <= names
    assert not names & {"analysis.py", "calc.py", "README.md", "ANALYSIS.md", "BREAKPOINTS.md", "breakpoints.json", "second.toml", "contract.toml"}
    assert "[coverage]" not in (out / "design.toml").read_text()


def test_compare_record_resolve_and_going_out_of_date(root, monkeypatch):
    ours = {"A": (1.0, 10.0, "V"), "B": (2.0, 10.0, "V")}
    monkeypatch.setattr(second, "now", lambda b, r=None: ours)
    assert second.problems(NAME, root) == ["no second analysis: eda.second brief, then a fresh agent"]
    with pytest.raises(ValueError, match="missing: B"):
        second.compare(NAME, {"block": NAME, "reviewer": "x", "results": [{"id": "A", "margin": 1.0}]}, root)
    rows = second.compare(NAME, {"block": NAME, "reviewer": "x", "results": [{"id": "A", "margin": 1.01}, {"id": "B", "margin": -1.0}]}, root)
    second.write(NAME, {"date": "2026-12-31", "reviewer": "x"}, rows, root)
    assert second.problems(NAME, root) == ["B: OPPOSITE, not resolved"]
    ours["B"] = (-1.0, 10.0, "V")  # corrected to what the second analysis found
    assert second.problems(NAME, root) == []
    ours["B"] = (3.0, 10.0, "V")
    assert second.problems(NAME, root) == ["B: our margin has moved since it was compared"]
    assert second.main(["resolve", NAME, "B", "--text", "the second one left out the ripple term"], root) == 0
    assert second.problems(NAME, root) == []
    again = second.compare(NAME, {"block": NAME, "reviewer": "x", "results": [{"id": "A", "margin": 1.01}, {"id": "B", "margin": -1.0}]}, root)
    second.write(NAME, {"date": "2026-12-31", "reviewer": "x"}, again, root)
    second.main(["resolve", NAME, "B", "--text", "the second one left out the ripple term"], root)
    assert second.compare(NAME, {"block": NAME, "reviewer": "x", "results": [{"id": "A", "margin": 1.01}, {"id": "B", "margin": -1.0}]}, root)[1]["resolved"]
