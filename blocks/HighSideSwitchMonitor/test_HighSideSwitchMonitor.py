"""HighSideSwitchMonitor: every requirement has a function, and every margin is >= 0 but the known fails in requirements.toml."""

import importlib.util
import pytest

from eda import report
from eda.part import load

from . import analysis as A

HERE = A.HERE
RESULTS = {r["id"]: r for r in report.evaluate(HERE)}


KNOWN_FAILS = {"TURNON-VMAX"}  # named in requirements.toml (KNOWN FAILS) and under Open Risks; the engineer decides


def test_the_known_fails_are_the_ones_that_fail():
    assert {k for k, r in RESULTS.items() if r["margin"].min < 0} == KNOWN_FAILS
    assert all(k in (HERE / "requirements.toml").read_text().partition("KNOWN FAILS:")[2].partition(".")[0] for k in KNOWN_FAILS)


def test_a_full_load_start_is_proven_over_the_bus_range():
    """What README.md says of TURNON-VMAX: the failure is above the bus range, and a resistive load passes to ov_top_v."""
    assert A.D["vbus_hi_v"] < A.largest_pass() < A.D["ov_top_v"]
    assert all(A.case_ok(A.turn_on(A.D["ov_top_v"], s, "R")) for s in A.SLEW.values())


@pytest.mark.parametrize("rid", sorted(RESULTS.keys() - KNOWN_FAILS))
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
    room = A.I_TRIP[0] - A.I_DES
    lim = A.ina.param("iin_abs").max
    r9, r6, r3 = map(A.short_cable, (9, 6, 3))
    assert r9["recharge"] < room and r9["pin"] < lim and r9["tj"] < A.TJMAX
    assert r6["recharge"] > room and r6["pin"] < lim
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
