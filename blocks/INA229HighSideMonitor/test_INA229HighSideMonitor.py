"""INA229HighSideMonitor: every requirement margin >= 0, and worked examples against the AgentEDA-Blocks 4cc8c4f
outputs (benches/INA229HighSideMonitor/docs/design-analysis/values.json)."""

import pytest

from eda import report

from . import analysis as A

HERE = A.HERE
RESULTS = {r["id"]: r for r in report.evaluate(HERE)}


@pytest.mark.parametrize("rid", sorted(RESULTS))
def test_margin(rid):
    assert RESULTS[rid]["margin"].min >= 0, f"{rid}: {RESULTS[rid]['statement']}"


def test_every_requirement_has_a_function():
    assert all(hasattr(A, report.fn_name(r["id"])) for r in report.requirements(HERE))


@pytest.mark.parametrize("rid, old", [
    ("VSENSE-HEADROOM", 0.16384 - 60.47154762075217e-3),  # vsense_max_mv
    ("SHUNT-POWER", 1.0 - 0.36236983500000003),  # p_shunt_w
    ("SHUNT-ELEMENT-T", 170.0 - 106.28292857245117),  # t_element_c
    ("CAL-ERROR", (1.0 - 0.3747317080902738) / 100),  # err_fs_cal_pct
    ("INA-TJ", 78.96),  # report section 9, 4 significant figures
    ("DIFF-SHORT", 0.0),
    ("VIO-HIGH", 0.102),
    ("MISO-ROUT", 0.367),  # 367 ohm at the 1 mA row condition
])
def test_matches_old_analysis(rid, old):
    assert RESULTS[rid]["margin"].min == pytest.approx(old, rel=1e-3, abs=1e-12)


def test_rise_is_the_fixed_point():
    x = A.rise(6.0, 0.01, 0.0, 0.0, 25.0)
    assert x == pytest.approx(A.THETA * 36 * 0.01, rel=1e-12)  # TCR 0: R does not move, so x = theta I^2 R
    assert x == pytest.approx(36.0)  # theta 100 degC/W x 0.36 W


def test_calibration_removes_gain_terms():
    zero = dict(alpha=0.0, s_abs=0.0, t_cal=25.0, t_sh=25.0, t_amb=25.0, gs_drift=0.0, vos25=0.0, vos_drift=0.0,
                e_ref=0.0, q_cal=0.0)
    assert A.cal_error(6.0, tau=0.005, gserr=0.0005, **zero) == pytest.approx(0.0, abs=1e-12)
    assert A.cal_error(6.0, tau=0.0, gserr=0.0, **{**zero, "e_ref": 0.001}) == pytest.approx(0.006)
