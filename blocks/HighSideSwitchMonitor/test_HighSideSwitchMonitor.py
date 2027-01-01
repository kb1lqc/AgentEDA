"""HighSideSwitchMonitor: every requirement has a function, and every margin is >= 0 but the known fails in requirements.toml."""

import importlib.util
import pytest

from eda import block, report
from eda.part import load

from . import analysis as A

HERE = A.HERE
RESULTS = {r["id"]: r for r in report.evaluate(HERE)}


def test_a_full_load_start_is_proven_over_the_bus_range():
    """What README.md says of a start: full load is proven above the bus range, and a resistive load passes to ov_top_v."""
    assert A.D["vbus_hi_v"] < A.D["v_start_max_v"] < A.largest_pass() < A.D["ov_top_v"]
    assert all(A.case_ok(A.turn_on(A.D["ov_top_v"], s, "R")) for s in A.SLEW.values())


@pytest.mark.parametrize("rid", sorted(RESULTS))
def test_margin(rid):
    met = RESULTS[rid]["margin"].min >= 0
    assert met is (rid not in block.known_fails(HERE)), f"{rid}: {RESULTS[rid]['statement']}"  # a known fail that passes comes off the line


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
    """What README.md says of a load cable shorter than 12 ft: everything holds at 6 ft; 3 ft overdrives U2 VBUS."""
    lim = A.ina.param("iin_abs").max
    r9, r6, r3 = map(A.short_cable, (9, 6, 3))
    assert r9["pin"] < lim and r9["tj"] < A.TJMAX
    assert r6["pin"] < lim and r6["tj"] < A.TJMAX
    assert r3["pin"] > lim


def test_latch_off_without_a_timer_capacitor():
    """DS 7.3.3.2: with R_TMR the first charge must pass V(TMR_SC), and the retry charge must stay below it (latch-off)."""
    r = [A.D["rtmr_ohm"] * f for f in (A.RF_AGED.min, A.RF_AGED.max)]
    assert A.tps.param("i_tmr_src_cb").min * r[0] > A.VTMR.max
    assert A.tps.param("i_tmr_src_flt").max * r[1] < A.VTMR.min


def test_bus_capacitor_is_needed():
    """With only the channels' own bypass capacitors on the bus, a cable short takes BUS_IN past the INA229, FET and TPS48000 limits."""
    v = A.bare_bus_peak()
    assert v > max(A.ina.param("vcm_abs").max, A.fet.param("vds_rating").max, A.tps.param("abs_vs_cs_gnd").max)


def test_host_leakage_is_the_stm32_row():
    """[design] i_host_leak_a repeats the STM32H723 row its basis names (the block has no role for the host)."""
    assert A.D["i_host_leak_a"] == pytest.approx(load("STM32H723ZET6").param("io_ilkg_ft_u_in_range").max)


def test_old_bypass_capacitor_was_too_small():
    """100 nF, 50 V (GCM188) falls below cbyp_min_f at the highest bus even before tolerance: why C_VS and C_SRC are 470 nF."""
    assert A.gcm.select(1e-7, 50.0, "X7R", "+/-10%").capacitance_at(A.VBUS.max).typ < A.D["cbyp_min_f"]


def test_shunt_pulse_estimate():
    """README.md: the worst overload pulse stays below the single-pulse energy of Vishay's calculator (an estimate, no requirement)."""
    e, limit = A.shunt_pulse()
    assert e < limit


def test_bus_capacitor_is_sized_by_the_peak():
    """ANALYSIS.md: 200 uF fails BUS-IN-PEAK once every other channel turns off with the supply limit's current in total; the design value holds."""
    peak = lambda c: A.VBUS.max + (max(A.I_FAULT, A.I_TRIP[1]) + A.I_FAULT) * (A.D["l_supply_hi_uh"] * 1e-6 / (c * (1 - A.D["cbus_tol"]))) ** 0.5
    assert peak(2e-4) > A.D["cbyp_rated_v"] > peak(A.D["cbus_f"])


def test_reverse_current_is_the_worst_current_error():
    """Found by review: calibrated at +3 A, an offset partly cancels at +6 A and adds at -6 A; the supply rejection of the offset counts (V/V, not uV/V)."""
    assert A.cur_err(0.0) == A.cur_err(0.0, (-A.I_DES,)) > A.cur_err(0.0, (A.I_DES,))
    assert A.cm_err(6.0) < A.cm_err(-6.0) and A.cm_err(6.0) > A.ina.param("vos_psrr_full").max * 0.099 * 0.5 / A.R0


def test_esr_only_lowers_the_overload_peak():
    """Found by the second analysis: the supply keeps feeding its lead, so the peak is VBUS + I (L / C)^1/2; leaving out the ESR is the worst case."""
    i = A.I_TRIP[1]
    peaks = [A.bus_overload_peak(i, esr) for esr in (0.0, 0.0001, 0.01, A.D["cbus_esr_max_ohm"])]
    assert peaks == sorted(peaks, reverse=True) and peaks[1] == pytest.approx(peaks[0], abs=0.02)
