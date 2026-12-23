"""HighSideSwitchMonitor: every requirement has a function, and every margin is >= 0."""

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


def test_alert_time_max_is_the_edge():
    """The bench limit covers the datasheet's planning figure, 1.5 conversions, and 10 us more breaks SHORT-ON-TJ."""
    t = A.alert_time_max()
    assert t >= 1.5 * A.T_CONV
    vth, gfs, tau = A.fet.param("vgs_th"), A.fet.param("gfs"), A.D["r1_ohm"] * A.D["c1_f"]
    tj = [A.short_on_tj(A.VBUS.max, A.I_FAULT, vth.min, gfs.typ, A.VBST_OFF.max, tau * f, 0.0, t_alert=t + 1e-5)
          for f in (A.RF.min * A.C1_LO, A.RF.max * A.C1_HI)]
    assert max(tj) > A.fet.param("tj_tstg").max
