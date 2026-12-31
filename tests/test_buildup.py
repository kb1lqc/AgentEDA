"""eda.buildup: the inputs of a requirement, followed through the analysis code."""

from types import SimpleNamespace

from eda import buildup, report, review
from eda.param import Param

SRC = '''
D = {"a_max": 1.0, "b_max": 2.0, "unused": 3.0}
mcu, other = load("MCU"), load("OTHER")
res = load("RES")
I_RUN = mcu.param("idd").max
I_NOT = mcu.param("not_read").max


def total(v):
    return I_RUN + D["a_max"] + sum(mcu.param(k).max for k in ("x", "y"))


def req_one():
    I_NOT = 0
    return total(3.3) + window(res) + I_NOT


def req_two():
    return D["b_max"]
'''


def module():
    def part(value):
        return SimpleNamespace(value=value, param=lambda k: Param(max=0.33, unit="A", name=k, ref=f"{value}:{k}", review="reviewed"))
    space = {"load": part, "window": lambda p: 0.0}
    exec(SRC, space)
    return SimpleNamespace(**space)


def test_inputs_are_only_those_the_requirement_reaches():
    rows, design, parts, written = buildup.inputs(module(), SRC, "req_one")
    assert list(rows) == ["MCU:idd"]             # not_read is hidden by a local of the same name
    assert design == ["a_max"]
    assert parts == ["RES"]                      # read by a shared function; OTHER is not reached
    assert written == ["mcu.param(k)"]           # the key is only known while the code runs: listed, not dropped
    assert buildup.inputs(module(), SRC, "req_two") == ({}, ["b_max"], [], [])


def test_values_print_what_the_row_has():
    assert buildup.values(Param(max=0.33, unit="A")) == "max 330 mA"
    assert buildup.values(Param(text="0.3 x VDD")) == "0.3 x VDD"


def test_math_is_the_section_that_names_the_requirement(tmp_path):
    (tmp_path / "ANALYSIS.md").write_text("# B\n\n## Heat\n\n**Requirements:** `TJ-MAX`\n\nP = 1 W\n\n## Time\n\n**Requirements:** `T-1`\n\nt\n")
    assert buildup.math(tmp_path, "TJ-MAX") == ("Heat", "P = 1 W")
    assert buildup.math(tmp_path, "TJ") is None


def test_every_requirement_of_every_block_has_inputs():
    for d in review.block_dirs():
        if not (d / "analysis.py").is_file():
            continue
        mod, src = report.load_analysis(d), (d / "analysis.py").read_text()
        for rid in review.req_rows(d):
            fn = getattr(mod, report.fn_name(rid))
            if (fn.__doc__ or "").startswith("Count, not a corner"):  # counted from topology.toml: no row or design value
                continue
            assert any(buildup.inputs(mod, src, report.fn_name(rid))), f"{d.name}:{rid}"
