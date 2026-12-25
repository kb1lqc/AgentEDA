"""eda.coverage: every limiting row of a block's parts is a requirement limit, read, left to eda.stress, excluded or OPEN."""

from eda import coverage

TOPOLOGY = '''
[role.Q1]
part = "ISC035N10NM5LF2"
mpn = "ISC035N10NM5LF2"

[role.R1]
part = "ERJ-3EKF"
mpn = "ERJ3EKF1002V"

[design]
[basis]

[coverage]
"ISC035N10NM5LF2:esd_none" = "not a row"
"ISC035N10NM5LF2:soa_tc25_*" = "TC 125 degC curves are the worst case; owner: this block"
'''

REQS = '''
[[req]]
id = "FET-TJ"
statement = "test"
limit = "ISC035N10NM5LF2:tj_tstg.max"
unit = "degC"
'''

ANALYSIS = '''
from eda.part import load
from eda.wca import wca
fet = load("ISC035N10NM5LF2")

def req_fet_tj():
    fet.param("vgs")
    fet.param("soa_tc125_1ms_40v")
    return wca(lambda: 1.0, unit="degC")
'''


def block(tmp_path, topology=TOPOLOGY):
    d = tmp_path / "Blk"
    d.mkdir()
    (d / "topology.toml").write_text(topology)
    (d / "requirements.toml").write_text(REQS)
    (d / "analysis.py").write_text(ANALYSIS)
    return d


def test_family_and_applies():
    assert coverage.family("soa_tc125_1ms_40v") == "soa_tc125"
    assert coverage.applies({"parts": ["GCM188R71H104KA57"]}, ["GCM188R71H104KA57D"])
    assert not coverage.applies({"parts": ["GCM1885C1H101GA16"]}, ["GCM188R71H104KA57D"])
    assert coverage.applies({}, ["X"])


def test_limiting_rows_group_soa_curves():
    raw = {"param": {
        "vgs": {"kind": "abs_max", "name": "Gate-source voltage"},
        "rds": {"kind": "electrical", "name": "On resistance"},
        "soa_tc25_1us_12v": {"kind": "electrical", "curve": True, "name": "Drain current limit, SOA, TC = 25 degC"},
        "soa_tc25_1ms_40v": {"kind": "electrical", "curve": True, "name": "Drain current limit, SOA, TC = 25 degC"},
        "zth_single_1ms": {"kind": "thermal", "curve": True, "name": "Transient thermal impedance"},
    }}
    lines = coverage.limiting_rows(raw)
    assert [(k, rows) for k, rows, _, _ in lines] == [
        ("vgs", ["vgs"]), ("soa_tc25_*", ["soa_tc25_1us_12v", "soa_tc25_1ms_40v"])]


def test_block_coverage(tmp_path):
    lines, unknown = coverage.coverage(block(tmp_path))
    by = {(r["value"], r["key"]): r for r in lines}
    assert by[("ISC035N10NM5LF2", "tj_tstg")]["status"] == "limit FET-TJ"
    assert by[("ISC035N10NM5LF2", "vgs")]["status"] == "read"
    assert by[("ISC035N10NM5LF2", "soa_tc125_*")]["status"] == "read"
    assert by[("ISC035N10NM5LF2", "soa_tc25_*")]["status"] == "excluded"
    assert by[("ISC035N10NM5LF2", "vds_rating")]["status"] == "stress"      # check_pins
    assert by[("ERJ-3EKF", "p70")]["status"] == "stress"                     # resistor power through calc.py
    assert by[("ISC035N10NM5LF2", "ptot_tc25")]["status"] == "OPEN"
    assert unknown == ["ISC035N10NM5LF2:esd_none"]
    text, ok = coverage.render("Blk", lines, unknown)
    assert not ok and text[-1].startswith("FAIL: Blk ")
    assert "  UNKNOWN | [coverage] ISC035N10NM5LF2:esd_none names no limiting row of this block's parts" in text
    assert any(t.startswith("  OPEN | ptot_tc25 | abs_max | ") and "| unchecked: " in t for t in text)


def test_main_unknown_block(capsys):
    assert coverage.main(["NoSuchBlock"]) == 1
    assert capsys.readouterr().out.startswith("FAIL: no block NoSuchBlock")


def test_draft_block_without_analysis(tmp_path):
    d = tmp_path / "Draft"
    d.mkdir()
    (d / "topology.toml").write_text('[role.Q1]\npart = "ISC035N10NM5LF2"\nmpn = "ISC035N10NM5LF2"\n')
    lines, unknown = coverage.coverage(d)
    assert unknown == [] and {r["status"] for r in lines} <= {"stress", "OPEN"}
    assert any(r["key"] == "soa_tc25_*" and r["status"] == "OPEN" for r in lines)
    assert coverage.main([str(d)]) == 1


def test_family_role_takes_the_variant_its_mpn_orders(tmp_path):
    d = tmp_path / "Fam"
    d.mkdir()
    (d / "topology.toml").write_text('[role.U]\npart = "LM656x5-Q1"\nmpn = "LM65635SRZTRQ1"\n')
    lines, unknown = coverage.coverage(d)
    assert not unknown and {r["value"] for r in lines} == {"LM656x5-Q1"}
    assert "rec_iout" in {r["key"] for r in lines}  # a row only the variants have
    assert coverage.role_variant("LM656x5-Q1", "LM65645SRZTRQ1") == "LM65645-Q1"
    assert coverage.role_variant("LM65635-Q1", "") == "LM65635-Q1"
    assert coverage.role_variant("ERJ-3EKF", "ERJ3EKF1002V") is None
