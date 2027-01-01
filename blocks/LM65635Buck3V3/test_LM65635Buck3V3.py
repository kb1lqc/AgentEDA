"""LM65635Buck3V3: every requirement has a function and a margin >= 0, the equations agree with independent ones, and the strapping
that selects 3.3 V and 400 kHz holds in topology.toml."""

import math

import pytest

from eda import report
from eda.part import read_toml

from . import analysis as A

RESULTS = {r["id"]: r for r in report.evaluate(A.HERE)}
TOPO = read_toml(A.HERE / "topology.toml")
NETS = {c["id"]: c.get("contains") or c["exact"] for c in TOPO["connect"]}


@pytest.mark.parametrize("rid", sorted(RESULTS))
def test_margin(rid):
    assert RESULTS[rid]["margin"].min >= 0, f"{rid}: {RESULTS[rid]['statement']}"


def test_ripple_current_from_the_volt_seconds_of_the_on_time():
    vin, vout, l, f = 24.0, 3.3, 6.8e-6, 400e3
    t_on = vout / vin / f
    assert A.i_ripple(vin, vout, l, f) == pytest.approx((vin - vout) * t_on / l)


def test_overshoot_from_integrating_the_excess_inductor_current():
    step, di, l, vout, c = 1.5, 1.5, 6.8e-6, 3.3, 80e-6
    i, q, dt = step + di / 2, 0.0, 1e-9
    while i > 0:
        q, i = q + i * dt, i - vout / l * dt
    assert A.dv_release(step, di, l, vout, c) == pytest.approx(q / c, rel=2e-3)


def test_time_below_a_level_from_sampling_the_dip():
    dip, room, f = 0.1, 0.06, 400e3
    tau, n = 1 / (2 * math.pi * A.D["fc_frac"] * f), 100000
    below = sum(dip * x * math.exp(1 - x) > room for x in (20 * k / n for k in range(n)))
    assert A.t_below(dip, room, f) == pytest.approx(below * 20 / n * tau, rel=1e-3)
    assert A.t_below(0.05, 0.06, f) == 0.0


def test_the_catalog_capacitor_is_the_one_on_the_board():
    roles = [r for r in TOPO["role"] if r.startswith("C_OUT")]
    assert len(roles) == A.D["n_cout"]
    assert {TOPO["role"][r]["mpn"] for r in roles} == {A.SEL_OUT.mpn}


def test_straps_select_the_fixed_output_and_the_fixed_frequency():
    assert "U.FB" in NETS["GND"] and "U.BIAS" in NETS["V3V3"]
    assert {"U.RT", "U.MODE/SYNC"} <= set(NETS["VCC"])


def test_input_capacitors_on_the_board_are_the_analyzed_ones():
    roles = {r: v["mpn"] for r, v in TOPO["role"].items() if r.startswith("C_IN")}
    big = [m for r, m in roles.items() if not r.startswith("C_INHF")]
    assert len(big) == A.D["n_cin"] and set(big) == {A.CAP_IN.info["mpn"]}
    hf = [m for r, m in roles.items() if r.startswith("C_INHF")]
    assert len(hf) == A.D["n_cinhf"] and set(hf) == {A.SEL_INHF.mpn}


def test_input_ripple_current_is_below_half_the_load_current():
    """The rms of the input capacitor current from its waveform, at the highest inductor ripple, against Equation 12."""
    n, io, vout = 20000, A.D["iout_max_a"], A.VOUT.max
    for vin in (A.VIN.min, 24.0, A.VIN.max):
        d, di = vout / vin, A.i_ripple(vin, vout, A.L.min, A.FSW.min)
        i_sw = [io + di * (k / n / d - 0.5) if k / n < d else 0.0 for k in range(n)]
        mean = sum(i_sw) / n
        assert math.sqrt(sum((i - mean) ** 2 for i in i_sw) / n) < A.i_cin()


def test_input_ripple_voltage_from_the_charge_of_the_off_time():
    vin, vout, f, c = 12.0, 3.3, 400e3, 6e-6
    i_in, t_off = A.D["iout_max_a"] * vout / vin, (1 - vout / vin) / f  # the supply's average current refills C_IN while the switch is off
    assert A.v_ripple_in(vin, vout, f, c) == pytest.approx(i_in * t_off / c)
