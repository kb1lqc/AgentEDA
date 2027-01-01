"""eda.counted on small blocks modelled on the violations reviews found (STM32H723Core 1.6 and 1.7,
LM65635Buck3V3's C_INHF). The analyses are read, never run."""

import pytest

from eda import counted
from eda.part import ROOT

TOPOLOGY = """
[role.C_A]
part = "GCM21B"
mpn = "GCM21BR71E105KA56L"
design = {value = "ca_f"}

[role.C_B]
part = "GCM188"
mpn = "GCM188R71H104KA57D"
design = {value = "cb_f"}

[role.C_HF]
part = "GCM21B"
mpn = "GCM21BR72A104KA37L"
design = {}

[role.C_X]
part = "GCM188"
mpn = "GCM1885C2A100JA16D"
design = {value = "cx_f"}

[role.Y]
part = "ABM8-25.000MHZ-10-D1G-T"
mpn = "ABM8-25.000MHZ-10-D1G-T"

[[connect]]
id = "REF"
contains = ["C_A.1", "C_B.1", "C_HF.1", "U.1"]

[[connect]]
id = "XTAL"
contains = ["C_X.1", "Y.1"]

# two groups that share a member are one net
[[connect]]
id = "GND"
contains = ["C_A.2", "C_B.2", "C_X.2", "U.GND"]

[[connect]]
id = "HF-GND"
contains = ["C_HF.2", "U.GND"]

[design]
ca_f = 1e-6
cb_f = 1e-7
cx_f = 1e-11
"""

ANALYSIS = """
D = read_toml(HERE / "topology.toml")["design"]
xtal = load("ABM8-25.000MHZ-10-D1G-T")
SEL_HF = load("GCM21B").select("0.1uF", "100V", "X7R", "+/-10%")
TOTAL = D["ca_f"] + D["cb_f"]


def helper():
    return TOTAL


def req_cap_max():
    return helper()


def req_cap_min():
    return D["ca_f"]


def req_volt():
    return min(SEL_HF.row.v, D["ca_f"] + D["cb_f"])


def req_xtal():
    return xtal.param("esr")
"""

REQUIREMENTS = "".join(f'[[req]]\nid = "{i}"\n' for i in ("CAP-MAX", "CAP-MIN", "VOLT", "XTAL"))


def block(tmp_path, extra="", analysis=ANALYSIS):
    (tmp_path / "topology.toml").write_text(TOPOLOGY + extra)
    (tmp_path / "requirements.toml").write_text(REQUIREMENTS)
    (tmp_path / "analysis.py").write_text(analysis)
    return counted.check(tmp_path)


def test_reads_through_helpers_module_values_and_a_literal_select(tmp_path):
    status, _ = block(tmp_path)
    assert status["C_A"] == ["CAP-MAX", "CAP-MIN", "VOLT"]
    assert status["C_B"] == ["CAP-MAX", "VOLT"]
    assert status["C_HF"] == ["VOLT"]
    assert status["C_X"] == []


def test_parallel_and_load_capacitors_left_out_are_findings(tmp_path):
    _, findings = block(tmp_path)
    assert sorted(findings) == [
        "LOAD NOT COUNTED C_X beside Y in XTAL",
        "PARALLEL NOT COUNTED C_B beside C_A in CAP-MIN",
        "PARALLEL NOT COUNTED C_HF beside C_A in CAP-MAX",
        "PARALLEL NOT COUNTED C_HF beside C_A in CAP-MIN",
    ]


def test_counting_them_passes(tmp_path):
    fixed = ANALYSIS.replace('return D["ca_f"]\n', 'return TOTAL + SEL_HF.row.c\n') \
        .replace("return helper()", "return helper() + SEL_HF.row.c") \
        .replace('xtal.param("esr")', 'xtal.param("esr"), D["cx_f"]')
    assert block(tmp_path, analysis=fixed)[1] == []


def test_exclusion_is_written_with_its_reason(tmp_path):
    _, findings = block(tmp_path, '\n[counted]\nexclude = {"C_HF" = "why", "C_B:CAP-MIN" = "why", "C_X:XTAL" = "why"}\n')
    assert findings == []


@pytest.mark.parametrize("entry", ['"C_HF" = ""', '"C_NONE" = "why"', '"C_A:CAP-MIN" = "why"'])
def test_exclusion_that_excludes_nothing_is_a_finding(tmp_path, entry):
    _, findings = block(tmp_path, f"\n[counted]\nexclude = {{{entry}}}\n")
    assert any("excludes nothing" in f for f in findings)


def test_design_table_alone_reads_no_key(tmp_path):
    status, _ = block(tmp_path, analysis=ANALYSIS.replace('return D["ca_f"]\n', "return len(D)\n"))
    assert "CAP-MIN" not in status["C_A"]


def test_every_block_is_read():
    for analysis in (ROOT / "blocks").glob("*/analysis.py"):
        status, _ = counted.check(analysis.parent)
        assert any(status.values()), analysis.parent.name
