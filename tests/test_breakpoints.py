"""eda.breakpoints: the search finds the true edge, unguaranteed numbers are found by script, and an answer is about the world."""

import json
import shutil

import pytest

from eda import breakpoints as bp
from eda import part
from eda.part import ROOT

BUCK = ROOT / "blocks" / "LM65635Buck3V3"

TOPO = """[design]
load_a = 2.0
limit_v = 10.0
quiet_a = 1.0
chosen_a = 3.0
[basis]
load_a = "ASSUMPTION: nobody knows"
limit_v = "engineer: the limit"
quiet_a = "ESTIMATE: hardly matters"
chosen_a = "engineer: chosen"
"""
REQ = """[[req]]
id = "A-1"
statement = "load squared stays under the limit"
limit = "design:limit_v"
unit = "V"
"""
CODE = """from pathlib import Path
from eda.part import read_toml
from eda.report import limit
from eda.wca import wca
HERE = Path(__file__).parent
D = read_toml(HERE / "topology.toml")["design"]
def req_a_1():
    if D["load_a"] < 0.5:
        raise ValueError("too little load")
    return wca(lambda: limit(HERE, "A-1") - D["load_a"] ** 2 - 1e-6 * D["quiet_a"])
"""


@pytest.fixture
def block(tmp_path):
    d = tmp_path / "blocks" / "Toy"
    d.mkdir(parents=True)
    for name, text in (("topology.toml", TOPO), ("requirements.toml", REQ), ("analysis.py", CODE)):
        (d / name).write_text(text)
    bp.update(d, tmp_path)
    return d


def row(d, name):
    return next(b for b in bp.load(d)["assumptions"] if b["id"] == name)


def test_the_edge_is_the_true_one_on_the_passing_side(block):
    b = row(block, "load_a")
    assert b["above"]["edge"] ** 2 <= 10 and b["above"]["edge"] == pytest.approx(10 ** 0.5, rel=0.01)
    assert b["above"]["fails"] == ["A-1"] and b["below"]["edge"] == pytest.approx(0.5, rel=0.01)
    assert b["below"]["why"] == ["the analysis stops: too little load"]  # a model with no result is no pass


def test_only_what_nobody_guarantees_is_asked_and_only_when_it_is_near(block):
    assert {b["id"] for b in bp.load(block)["assumptions"]} == {"load_a", "quiet_a"}  # chosen values are no assumption
    assert row(block, "quiet_a")["above"] is None and row(block, "quiet_a")["matters"]
    assert {(b["id"], s): st for b, s, st in bp.states(block)} == {("load_a", "above"): "question", ("load_a", "below"): "far"}
    assert "No Attention Needed" in (block / "BREAKPOINTS.md").read_text()


def test_an_answer_outlives_a_design_change_until_the_edge_passes_it(block):
    root = block.parents[1]
    edge = bp.edge_of(row(block, "load_a"), "above")
    say = ["judge", "Toy", "load_a", "above", "holds", "--why", "the fuse opens at 3 A", "--who", "me", "--edge"]
    assert bp.main([*say, "2.5"], root) == 1  # not the edge that is there now
    assert bp.main([*say, f"{edge:.4g}"], root) == 0
    topo = block / "topology.toml"
    for limit, want in (("20.0", "far"), ("5.0", "reopened")):
        topo.write_text(TOPO.replace("limit_v = 10.0", f"limit_v = {limit}"))
        assert bp.problems(block, root) == [f"Toy: breaking points: the block changed since: run python -m eda.breakpoints Toy"]
        bp.update(block, root)
        got = {(b["id"], s): st for b, s, st in bp.states(block)}["load_a", "above"]
        assert got == ("holds" if want == "far" else want)
    assert bp.release_problems(block, root)


def test_a_measurement_past_the_edge_fails_the_gate(block):
    root = block.parents[1]
    assert bp.main(["measured", "Toy", "load_a", "above", "2.4", "--how", "first board, five units", "--who", "me"], root) == 0
    assert bp.release_problems(block, root) == [] and bp.problems(block, root) == []
    assert bp.main(["measured", "Toy", "load_a", "above", "3.9", "--how", "first board, five units", "--who", "me"], root) == 1
    assert "measured past its edge" in bp.problems(block, root)[0]


def test_typical_rows_are_found_and_the_scale_is_gone_afterwards():
    bp.margins(BUCK, only=["TJ-MAX", "UVLO-RISE"])
    assert "LM656x5-Q1:rth_jb" in part.TYPICAL and "LM656x5-Q1:ven_th_r_full" not in part.TYPICAL  # a row with limits is guaranteed
    normal = bp.margins(BUCK, only=["TJ-MAX"])["TJ-MAX"]
    assert bp.margins(BUCK, scale={"LM656x5-Q1:rth_jb": 2.0}, only=["TJ-MAX"])["TJ-MAX"] < normal and part.SCALE == {}
    assert bp.margins(BUCK, only=["TJ-MAX"])["TJ-MAX"] == normal


def test_the_recorded_edges_of_a_real_block_are_true():
    for b in bp.load(BUCK)["assumptions"]:
        for side, sign in (("below", -1), ("above", 1)):
            e = b[side]
            if not e or b["kind"] == "interface":
                continue
            full = b | {"keys": [b["id"]]} if b["kind"] == "design" else None
            if full is None:
                continue
            for k, passes in ((e["factor"] * 1.02 ** -sign, True), (e["factor"] * 1.03 ** sign, False)):
                m = bp.margins(BUCK, *bp.moved(full, k), only=e["fails"])
                assert (not bp.failed(m)) is passes, (b["id"], side, k)


def test_a_note_or_a_mark_does_not_make_it_stale_and_a_number_does(tmp_path):
    src = ROOT / "parts" / "Coilcraft" / "XAL6060"
    d = tmp_path / "parts" / "Coilcraft" / "XAL6060"
    shutil.copytree(src, d)
    ref, f = "XAL6060:v_op", d / "component.toml"
    before, text = bp.row_value_hash(ref, tmp_path), f.read_text()
    f.write_text(text.replace("[param.v_op]", '[param.v_op]\nremark = "x"'))
    assert bp.row_value_hash(ref, tmp_path) == before
    f.write_text(text.replace("[param.v_op]", '[param.v_op]\ntyp = 1'))
    assert bp.row_value_hash(ref, tmp_path) != before


def test_every_block_is_current():
    n, bad = bp.check()
    assert n >= 4 and bad == []
    for f in (ROOT / "blocks").glob("*/breakpoints.json"):
        assert json.loads(f.read_text())["together"]["factor"] >= 1
