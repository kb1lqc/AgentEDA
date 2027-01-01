"""eda.peer: the reviewer's brief, what a record refuses, and that every block has a current independent review of both scopes."""

import json

import pytest

from eda import peer

RISK = "the start is not proven above the bus range"


@pytest.fixture
def block(tmp_path):
    d = tmp_path / "blocks" / "B"
    d.mkdir(parents=True)
    (d / "topology.toml").write_text("[design]\na = 1\n")
    (d / "requirements.toml").write_text('[[req]]\nid = "A"\nlimit = 1.0\n')
    (d / "B.kicad_sch").write_text("")
    (d / "README.in.md").write_text(f"# B\n## Open Risks\n- **Start.** So far {RISK}.\n")
    return d


def report(d, scope="design", **more):
    return {"block": "B", "scope": scope, "sha": peer.digest(peer.files(d, scope)), "reviewer": "r", "checked": ["x: y p.1"], "findings": [], **more}


def test_a_clean_report_is_recorded_and_a_later_change_makes_it_out_of_date(block, tmp_path):
    assert peer.problems(block) == ["B: no independent design review", "B: no independent page review"]
    for scope in peer.SCOPES:
        assert peer.refusals(block, report(block, scope)) == []
        peer.record(block, report(block, scope))
    assert peer.check(tmp_path) == (1, [])
    (block / "topology.toml").write_text("[design]\na = 2\n")
    assert peer.problems(block) == ["B: changed since the independent design review: topology.toml"]


def test_the_engineers_marks_do_not_make_a_review_out_of_date(block):
    peer.record(block, report(block))
    f = block / "requirements.toml"
    f.write_text(f.read_text() + 'reviewed = "x 2026-01-01 #abc"\n')
    assert peer.changed(block, "design") == []


@pytest.mark.parametrize("change, says", [
    ({"sha": "0"}, "changed after this review"), ({"checked": []}, "does not say who"), ({"block": "C"}, "for C"),
    ({"findings": [{"severity": "must", "where": "x", "problem": "p"}]}, "open finding: must"),
    ({"findings": [{"severity": "must", "where": "x", "problem": "p", "risk": "words the page does not have"}]}, "open finding"),
    ({"findings": [{"severity": "must", "where": "x", "problem": "p", "risk": RISK}]}, None)])
def test_a_report_with_something_left_is_refused(block, change, says):
    bad = peer.refusals(block, report(block, **change))
    assert not bad if says is None else says in bad[0]


def test_a_risk_may_be_quoted_from_the_rendered_page(block):
    (block / "README.in.md").write_text("# B\n## Open Risks\n- Accuracy is {{acc:g}} % over the whole input range.\n")
    (block / "README.md").write_text("# B\n## Open Risks\n- Accuracy is 1.5 % over the\n  whole input range.\n")
    f = {"severity": "should", "where": "x", "problem": "p", "risk": "1.5 % over the whole input range"}
    assert peer.refusals(block, report(block, findings=[f])) == []


def test_the_command_writes_a_brief_and_refuses_an_open_finding(block, tmp_path, capsys):
    assert peer.main(["brief", "B", "design"], tmp_path) == 0
    text = (tmp_path / "out" / "peer" / "B-design.md").read_text()
    assert peer.digest(peer.files(block, "design")) in text and "review everything" in text
    assert "Every fitted part that affects a result is counted" in text  # the engineer's rule: every design review checks it
    f = tmp_path / "r.json"
    f.write_text(json.dumps(report(block, findings=[{"severity": "must", "where": "x", "problem": "p"}])))
    assert peer.main(["record", "B", str(f)], tmp_path) == 1 and not (block / "peer.toml").exists()
    assert "FAIL: not recorded" in capsys.readouterr().out


def test_every_block_has_a_current_independent_review():
    n, bad = peer.check()
    assert n and not bad, "\n".join(bad)
