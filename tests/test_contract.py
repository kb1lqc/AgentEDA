"""eda.contract: what one block gives against what the next was analyzed for."""

import json

from eda import contract
from eda.part import ROOT

GIVE = """[[gives]]
port = "V"
what = "voltage"
unit = "V"
nominal = "design:v"
tol = "design:tight"
up_to = "design:small_a"
[[gives]]
port = "V"
what = "voltage"
unit = "V"
nominal = "design:v"
tol = "design:loose"
up_to = "design:big_a"
[[gives]]
port = "V"
what = "current"
unit = "A"
high = "design:max_a"
"""
NEED = """[[needs]]
port = "V"
what = "voltage"
unit = "V"
nominal = "design:v"
tol = "design:tol"
[[needs]]
port = "V"
what = "current"
unit = "A"
"""


def make(root, load="0.4", edge=0.04):
    for name, text, design in (("Src", GIVE, "v = 3.3\ntight = 0.03\nloose = 0.05\nsmall_a = 0.6\nbig_a = 1.5\nmax_a = 3.0"),
                               ("Load", NEED + (f'high = "design:i"\n' if load else ""), f"v = 3.3\ntol = 0.03\ni = {load or 0}")):
        d = root / "blocks" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "contract.toml").write_text(text)
        (d / "topology.toml").write_text(f"[design]\n{design}\n")
    (root / "blocks" / "Load" / "breakpoints.json").write_text(json.dumps(
        {"assumptions": [{"id": "tol", "value": 0.03, "above": {"edge": edge}, "below": None}]}))
    return root


def run(root, copies=1):
    rows = contract.check({"N": [("Src", "Src", "V", 1), ("Load", "Load", "V", copies)]}, root)
    return {what: state for state, _, what, _ in rows}, rows


def test_the_promise_that_covers_the_total_load_counts(tmp_path):
    make(tmp_path)
    assert run(tmp_path)[0] == {"current": "OK", "voltage": "OK"}
    assert run(tmp_path, 2)[0]["voltage"] == "FAIL"  # 0.8 A: only the 5 % promise is left, and the load breaks at 4 %
    make(tmp_path, edge=0.06)
    assert run(tmp_path, 2)[0]["voltage"] == "EDGE"
    states, rows = run(tmp_path, 8)
    assert states == {"current": "FAIL", "voltage": "FAIL"} and "promises nothing for a step of 3.2 A" in rows[-1][3]


def test_a_block_that_does_not_say_is_a_question_and_never_a_pass(tmp_path):
    make(tmp_path, load="")
    states = [r[0] for r in run(tmp_path)[1]]
    assert states.count("NOT STATED") == 2 and "FAIL" not in states  # the load, and what follows if it is large


def test_a_net_nothing_feeds_says_what_the_source_must_be(tmp_path):
    make(tmp_path)
    rows = contract.check({"N": [("Load", "Load", "V", 1)]}, tmp_path)
    assert [r[0] for r in rows] == ["SOURCE", "SOURCE"] and "3.201 V to 3.399 V" in rows[1][3]


def test_the_library_blocks_keep_their_contracts(capsys):
    assert contract.main([], ROOT) == 0
    assert {f.parent.name for f in (ROOT / "blocks").glob("*/analysis.py")} == {f.parent.name for f in (ROOT / "blocks").glob("*/contract.toml")}
