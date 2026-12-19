"""Every block requirement whose margin moves with the block's operating ambient says so with an `ambient` field naming
the [design] range, and no other requirement carries one (eda.report.ambient, ambient_dependent)."""

import pytest

from eda import report
from eda.part import ROOT

BLOCKS = sorted(p.parent for p in (ROOT / "blocks").glob("*/analysis.py"))


@pytest.mark.parametrize("block", BLOCKS, ids=lambda p: p.name)
def test_ambient_field_matches_what_the_analysis_depends_on(block):
    declared = {r["id"] for r in report.requirements(block) if r.get("ambient")}
    depends = report.ambient_dependent(block)
    assert not depends - declared, f"margins move with ambient but state none: {sorted(depends - declared)}"
    assert not declared - depends, f"state an ambient their margin does not depend on: {sorted(declared - depends)}"


@pytest.mark.parametrize("block", BLOCKS, ids=lambda p: p.name)
def test_ambient_resolves_to_design_values_with_a_basis(block):
    for r in report.requirements(block):
        amb = r["ambient_c"]
        if amb:
            lo, hi, keys = amb
            assert lo < hi, r["id"]
            assert all(b != "no basis recorded" for _, _, b in keys), f"{r['id']}: an ambient value has no [basis]"


def test_ambient_field_shape(tmp_path):
    (tmp_path / "topology.toml").write_text('[design]\nta_min_c = 5.0\nta_max_c = 40.0\n[basis]\nta_min_c = "lab"\n')
    lo, hi, keys = report.ambient(tmp_path, {"id": "X", "ambient": ["design:ta_min_c", "design:ta_max_c"]})
    assert (lo, hi) == (5.0, 40.0) and keys[1] == ("ta_max_c", 40.0, "no basis recorded")
    assert report.ambient(tmp_path, {"id": "X"}) is None
    with pytest.raises(ValueError, match="names no numeric"):
        report.ambient(tmp_path, {"id": "X", "ambient": ["design:ta_min_c", "design:nope"]})
    with pytest.raises(ValueError, match="must be"):
        report.ambient(tmp_path, {"id": "X", "ambient": "0 to 70"})
