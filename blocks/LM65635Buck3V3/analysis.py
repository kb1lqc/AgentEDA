"""LM65635Buck3V3 worst-case analysis: one function per requirement (requirements.toml), each returning its margin as a Param
from eda.wca (min = worst margin, >= 0 passes).

Datasheet numbers are read from the library (load(...).param(...)); every other number is in topology.toml [design] with its
basis.

ESTIMATES and ASSUMPTIONS: the +/-1.5 % output accuracy is TI's for its typical circuit with nominal parts, not production tested (the engineer's choice; VOUT-STEP-CORE
fails first, at the accuracy README.md gives); C_OUT is Murata's typical DC bias curve with tolerance and temperature on top; the loop crossover is
fc_frac of the switching frequency; the converter loss comes from an assumed efficiency and is all put in the regulator; its
junction-to-board resistance and the inductor's current ratings are typical rows; the
spread spectrum range is typical and added to both ends of the frequency tolerance; C_IN is TDK's typical DC bias and
temperature rise curves, tolerance and temperature on top of the capacitance.
"""

import math
from pathlib import Path

from eda.param import Param
from eda.part import load, read_toml
from eda.report import limit
from eda.resistor import window
from eda.wca import wca

HERE = Path(__file__).parent
D = read_toml(HERE / "topology.toml")["design"]

reg = load("LM656x5-Q1", variant="LM65635-Q1")
ind = load("XAL6060", variant="XAL6060-682ME")
SEL_OUT = load("GCM32E").select(D["cout_f"], D["cout_rated_v"], D["cout_dielectric"], D["cout_tolerance"])
CAP_IN = load("CKG57NX7R2A106M500JJ")
SEL_INHF = load("GCM21B").select("0.1uF", "100V", "X7R", "+/-10%")
RF = window(load("ERA-3AEB"), D["ta_min_c"], D["ta_max_c"], "aged").factor

VIN = Param(min=D["vin_lo_v"], max=D["vin_hi_v"], unit="V")
_ACC = reg.param("sys_vout_3_3v_fpwm")  # FB on GND: fixed 3.3 V. +/-1.5 % over input voltage and load (engineer 2026-12-31), wider than the guaranteed +/-1 % at 13.5 V
VOUT = Param(min=D["vout_nom_v"] * (1 + _ACC.min), typ=D["vout_nom_v"], max=D["vout_nom_v"] * (1 + _ACC.max), unit="V", ref=_ACC.ref, review=_ACC.review)
SPREAD = (reg.param("dfss1_lf_25c").typ + reg.param("dfss_hf_25c").typ) / 2  # MODE/SYNC on VCC: always on, +/-5 % (DS p.15, Table 7-2); half of each typical range
_F = reg.param("fsw3_fpwm_full")  # RT on VCC: 400 kHz
FSW = Param(min=_F.min * (1 - SPREAD), typ=_F.typ, max=_F.max * (1 + SPREAD), unit="Hz")
_L, _TOL = ind.param("l").typ, ind.param("l_tol")
L = Param(min=_L * (1 + _TOL.min), typ=_L, max=_L * (1 + _TOL.max), unit="H")
I_LEAK = Param(min=0.0, typ=reg.param("ien_lkg_full").typ, max=reg.param("ien_lkg_full").max)  # no minimum printed: 0 is worst


# ---------------------------------------------------------------- equations

def i_ripple(vin, vout, l, f):
    """Peak-to-peak inductor current in continuous conduction (standard buck equation)."""
    return vout * (1 - vout / vin) / (l * f)


def v_ripple(di, f, c):
    """Peak-to-peak output ripple of a ceramic capacitor bank, ESR neglected (standard buck equation)."""
    return di / (8 * f * c)


def c_factors(sel):
    """(low, high) capacitance factor of a catalog capacitor: tolerance x temperature, on top of the DC bias curve."""
    tol, tc = sel.row.tol, sel.part.param("tc")
    return (1 - tol) * (1 + tc.min), (1 + tol) * (1 + tc.max)


def cout():
    """ESTIMATE: capacitance of all C_OUT at the output voltage: Murata's typical DC bias curve for a nominal part x tolerance x temperature."""
    c = D["n_cout"] * SEL_OUT.nominal_at(VOUT.max).typ
    lo, hi = c_factors(SEL_OUT)
    return Param(min=c * lo, typ=c, max=c * hi, unit="F")


def cin_one(vin):
    """ESTIMATE: (lowest, typical) capacitance of one C_IN at `vin`: TDK's typical DC bias curve, x tolerance x temperature for the lowest."""
    typ = CAP_IN.calc.c_typ(v=vin, **CAP_IN.inputs("c_typ"))
    return typ * (1 + CAP_IN.param("tolerance").min) * (1 + CAP_IN.param("tc").min), typ


def cinhf_one(vin):
    """ESTIMATE: (lowest, highest) capacitance of one C_INHF at `vin`: Murata's typical DC bias curve x tolerance x temperature."""
    c = SEL_INHF.nominal_at(vin).typ
    lo, hi = c_factors(SEL_INHF)
    return c * lo, c * hi


def cin(vin):
    """ESTIMATE: lowest capacitance of all C_IN and C_INHF at `vin`."""
    return D["n_cin"] * cin_one(vin)[0] + D["n_cinhf"] * cinhf_one(vin)[0]


def cin_share(vin):
    """Most of a side's ripple current one C_IN carries: its C_INHF beside it takes a share in proportion to capacitance (both
    ceramic, capacitive at the switching frequency); the largest C_IN beside the smallest C_INHF."""
    typ = CAP_IN.calc.c_typ(v=vin, **CAP_IN.inputs("c_typ"))
    hi = typ * (1 + CAP_IN.param("tolerance").max) * (1 + CAP_IN.param("tc").max)
    return hi / (hi + cinhf_one(vin)[0])


def v_ripple_in(vin, vout, f, c):
    """Peak-to-peak input ripple: C_IN alone supplies the load current during the on-time (standard buck equation, ESR neglected)."""
    d = vout / vin
    return D["iout_max_a"] * d * (1 - d) / (f * c)


def i_cin():
    """Rms ripple current of all C_IN: half the load current (LM656x5-Q1 DS p.32, Equation 12), the highest at any duty cycle."""
    return D["iout_max_a"] / 2


def cin_rise():
    """ESTIMATE: temperature rise of one C_IN carrying all of i_cin() less its C_INHF's share, at the VIN that gives that share the
    least: TDK's typical curve at 1 MHz, above those at 100 and 500 kHz."""
    return CAP_IN.calc.t_rise(i=i_cin() * cin_share_max(), **CAP_IN.inputs("t_rise"))


def cin_share_max():
    """The largest cin_share over the VIN range."""
    grid = [D["vin_lo_v"] + (D["vin_hi_v"] - D["vin_lo_v"]) * n / 27 for n in range(28)]
    return max(cin_share(v) for v in grid)


def dv_loop(step, f, c):
    """ESTIMATE: output deviation after a load step, corrected by a loop that crosses over at fc_frac x f: the impedance of
    the output capacitor at the crossover times the step."""
    return step / (2 * math.pi * D["fc_frac"] * f * c)


def dv_release(step, di, l, vout, c):
    """Overshoot when `step` of load current goes away at the peak of the ripple: the inductor current falls at vout / l and its
    excess charge goes into the output capacitor. No loop can do better."""
    return l * (step + di / 2) ** 2 / (2 * vout * c)


def deviation(step, vin, vout, l, f, c):
    """Largest deviation from vout_nom_v (V) around a load step: regulator accuracy, half the ripple and the step."""
    di = i_ripple(vin, vout, l, f)
    half = v_ripple(di, f, c) / 2
    down = up = dv_loop(step, f, c) if step else 0.0
    if step:
        up = max(up, dv_release(step, di, l, vout, c))
    return max(vout + half + up - D["vout_nom_v"], D["vout_nom_v"] - (vout - half - down))


def t_below(dip, room, f):
    """ESTIMATE: time a load-step dip spends deeper than `room`: the dip taken as dip x (t / tau) exp(1 - t / tau) with tau the
    loop's time constant 1 / (2 pi fc_frac f), peak at tau (bisection on both sides)."""
    if dip <= room:
        return 0.0
    tau = 1 / (2 * math.pi * D["fc_frac"] * f)

    def cross(a, b):
        up = dip * a * math.exp(1 - a) < room
        for _ in range(60):
            m = (a + b) / 2
            a, b = (m, b) if (dip * m * math.exp(1 - m) < room) == up else (a, m)
        return a
    return (cross(1.0, 50.0) - cross(0.0, 1.0)) * tau


def v_trip(vth, f_top, f_bot, i_leak):
    """VIN at an EN threshold: the divider ratio, plus the pin leakage through the top resistor."""
    r_top = D["r_ent_ohm"] * f_top
    return vth * (1 + r_top / (D["r_enb_ohm"] * f_bot)) + i_leak * r_top


def p_loss():
    """ESTIMATE: converter loss at full load from the lowest efficiency eff_min."""
    return VOUT.max * D["iout_max_a"] * (1 / D["eff_min"] - 1)


def tj(ta):
    return ta + reg.param("rth_jb").typ * p_loss()


# ---------------------------------------------------------------- requirements

STEP = dict(vin=VIN, vout=VOUT, l=L, f=FSW, c=cout())


def _vout_margin(rid, step):
    lim = limit(HERE, rid)
    assert VOUT.min >= reg.param("rec_vout").min
    return wca(lambda **x: lim - deviation(step, **x) / D["vout_nom_v"], unit="1", **STEP)


def req_vout_steady():
    return _vout_margin("VOUT-STEADY", 0.0)


def req_vout_step_core():
    return _vout_margin("VOUT-STEP-CORE", D["istep_core_a"])


def req_vout_step_max():
    return _vout_margin("VOUT-STEP-MAX", D["istep_max_a"])


def pg_time(vin, vout, l, f, c):
    """Time below the highest PGOOD falling threshold, which is a fraction of the nominal output."""
    low = vout - v_ripple(i_ripple(vin, vout, l, f), f, c) / 2
    room = low - reg.param("vpg_uvp_f_full").max * D["vout_nom_v"]
    return t_below(dv_loop(D["istep_max_a"], f, c), room, f)


def req_pg_step():
    lim = limit(HERE, "PG-STEP")
    return wca(lambda **x: lim - pg_time(**x), unit="s", **STEP)


def _uvlo(rid, row):
    lim = limit(HERE, rid)
    return wca(lambda **x: lim - v_trip(**x), unit="V", vth=reg.param(row), f_top=RF, f_bot=RF, i_leak=I_LEAK)


def req_uvlo_rise():
    return _uvlo("UVLO-RISE", "ven_th_r_full")


def req_uvlo_fall():
    return _uvlo("UVLO-FALL", "ven_th_f_full")


def req_cin_ripple():
    """Swept over VIN: the duty cycle and the capacitance both fall as it rises."""
    lim = limit(HERE, "CIN-RIPPLE")
    grid = [D["vin_lo_v"] + (D["vin_hi_v"] - D["vin_lo_v"]) * n / 27 for n in range(28)]
    caps = [(v, cin(v)) for v in grid]
    return wca(lambda vout, f: lim - max(v_ripple_in(v, vout, f, c) for v, c in caps) / 2, unit="V", vout=VOUT, f=FSW)


def req_cin_rms():
    """Also within TDK's other rule: the surface, self-heating included, below the maximum operating temperature."""
    lim = min(limit(HERE, "CIN-RMS"), CAP_IN.param("op_temp").max - D["ta_max_c"])
    return wca(lambda: lim - cin_rise(), unit="degC")


def req_cin_eff():
    """The bias curve falls with voltage above 10 V, so vin_hi_v is worst."""
    lim = limit(HERE, "CIN-EFF")
    return wca(lambda: cin_one(D["vin_hi_v"])[0] + cinhf_one(D["vin_hi_v"])[0] - lim, unit="F")


def req_cout_eff():
    lim = limit(HERE, "COUT-EFF")
    return wca(lambda: cout().min - lim, unit="F")


def req_vin_pk():
    """The input capacitors' rated voltage limits the peak, AC on top of DC included (rated_v rows)."""
    lim = min(limit(HERE, "VIN-PK"), reg.param("abs_vin").max, CAP_IN.param("rated_v").max, SEL_INHF.row.v)
    return wca(lambda: lim - D["vin_pk_v"], unit="V")


def req_en_pk():
    lim = min(limit(HERE, "EN-PK"), reg.param("abs_en").max)
    return wca(lambda: lim - D["vin_pk_v"], unit="V")


def req_iout():
    lim = limit(HERE, "IOUT")
    return wca(lambda: lim - D["iout_max_a"], unit="A")


def i_peak(vin, vout, l, f):
    return D["iout_max_a"] + i_ripple(vin, vout, l, f) / 2


def req_il_peak():
    lim = limit(HERE, "IL-PEAK")
    return wca(lambda **x: lim - i_peak(**x), unit="A", vin=VIN, vout=VOUT, l=L, f=FSW)


def req_l_sat():
    """ESTIMATE: typical saturation row."""
    lim = limit(HERE, "L-SAT")
    return wca(lambda i: lim - i, unit="A", i=reg.param("ihs_lim_full"))


def req_l_volt():
    lim = limit(HERE, "L-VOLT")
    return wca(lambda: lim - D["vin_pk_v"], unit="V")


def t_inductor(vin, vout, l, f):
    """ESTIMATE: inductor temperature: the 20 degC rise of the RMS current row scaled with current squared; no core loss."""
    i2 = D["iout_max_a"] ** 2 + i_ripple(vin, vout, l, f) ** 2 / 12
    return D["ta_max_c"] + 20.0 * i2 / ind.param("irms_20c").typ ** 2


def req_l_temp():
    lim = min(limit(HERE, "L-TEMP"), ind.param("t_part").max)
    return wca(lambda **x: lim - t_inductor(**x), unit="degC", vin=VIN, vout=VOUT, l=L, f=FSW)


def req_ton_min():
    lim = limit(HERE, "TON-MIN")
    return wca(lambda vin, vout, f: vout / (vin * f) - lim, unit="s", vin=VIN, vout=VOUT, f=FSW)


def req_tj_max():
    lim = min(limit(HERE, "TJ-MAX"), reg.param("rec_tj").max, reg.param("abs_tj").max)
    return wca(lambda ta: lim - tj(ta), unit="degC", ta=Param(min=D["ta_min_c"], max=D["ta_max_c"]))


def req_pg_pullup():
    lim = limit(HERE, "PG-PULLUP")
    return wca(lambda f: D["r_pg_ohm"] * f - lim, unit="ohm", f=RF)


def req_pg_vpu():
    lim = limit(HERE, "PG-VPU")
    return wca(lambda **x: lim - D["vout_nom_v"] - deviation(D["istep_max_a"], **x), unit="V", **STEP)
