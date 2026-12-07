"""INA229HighSideMonitor worst-case analysis: one function per requirement (requirements.toml), each returning its
margin as a Param from eda.wca (min = worst margin, >= 0 passes).

Ported from AgentEDA-Blocks main 4cc8c4f (blocks/INA229HighSideMonitor/analysis.py and equations.py, and
equations/shunt_selfheating.py). Every datasheet number is read from the library through eda.part; every other number
is in topology.toml [design] with its basis.

Shunt self-heating is an ESTIMATE: the WSK2512 DS gives no thermal resistance, so theta is read off the derating curve
(DS p.3), theta = (derate_zero - derate_knee) / p70, and the element rise solves x = theta I^2 R(TA + x).
"""

from pathlib import Path

from eda.param import Param
from eda.part import load, read_toml
from eda.report import limit
from eda.wca import wca

HERE = Path(__file__).parent
D = read_toml(HERE / "topology.toml")["design"]

ina = load("INA229AIDGS")
shunt = load("WSK2512")
erj = load("ERJ-3EKF")

I_FS = D["i_fs_a"]
R_NOM = D["rshunt_ohm"]
T_REF = D["t_ref_c"]
DERATE = D["derate"]
TA = Param(min=D["ta_min_c"], typ=D["ta_typ_c"], max=D["ta_max_c"], unit="degC")
VS = Param(min=D["vs_nom_v"] * (1 - D["vs_tol"]), typ=D["vs_nom_v"], max=D["vs_nom_v"] * (1 + D["vs_tol"]), unit="V")
VBUS = Param(min=D["vbus_lo_v"], max=D["vbus_hi_v"], unit="V")

TOL = shunt.tolerance(D["rshunt_tol"])  # WSK2512 tolerance row of the code (DS p.1)
TCR = shunt.tcr(R_NOM)  # WSK2512 TCR row holding the value (DS p.2)
RATED_KW = shunt.inputs("rated_power")  # p70, knee_c, zero_c (DS p.1, p.3)
THETA = (RATED_KW["zero_c"] - RATED_KW["knee_c"]) / RATED_KW["p70"]  # degC/W, ESTIMATE from the derating curve

LSB = ina.calc.current_lsb(I_FS)  # DS p.30 Equation 3
CUR = ina.inputs("current_error")  # vos25, vos_drift, gserr, gs_drift (DS p.5)
GSERR, VOS_DRIFT = CUR["gserr"], CUR["vos_drift"]
GS_DRIFT = CUR["gs_drift"].with_typ(0.0)  # bound-only row: nominal part has no drift (caller assumption)
VOS = ina.param("vos_vcm48_25c")  # the two Vos rows (VCM 48 V, VCM 0 V) are both +/-1 uV; the first is kept, as before


# ---------------------------------------------------------------- equations (plain floats, SI, degC)

def r_shunt(r0, tol, tcr, t_c):
    """Shunt resistance (ohm) at element temperature t_c: the library's resistance_worst at the T_REF assumption."""
    return shunt.calc.resistance_worst(r0, tol, tcr, t_c, T_REF)


def rise(i, r0, tol, tcr, ta):
    """ESTIMATE: self-consistent self-heating rise (degC) at ambient ta: x = THETA i^2 R(ta + x), fixed point from 0.
    Over the tolerance and TCR corners its max (min) equals the old largest (smallest) resistance rise."""
    x = 0.0
    for _ in range(100):
        x_new = THETA * i * i * r_shunt(r0, tol, tcr, ta + x)
        if abs(x_new - x) < 1e-10:
            return x_new
        x = x_new
    raise RuntimeError("self-heating fixed point did not converge")


def band(fn, **inputs):
    """(min, max) of fn over the corners of its inputs, as a Param in degC."""
    p = wca(fn, **inputs)
    return Param(min=p.min, max=p.max, unit="degC")


def meas_i(i_true, tau, alpha, s_abs, t_el, t_amb, gserr, gs_drift, vos25, vos_drift):
    """INA229 current reading (A) before calibration: shunt with tolerance tau, TCR alpha at element temperature t_el
    and solder-heat shift s_abs, then the INA229 gain and offset error at ambient t_amb (library current_error)."""
    r = shunt.calc.resistance_worst(R_NOM, tau, alpha, t_el, T_REF) + s_abs
    i_seen = i_true * r / R_NOM
    return i_seen + ina.calc.current_error(i_seen, R_NOM, vos25, vos_drift, gserr, gs_drift, t_amb)


def cal_error(i_true, tau, alpha, s_abs, t_cal, t_sh, t_amb, gserr, gs_drift, vos25, vos_drift, e_ref, q_cal):
    """Calibrated error (A) after one gain written at the calibration point (cal_i_a, cal_ta_c): the gain removes the
    terms that scale the whole reading; the offset share away from the cal point, the TCR between the element
    temperatures, the drift relative to cal_ta_c, the reference error e_ref and the cal reading's LSB q_cal remain."""
    cal_reading = meas_i(D["cal_i_a"], tau, alpha, s_abs, t_cal, D["cal_ta_c"], gserr, gs_drift, vos25, vos_drift) + q_cal
    gain = D["cal_i_a"] * (1.0 + e_ref) / cal_reading
    return gain * meas_i(i_true, tau, alpha, s_abs, t_sh, t_amb, gserr, gs_drift, vos25, vos_drift) - i_true


def r_erj(r0, tol, tcr, t_c):
    """ERJ-3EKF resistance: tolerance with no temperature term, TCR referenced to 25 degC (the TCR test start, library
    note)."""
    return erj.calc.resistance_worst(r0, tol, 0.0, t_c, t_c) * (1.0 + tcr * (t_c - 25.0))


# ---------------------------------------------------------------- requirements

def req_vsense_headroom():
    lim = limit(HERE, "VSENSE-HEADROOM")

    def margin(tol, tcr, ta):
        return lim - I_FS * r_shunt(R_NOM, tol, tcr, ta + rise(I_FS, R_NOM, tol, tcr, ta))
    return wca(margin, unit="V", tol=TOL, tcr=TCR, ta=TA)


def req_shunt_power():
    def margin(tol, tcr, ta):
        rated = shunt.calc.rated_power(ta_c=ta, **RATED_KW) * DERATE
        return rated - shunt.calc.dissipation(I_FS, r_shunt(R_NOM, tol, tcr, ta))
    return wca(margin, unit="W", tol=TOL, tcr=TCR, ta=TA)


def req_shunt_element_t():
    lim = limit(HERE, "SHUNT-ELEMENT-T")

    def margin(tol, tcr, ta):
        return lim - (ta + rise(I_FS, R_NOM, tol, tcr, ta))
    return wca(margin, unit="degC", tol=TOL, tcr=TCR, ta=TA)


def req_cal_error():
    lim = limit(HERE, "CAL-ERROR")
    solder = shunt.param("perf_solder_heat")  # DS p.3, +/-0.5 % of R (test limit)
    s_max = max(abs(solder.min), abs(solder.max)) * R_NOM + shunt.param("perf_offset_ohm").max  # + 0.0005 ohm
    lo, hi = R_NOM - s_max, R_NOM + s_max

    def elem(i, ta):  # element temperature band at current i: low end at R - s_max, high end at R + s_max
        lo_t = band(lambda tol, tcr: ta.min + rise(i, lo, tol, tcr, ta.min), tol=TOL, tcr=TCR).min
        hi_t = band(lambda tol, tcr: ta.max + rise(i, hi, tol, tcr, ta.max), tol=TOL, tcr=TCR).max
        return Param(min=lo_t, max=hi_t, unit="degC")

    t_sh = elem(I_FS, TA)
    cal_ta = Param(min=D["cal_ta_c"], max=D["cal_ta_c"], unit="degC")
    t_cal = elem(D["cal_i_a"], cal_ta)

    def margin(**k):
        return lim - (abs(cal_error(I_FS, **k)) + LSB) / I_FS
    return wca(margin, unit="1", tau=TOL, alpha=TCR, s_abs=Param(min=-s_max, max=s_max, unit="ohm", ref=solder.ref, review=solder.review), t_cal=t_cal,
               t_sh=t_sh, t_amb=TA, gserr=GSERR, gs_drift=GS_DRIFT, vos25=VOS, vos_drift=VOS_DRIFT,
               e_ref=Param(min=-D["cal_ref_pct"] / 100, max=D["cal_ref_pct"] / 100, unit="1"),
               q_cal=Param(min=-LSB, max=LSB, unit="A"))


def req_ina_tj():
    lim = limit(HERE, "INA-TJ")
    rtja = ina.param("rtheta_ja").typ  # typical only: the result is a typical-based ESTIMATE
    iq = ina.param("iq_full").max  # active supply current, max only
    vol = ina.param("vol_25c").max  # ALERT_N low level at 1 mA

    def margin(ta, vs, r_tol, r_tcr, t_pu, vbus, zv, ib):
        i_alert = vs / r_erj(D["r_alert_ohm"], r_tol, r_tcr, t_pu)  # ALERT_N asserted, sunk at VOL max
        p = vs * iq + vol * i_alert + vbus ** 2 / zv + vbus * ib  # V3V3 side plus the VBUS divider and input bias
        return lim - (ta + p * rtja)
    return wca(margin, unit="degC", ta=TA.max, vs=VS, r_tol=erj.param("tol"), r_tcr=erj.param("tcr_10r_1m"), t_pu=TA,
               vbus=VBUS, zv=ina.param("zvbus_25c"), ib=ina.param("ib_25c"))


def req_diff_short():
    lim = limit(HERE, "DIFF-SHORT")
    return wca(lambda vbus: lim - vbus, unit="V", vbus=VBUS)


def req_vio_high():
    lim = limit(HERE, "VIO-HIGH")  # referenced to VS (DS p.3: VS + 0.3 V), so the rail and the level are separate
    return wca(lambda rail, level: rail + lim - level, unit="V", rail=VS, level=VS)


def req_miso_rout():
    lim = abs(limit(HERE, "MISO-ROUT"))
    i_test = 1e-3  # A, IOL = 1 mA: the voh_25c row condition
    return wca(lambda r: lim - r * i_test, unit="V", r=D["r_miso_ohm"])
