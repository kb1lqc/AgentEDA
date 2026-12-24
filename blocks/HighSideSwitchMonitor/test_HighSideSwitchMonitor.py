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


def test_shorter_load_cable():
    """What README.md says of a load cable shorter than 12 ft: 9 ft holds, 6 ft can trip other channels, 3 ft overdrives U2 VBUS."""
    def short(ft):
        d = {"l_load_lo_uh": A.D["l_load_lo_uh"] * ft / 12, "r_load_lead_ohm": A.D["r_load_lead_ohm"] * ft / 12}
        old = {k: A.D[k] for k in d}
        A.D.update(d)
        try:
            g = (A.VBST_OFF.max, A.fet.param("vgs_th").min, A.fet.param("gfs").typ)
            r = [A.fault_far(*g, d["l_load_lo_uh"], ls, cb, 0.0, n, cl) for ls in A.L_SUP for cb in A.C_BUS for n, cl in A.OTHERS]
        finally:
            A.D.update(old)
        return {k: max(x[k] for x in r) for k in ("tj", "i", "recharge")}
    room = A.I_TRIP[0] - A.I_DES
    pin = lambda i: A.vf_hi(i) / (A.D["r_vb_ohm"] * A.RF_BOL.min)  # noqa: E731
    lim = A.ina.param("iin_abs").max
    r9, r6, r3 = short(9), short(6), short(3)
    assert r9["recharge"] < room and pin(r9["i"]) < lim and r9["tj"] < A.TJMAX
    assert r6["recharge"] > room and pin(r6["i"]) < lim
    assert pin(r3["i"]) > lim


def test_latch_off_without_a_timer_capacitor():
    """DS 7.3.3.2: with R_TMR the first charge must pass V(TMR_SC), and the retry charge must stay below it (latch-off)."""
    r = [A.D["rtmr_ohm"] * f for f in (A.RF_BOL.min, A.RF_BOL.max)]
    assert A.tps.param("i_tmr_src_cb").min * r[0] > A.VTMR.max
    assert A.tps.param("i_tmr_src_flt").max * r[1] < A.VTMR.min


def test_bus_capacitor_is_needed():
    """With only the channels' own bypass capacitors on the bus, a cable short takes BUS_IN past the INA229, FET and TPS48000 limits."""
    g = (A.VBST_OFF.max, A.fet.param("vgs_th").min, A.fet.param("gfs").typ)
    v = A.fault_far(*g, A.L_LOAD[0], A.D["l_supply_hi_uh"], A.D["n_ch_bus"] * A.D["cbyp_f"], 0.0, 0, None)["bus"]
    assert v > max(A.ina.param("vcm_abs").max, A.fet.param("vds_rating").max, A.tps.param("abs_vs_cs_gnd").max)


def test_shunt_pulse_estimate():
    """README.md: the worst overload pulse stays below the single-pulse energy of Vishay's calculator (an estimate, no requirement)."""
    e, limit = A.shunt_pulse()
    assert e < limit
