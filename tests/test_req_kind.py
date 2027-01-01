"""Requirements and checks (kind = "check" in requirements.toml): how eda.report counts them, and that eda.peer ignores the kind."""

import pytest

from eda import peer, report
from eda.param import Param


def _r(rid, margin, kind=None):
    return {"id": rid, "margin": Param(min=margin, max=margin), **({"kind": kind} if kind else {})}


def test_counts_name_requirements_and_checks_apart():
    rows = [_r("A", 1.0), _r("B", -1.0), _r("C", 0.5, "check")]
    assert report.counts(rows) == "1 of 2 requirements and 1 of 1 checks met"
    assert report.counts(rows + [_r("D", 2.0, "spec")]) == "1 of 2 requirements, 1 of 1 checks and 1 of 1 specifications met"
    assert report.is_check({"id": "D", "kind": "spec"})
    assert report.counts([_r("A", 1.0)]) == "1 of 1 requirements met"


def test_a_kind_that_is_neither_is_an_error():
    assert report.is_check({"id": "X", "kind": "check"}) and not report.is_check({"id": "X"})
    with pytest.raises(ValueError, match="kind 'other'"):
        report.is_check({"id": "X", "kind": "other"})


def test_the_independent_review_does_not_see_the_kind(tmp_path):
    d = tmp_path / "B"
    d.mkdir()
    row = '[[req]]\nid = "A"\nstatement = "s"\nlimit = 1.0\nunit = "V"\n'
    (d / "requirements.toml").write_text(row)
    before = peer.files(d, "design")["requirements.toml"]
    (d / "requirements.toml").write_text(row.replace('id = "A"\n', 'id = "A"\nkind = "check"\n'))
    assert peer.files(d, "design")["requirements.toml"] == before
    (d / "requirements.toml").write_text(row.replace('"s"', '"t"'))
    assert peer.files(d, "design")["requirements.toml"] != before
