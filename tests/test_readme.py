"""eda.readme: filling a block README template, its first draft, and that every block README is up to date."""

import re

import pytest

from eda import readme as R
from eda.part import ROOT

CIRCUITS = {"sheet", "divider"}


def fill(text, **nums):
    return R.fill(text, nums, CIRCUITS)


def test_numbers_are_scaled_and_formatted():
    assert fill("{{a*1e3:.1f}} mV, {{a}}, {{h}}, {{design.x:g}}", a=0.0456, h="2EE0h", **{"design.x": 6.0}) == "45.6 mV, 0.0456, 2EE0h, 6"


def test_figures_and_tables_are_numbered_and_referenced():
    out = fill("See {{ref table t}}.\n{{caption figure flow | Flow}}\n{{figure divider | Divider at {{v:g}} V}}\n"
               "{{caption table t | T}} {{ref figure divider}}", v=36.0)
    assert out.startswith("See Table 1.\n*Figure 1: Flow*\n")
    assert "[![Divider at 36 V](figures/divider.svg)](figures/divider.svg)\n\n*Figure 2: Divider at 36 V*" in out
    assert out.endswith("*Table 1: T* Figure 2")


@pytest.mark.parametrize("tag", ["{{nothing}}", "{{a:.1f}} {{b*2:g}}", "{{figure nothing | x}}", "{{figure sheet}}", "{{ref table t}}",
                                 "{{caption chart c | x}}", "{{caption table t | x}} {{caption table t | y}}"])
def test_a_tag_that_means_nothing_is_an_error(tag):
    with pytest.raises(ValueError):
        fill(tag, a=1.0)


def test_typed_numbers_are_found_but_not_names_and_labels():
    found = [m[0].strip() for m in R.TYPED.finditer("a 15 ft lead, 0.5 % off, 36 V bus, R12 and TPS48000 on 3 boards")]
    assert found == ["15 ft", "0.5 %", "36 V"]


@pytest.mark.parametrize("block", sorted(p.stem for p in (ROOT / "blocks").glob("*/*.kicad_sch")))  # a new block has no sheet yet
def test_the_first_draft_has_a_figure_per_circuit_a_row_per_port_and_only_known_tags(block):
    d = ROOT / "blocks" / block
    text, names = R.template(d), set(R.figures.circuits(d / f"{block}.kicad_sch"))
    assert set(re.findall(r"\{\{figure ([\w-]+) ", text)) == names
    assert all(f"| `{p}` |" in text for p in R.ports((d / f"{block}.kicad_sch").read_text(encoding="utf-8")))
    R.fill(text, dict(n_req=1, n_met=1), names)


def test_every_block_readme_is_current():
    n, problems = R.check()
    assert n and not problems, "\n".join(problems)
