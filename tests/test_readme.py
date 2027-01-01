"""eda.readme: filling a block README template, its first draft, and that every block README is up to date."""

import re

import pytest

from eda import readme as R
from eda.param import Param
from eda.part import ROOT
from eda.wca import wca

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


@pytest.mark.parametrize("tag", ["{{nothing}}", "{{2*a}}", "{{1/a:g}}", "{{a:.1f}} {{b*2:g}}", "{{figure nothing | x}}", "{{figure sheet}}", "{{ref table t}}",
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
    R.fill(text, dict(n_req=1, n_met=1, status="x"), names)
    assert all("words of prose" in b or "math" in b for b in R.readme_problems(text))  # only the prose and the equations are left to write


WORDS = "word " * 130 + "\n\n"
EQUATION = "```math\nI = {{a}}\n```\n"
DIAGRAM = "```mermaid\nflowchart LR\n```\n"
README = ("# B\n{{status}}\n| Specification | Value |\n\n## Theory of Operation\n" + DIAGRAM + WORDS + "## Ports\n{{figure io | x}}\n| Port | Function |\n\n"
          "## Clock\n{{figure clock | x}}\n### How It Works\n" + EQUATION + WORDS + "| Set by | Function | Worst case |\n\n## Open Risks\n")


@pytest.mark.parametrize("old, says", [
    ("", None), ("| Specification | Value |", "no '| Specification"), ("| Port | Function |", "no '| Port"), ("## Open Risks\n", "Open Risks"),
    ("| Set by | Function | Worst case |", "section 'Clock' has a figure"), ("## Theory of Operation\n" + DIAGRAM + WORDS + "## Ports\n", "above the first"),
    ("{{status}}\n", "{{status}}"), (DIAGRAM, "mermaid"), (EQUATION, "math"),
    ("## Theory of Operation\n" + DIAGRAM + WORDS, "'## Theory of Operation' has 0 words"), ("### How It Works\n", "section 'Clock' has 0 words")])
def test_a_readme_that_lacks_part_of_the_standard_form_is_found(old, says):
    bad = R.readme_problems(README.replace(old, "") if old else README)
    assert not bad if says is None else any(says in b for b in bad)


def test_links_to_a_file_or_a_heading_that_does_not_exist_are_found(tmp_path):
    (tmp_path / "MATH.md").write_text("")
    pages = {"MATH.md": "## Fast Trip\n"}
    good = "# Top\n[a](#top) [b](MATH.md#fast-trip) [c](MATH.md) [d](https://x.org/y#z)"
    assert R.bad_links(tmp_path, good, pages) == []
    assert R.bad_links(tmp_path, "[a](#no) [b](MATH.md#slow) [c](NO.md)", pages) == [
        "no heading for #no", "no heading for MATH.md#slow", "no such file: NO.md"]


def test_every_other_template_is_a_page_after_the_readme(tmp_path):
    for n in ("ANALYSIS.in.md", "README.in.md", "notes.md"):
        (tmp_path / n).write_text("")
    assert [R.page(f).name for f in R.templates(tmp_path)] == ["README.md", "ANALYSIS.md"]


GOOD = ("## Claims\n\n## Trip\n\n**Requirements:** `A-1`\n\n## Pulse\n\n**Requirements:** none, no limit given\n\n"
        "## All Requirements\n{{requirements}}\n")


@pytest.mark.parametrize("old, new, says", [
    ("", "", None), ("## Claims", "## Other claims", "no section '## Claims'"), ("{{requirements}}", "", "no {{requirements}} table"),
    ("**Requirements:** `A-1`", "", "'Trip' needs one line"), ("`A-1`", "`A-2`", "no such requirement: A-2"),
    ("none, no limit given", "none", "does not say why")])
def test_an_analysis_page_that_breaks_the_format_is_found(old, new, says):
    bad = R.analysis_problems(GOOD.replace(old, new) if old else GOOD, {"A-1"})
    assert not bad if says is None else any(says in b for b in bad)


def test_a_hand_check_that_drifts_from_the_analysis_is_an_error():
    assert R.check_hands({"h": 1.01, "a": 1.0}, [("h", "a", 0.02)]) == {"h", "a"}
    with pytest.raises(ValueError, match="hand check h"):
        R.check_hands({"h": 1.05, "a": 1.0}, [("h", "a", 0.02)])


def test_the_requirement_table_says_how_and_where_each_one_is_judged():
    def req(statement, **inputs):
        return {"statement": statement, "limit": 5.0, "limit_si": 5.0, "unit": "V", "unit_si": "V",
                "margin": wca(lambda **k: 5 - sum(k.values()), **inputs)}
    rows = {"C": {**req("x", b=1.0), "kind": "check"}, "A-1": req("x", a=Param(min=1.0, max=2.0), b=1.0), "B": req("ESTIMATE: y", b=9.0)}
    out = R.requirement_table(GOOD, rows).splitlines()
    assert out[2:] == ["| `A-1` | requirement | 5 V | 2 V | corners of 1 | [Trip](#trip) |",
                       "| `B` | requirement | 5 V | -4 V **not met** | direct **(E)** | [analysis.py](analysis.py) |",
                       "| `C` | check | 5 V | 4 V | direct | [analysis.py](analysis.py) |"]  # requirements first


@pytest.mark.parametrize("block", sorted(p.parent.name for p in (ROOT / "blocks").glob("*/topology.toml")))
def test_the_first_analysis_draft_has_every_fixed_section(block):
    text = R.analysis_template(ROOT / "blocks" / block)
    assert R.analysis_problems(text, {"ID"}) == []


def test_a_block_with_a_schematic_needs_a_readme(tmp_path):
    (tmp_path / "blocks" / "B").mkdir(parents=True)
    (tmp_path / "blocks" / "B" / "B.kicad_sch").write_text("")
    assert R.check(tmp_path)[1] == ["B: a schematic but no README.in.md: eda.readme new B writes one"]


def test_every_block_readme_is_current():
    n, problems = R.check()
    assert n and not problems, "\n".join(problems)
