"""TPS48000HighSideSwitch: every requirement margin >= 0 (two known open items are strict xfails), and worked examples
against the AgentEDA-Blocks 4cc8c4f outputs (benches/TPS48000HighSideSwitch/docs/design-analysis/values.json)."""

import pytest

from eda import report

from . import analysis as A

HERE = A.HERE
RESULTS = {r["id"]: r for r in report.evaluate(HERE)}
OPEN = {  # accepted FAILs of the old design, each an open item; a fix makes the test an unexpected pass (strict)
    "GATE-OVERLAP": "OI-GGOOD: V(G_GOOD) max 0.24 V above V(BST-SRC) ON min, accepted residual risk",
    "AVALANCHE-CLAMP": "OI-AVALANCHE: no TVS, the clamp at V(BR)DSS has no upper bound",
}


@pytest.mark.parametrize("rid", [pytest.param(r, marks=pytest.mark.xfail(reason=OPEN[r], strict=True)) if r in OPEN
                                 else r for r in sorted(RESULTS)])
def test_margin(rid):
    assert RESULTS[rid]["margin"].min >= 0, f"{rid}: {RESULTS[rid]['statement']}"


def test_every_requirement_has_a_function():
    assert all(hasattr(A, report.fn_name(r["id"])) for r in report.requirements(HERE))


OLD = {  # requirement: old margin from values.json (limit - value), or the printed margin
    "UVLO-RISE": 10.6 - 10.527457831787924,
    "OV-RISE": 13.203196145414186 - 13.2,
    "EN-PIN-40V": 65.0 - 5.417169914292045,
    "OV-PIN-40V": 70.0 - 3.4170334394687085,
    "SC-TRIP-MIN": 6.778640190441878 - 6.0,
    "SOFT-SHUNT-P": 1.0 - 0.9365583223039301,
    "SOFT-FET-TJ": 175.0 - 111.62864989339184,
    "FET-TJ": 175.0 - 49.39031457630716,
    "SHUNT-P": 1.0 - 0.16378057743875202,
    "SHUNT-ELEM-T": 170.0 - 56.378057743875175,
    "TPS-TJ": 150.0 - 40.20908968683883,
    "TURNON-TJ": 175.0 - 95.3624155248394,
    "TURNON-SOA": 1.0 - 0.8566537135112968,
    "TURNON-VMAX": 45.0 - 40.0,
    "FAULT-TJ": 175.0 - 116.67122677308483,
    "FAULT-I-LIMIT": 312.49812692944073 - 100.0,
    "FAULT-ID-PULSE": 556.0,
    "FAULT-CS": 100.0 - 0.45445225,
    "AVALANCHE-E": 0.398 - 41.666666666666664e-3,
    "CBST-MIN": 359.55e-9 - 159.5785e-9,
    "GATE-OVERLAP": -0.2400000000000002,
    "C1-VOLTAGE": 100.0 - 53.86,
}


@pytest.mark.parametrize("rid", sorted(OLD))
def test_matches_old_analysis(rid):
    assert RESULTS[rid]["margin"].min == pytest.approx(OLD[rid], rel=2e-3)


def test_divider_current_matches_old_print():
    """The old report prints the divider current range as 19.21 to 19.68 uA (0.01 uA steps)."""
    assert 20e-6 - RESULTS["DIV-I-MAX"]["margin"].min == pytest.approx(19.68e-6, abs=0.005e-6)
    assert 10e-6 + RESULTS["DIV-I-MIN"]["margin"].min == pytest.approx(19.21e-6, abs=0.005e-6)


def test_ratings_rows_match_old_table():
    """Section 10 of the old report: raw margins (rating minus applied) of a few rows."""
    rows = {n: (lo, hi, r) for n, lo, hi, r in A.ratings()}
    lo, hi, r = rows["FLT sink current"]
    assert r.max - hi == pytest.approx(9.656e-3, rel=1e-3)
    lo, hi, r = rows["ERJ-3EKF R_top power at 40 V"]
    assert r.max - hi == pytest.approx(97.72e-3, rel=1e-3)


def test_divider_nodes_without_leakage():
    """With no pin current the ladder is a plain divider: V(EN/UVLO) = VIN (r2 + r3) / (r1 + r2 + r3)."""
    v_en, v_ov = A.nodes(40.0, 536e3, 30.1e3, 51.1e3, 0.0, 0.0)
    assert v_en == pytest.approx(40.0 * 81.2e3 / 617.2e3)
    assert v_ov == pytest.approx(40.0 * 51.1e3 / 617.2e3)


def test_zth_ends():
    assert A.zth(0.0) == 0.0
    assert A.zth(1.0) == A.RTHJC
    assert A.zth(1e-5) == pytest.approx(A.ZT[0][1])
