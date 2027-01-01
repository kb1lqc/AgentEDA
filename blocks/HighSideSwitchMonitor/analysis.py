"""HighSideSwitchMonitor worst-case analysis: one function per requirement (requirements.toml), each returning its margin
as a Param from eda.wca (min = worst margin, >= 0 passes).

Ported from blocks/TPS48000HighSideSwitch/analysis.py (switch stage) and blocks/INA229HighSideMonitor/analysis.py
(monitor stage), in plain Python. This block replaced both; they were deleted 2026-12-24 and are in git history (4790ddd). The equations are the old ones; what changed is only what the new
topology.toml [design] requires: a 10.8 to 37.8 V bus (vbus_lo_v, vbus_hi_v), 0 to 70 degC (ta_min_c, ta_max_c), the
3.3 V rail for the INA229 VS pin (v3v3_nom_v, v3v3_tol), an R_ISCP between two V(SCP) rows, the 6 A design current (i_design_a),
the 20 to 40 A supply window (trip_max_a, i_fault_hi_a) and the divider as a placeholder ladder (r_top_ohm, r_mid_ohm,
r_bot_ohm: the E96 search is not ported; the main session re-solves it, OI-divider).

Every datasheet number is read from the library through eda.part (load(...).param(...)); every other number is in
topology.toml [design] with its basis. Every thermal row is judged at ta_max_c (70 degC).

ESTIMATES (labelled in requirements.toml): shunt self-heating (theta from the WSK2512-LOW derating curve), FET Rds(on)
below VGS 10 V and its temperature curve (typical rows), the ZthJC and SOA curves (typical rows), TPS48000 and INA229
rth_ja (typical rows), the INA229 junction temperature, and the trip and fault thermal chains.
"""

import bisect
import functools
import itertools
import math
from pathlib import Path

from eda.param import Param
from eda.part import load, read_toml
from eda.report import limit
from eda.resistor import window
from eda.wca import wca

HERE = Path(__file__).parent
D = read_toml(HERE / "topology.toml")["design"]

tps = load("TPS48000QDGXQ1")
fet = load("ISC035N10NM5LF2")
shunt = load("WSK2512")  # the 5 mohm shunt: the family part (WSK2512-LOW covers 0.5 to 4.9 mohm only)
erj = load("ERJ-3EKF")  # R_DAMP and R_MISO only: 10 and 33 ohm are below the ERA-3AEB range
era = load("ERA-3AEB")  # every other resistor, +/-0.1 %
gcm = load("GCM188")
gcb = load("GCM21B")
ina = load("INA229AIDGS")
tvs = load("SMBJ43A")

I_DES = D["i_design_a"]
I_FAULT = D["i_fault_hi_a"]  # the highest supply limit: the hard-short current in every fault row
TA = Param(min=D["ta_min_c"], max=D["ta_max_c"], unit="degC")
TA_MAX = TA.max
VBUS = Param(min=D["vbus_lo_v"], max=D["vbus_hi_v"], unit="V")
VBUS_HI = Param(min=D["vbus_hi_v"], max=D["vbus_hi_v"], unit="V")
V3V3 = Param(min=D["v3v3_nom_v"] * (1 - D["v3v3_tol"]), typ=D["v3v3_nom_v"], max=D["v3v3_nom_v"] * (1 + D["v3v3_tol"]),
             unit="V")  # the INA229 VS pin and the FAULT/PGOOD pull-up rail
R_DIV = (D["r_top_ohm"], D["r_mid_ohm"], D["r_bot_ohm"])
T_REF = D["t_ref_c"]


# ---------------------------------------------------------------- resistors and capacitors

_aged = window(era, TA.min, TA.max, "aged")


def r_era(r0, tol, tcr, t_c):
    """ERA-3AEB resistance: tolerance and TCR, counted from the temperature the tolerance is measured at (20 degC)."""
    return era.calc.resistance_worst(r0, tol, tcr, t_c, _aged.t_ref)


ERA_TOL, ERA_TCR = era.param("tol"), era.param("tcr_25")
RF = window(era, TA.min, TA.max, "new").factor  # ERA-3AEB factor over tolerance and TCR, 0 to 70 degC
# The judged factors (engineer 2026-12-24): tolerance, TCR, solder-heat and endurance test limits (eda.resistor).
RF_AGED = _aged.factor  # ERA-3AEB
RJ_AGED = window(erj, TA.min, TA.max, "aged").factor  # ERJ-3EKF (R_MISO)


def cap_factors(sel):
    """(low, high) capacitance factor of a catalog part over the ambient range, tolerance x temperature (not a DS
    equation; no DC-bias or aging loss). X7R: the full-range tc row as a fraction, C = C0 (1 + tol)(1 + tc). C0G: the
    25 to 125 degC coefficient up to ta_max, C = C0 (1 + tol)(1 + tc dt), and below 25 degC the -10 degC Table A drift
    row bounds the 5 to 25 degC segment (ESTIMATE: monotonic drift between printed points)."""
    tol, tc = sel.part.param("tolerance"), sel.part.param("tc")
    if sel.dielectric == "X7R":
        return (1 + tol.min) * (1 + tc.min), (1 + tol.max) * (1 + tc.max)
    d = sel.part.param("capdrift_m10_c0g")
    dt = TA_MAX - 25.0
    return (min((1 + tol.min) * (1 + tc.min * dt), (1 + tol.min) * (1 + d.min)),
            max((1 + tol.max) * (1 + tc.max * dt), (1 + tol.max) * (1 + d.max)))


SEL_C1 = gcm.select(D["c1_f"], D["c_small_rated_v"], D["c_small_dielectric"], D["c_small_tolerance"])
SEL_BST = gcb.select(D["cbst_f"], D["cbst_rated_v"], D["cbst_dielectric"], D["cbst_tolerance"])
SEL_BYP = gcb.select(D["cbyp_f"], D["cbyp_rated_v"], D["cbyp_dielectric"], D["cbyp_tolerance"])
C1_LO, C1_HI = cap_factors(SEL_C1)
CB_LO, CB_HI = cap_factors(SEL_BST)


# ---------------------------------------------------------------- shunt, switch stage (ESTIMATE: self-heating)

R0 = D["rshunt_ohm"]
TOL_SH, TCR_SH = shunt.tolerance(D["rshunt_tol"]), shunt.tcr(R0)
BOLP, BOLO = shunt.param("perf_solder_heat").max, shunt.param("perf_offset_ohm").max  # solder-heat test limit
RATED_KW = shunt.inputs("rated_power")  # p70, knee_c, zero_c (DS derating curve)
THETA = (RATED_KW["zero_c"] - RATED_KW["knee_c"]) / RATED_KW["p70"]  # K/W, ESTIMATE from the derating curve
RATED_SH = shunt.calc.rated_power(ta_c=TA_MAX, **RATED_KW) * D["derate"]  # rating rows at the ambient maximum


def r_hi(t):
    """Highest shunt resistance at element temperature t: tolerance, TCR sign that raises R, solder-heat shift."""
    sign = 1.0 if t >= T_REF else -1.0
    return shunt.calc.resistance_worst(R0, TOL_SH.max, sign * TCR_SH.max, t, T_REF) + R0 * BOLP + BOLO


def r_lo(t):
    """Lowest shunt resistance at element temperature t."""
    sign = 1.0 if t >= T_REF else -1.0
    return shunt.calc.resistance_worst(R0, TOL_SH.min, sign * TCR_SH.min, t, T_REF) - R0 * BOLP - BOLO


def sh_elem(i, ta, r_of_t=r_hi):
    """ESTIMATE: element temperature at current i and ambient ta, x = THETA i^2 R(ta + x) from x = 0, stopping below
    1e-9 degC or after 400 updates (a rise not converged by then is used as it stands, as before)."""
    x = 0.0
    for _ in range(400):
        x_new = THETA * i * i * r_of_t(ta + x)
        if abs(x_new - x) < 1e-9:
            return ta + x_new
        x = x_new
    return ta + x


# Two trip levels on one shunt (engineer 2026-12-24). SLOW: the INA229 alert at i_alert_a, compared on every shunt conversion,
# catches overloads. FAST: the TPS48000 comparator, no timer capacitor, catches shorts.
GSERR = ina.inputs("current_error")["gserr"]
ALERT_ERR = (R0 * (TOL_SH.max + BOLP) + BOLO) / R0 + GSERR.max  # SOVL limit used uncalibrated: shunt and gain error
I_ALERT = (D["i_alert_a"] * (1 - ALERT_ERR), D["i_alert_a"] * (1 + ALERT_ERR))
FOSC = 1 + ina.param("fosc_tol_full").max
# Telemetry settings: codes of VSHCT, VBUSCT and AVG (INA229 DS p.22, Table 7-6), MODE Bh. The least noise in DS Table 8-2 that
# keeps the rate at the slowest clock, with shunt conversions over 280 us up to 1 kHz: Vos has no limit at or below that
# (DS p.5), so the faster errors assume it still holds. 5 kHz is the limit here: all 16 channels must be read within one update.
RATES = {"r10": (4, 2, 4), "r100": (4, 0, 2), "r1000": (4, 3, 0), "r5000": (1, 1, 0)}


def t_conv(code):
    """Slowest conversion time (s) of a VSHCT or VBUSCT code: typical row, oscillator at its low limit."""
    return ina.param(f"tct_{code}h_25c").typ * FOSC


# Longest time from an overload to ALERT low: it starts just after a shunt conversion does, so that one can miss it; then the bus
# conversion, a full shunt conversion, and t_alert_extra_s (ASSUMPTION). Averaging does not delay it (DS p.25, SLOWALERT 0).
T_ALERT_RUN = max(2 * t_conv(sh) + t_conv(bus) for sh, bus, _ in RATES.values()) + D["t_alert_extra_s"] \
    + tps.param("t_pd_inp_l").max

# V(SCP) between the bounded rows (DS p.7: 10.5, 28 and 140.5 kohm). DS eq. 5 is linear in RISCP (19 mV + 2 uA x RISCP), so
# one unit's threshold at a RISCP between two rows is the straight line between its two row values, and the line between
# the row minima (maxima) bounds it: MODEL (assumes each unit is linear, as eq. 5 is).
_ROWS = [(10500.0, tps.param("v_scp_r10k5")), (28000.0, tps.param("v_scp_r28k")), (140500.0, tps.param("v_scp_r140k5"))]
(_RA, _VA), (_RB, _VB) = next((a, b) for a, b in zip(_ROWS, _ROWS[1:]) if a[0] < D["riscp_ohm"] < b[0])


def vscp_bound(r, side):
    """V(SCP) bound ("min" or "max") at resistance r, on the line between the two rows around riscp_ohm."""
    va, vb = getattr(_VA, side), getattr(_VB, side)
    return va + (vb - va) * (r - _RA) / (_RB - _RA)


# the RISCP error (tolerance, TCR, solder-heat and endurance test limits) widens each side
VSCP_MIN = vscp_bound(D["riscp_ohm"] * RF_AGED.min, "min")
VSCP_MAX = vscp_bound(D["riscp_ohm"] * RF_AGED.max, "max")
TA_GRID = [TA.min + (TA.max - TA.min) * k / 14 for k in range(15)]
# Fast trip current. A short is over in microseconds, so the shunt is at the temperature the load left it at: from TA min
# unloaded to the highest steady current, the highest ALERT trip, at TA max.
_T_EL = (TA.min, T_REF, sh_elem(I_ALERT[1], TA.max))
I_TRIP = (VSCP_MIN / max(map(r_hi, _T_EL)), VSCP_MAX / min(map(r_lo, _T_EL)))


# ---------------------------------------------------------------- FET (ESTIMATE: typical curves)

TJMAX = fet.param("tj_tstg").max
RTHJA, RTHJC, RDS10 = fet.param("rth_ja").max, fet.param("rth_jc_bottom").max, fet.param("rds_on_10v").max
NORM = [(t, fet.param(f"norm_rds_{t}c").typ) for t in (25, 75, 100, 125, 150, 175)]
G25 = fet.param("rds_tj25_vgs8p24v_id50a").typ / fet.param("rds_tj25_vgs10v_id50a").typ
G175 = fet.param("rds_tj175_vgs8p24v_id50a").typ / fet.param("rds_tj175_vgs10v_id50a").typ
ZT = [(t, fet.param(f"zthjc_single_{k}").typ) for t, k in ((1e-5, "10us"), (1e-4, "100us"), (1e-3, "1ms"),
                                                             (1e-2, "10ms"), (1e-1, "100ms"))]


def interp(x, pts):
    """Linear interpolation in a sorted (x, y) table, held at the end values outside it (numpy.interp)."""
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def rds8(tj):
    """Rds(on) at the minimum gate drive 8.24 V and Tj: the bounded 10 V max x the Tj curve (typical) x the typical
    ratio Rds(8.24 V)/Rds(10 V), interpolated between 25 and 175 degC."""
    tc = min(max(tj, 25.0), 175.0)
    g = G25 + (G175 - G25) * (tc - 25.0) / 150.0
    return RDS10 * interp(tj, NORM) * g


def tj_steady(i, ta):
    """Self-consistent Tj = ta + RthJA i^2 Rds8(Tj), by bisection."""
    f = lambda t: ta + RTHJA * i * i * rds8(t) - t  # noqa: E731
    lo, hi = ta, 1000.0
    if f(lo) <= 0:
        return lo
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return 0.5 * (lo + hi)


LT = [math.log(t) for t, _ in ZT]
LZ = [math.log(z) for _, z in ZT]
SLOPE = [(z1 - z0) / (t1 - t0) for t0, t1, z0, z1 in zip(LT, LT[1:], LZ, LZ[1:])]


def zth(t):
    """ZthJC step response (single-pulse curve rows, log-log between them): the 10 us value below 10 us, RthJC max
    from 100 ms, 0 before the step."""
    if t <= 0:
        return 0.0
    if t >= ZT[-1][0]:
        return RTHJC
    lt = math.log(max(t, ZT[0][0]))
    i = min(bisect.bisect_right(LT, lt) - 1, len(SLOPE) - 1)
    return math.exp(LZ[i] + SLOPE[i] * (lt - LT[i]))


@functools.cache
def tj_nt(ta):
    """FET Tj at the highest steady current, the highest ALERT trip, at ambient ta: the start of the fault."""
    return tj_steady(I_ALERT[1], ta)


# ---------------------------------------------------------------- turn-on (ESTIMATE: Zth and SOA curves)

VBST_ON, VBST_OFF = tps.param("v_bst_src_on"), tps.param("v_bst_src_off")


K_LO = fet.param("gfs").min ** 2 / (4 * 50.0)  # square law ID = K (VGS - Vth)^2 from gfs min at its 50 A row condition


def slew_rate(vbst, vgs, c1, r1):
    """Ramp dV/dt of BUS_OUT while Q1 follows its gate: the bootstrap supply rides on BUS_OUT, so R1 keeps V(BST-SRC) - VGS across it all the way
    and charges C1 with a constant current. DS eq. 3 has 0.63 V(BST-SRC) there, the average of a gate that rises from ground: up to 1.4 times less."""
    return (vbst - vgs) / (r1 * c1)


# VGS while Q1 carries the start current. Lowest: Vth min less its typical fall from 25 to 175 degC (ESTIMATE, curve), nothing added for the current.
# Highest: Vth max plus its typical rise from 25 to 0 degC (ESTIMATE, curve), ta_min_c, plus what the design current and 2 A of inrush need at gfs min.
VGS_START = (fet.param("vgs_th").min - (fet.param("vgs_th_typ_25c").typ - fet.param("vgs_th_typ_175c").typ),
             fet.param("vgs_th").max + (fet.param("vgs_th_typ_0c").typ - fet.param("vgs_th_typ_25c").typ) + math.sqrt((I_DES + 2.0) / K_LO))
assert D["ta_min_c"] >= 0.0  # the curve is read from 0 degC up
SLEW = {"slow": slew_rate(VBST_ON.min, VGS_START[1], D["c1_f"] * C1_HI, D["r1_ohm"] * RF.max),
        "fast": slew_rate(VBST_OFF.max, VGS_START[0], D["c1_f"] * C1_LO, D["r1_ohm"] * RF.min)}
assert D["cload_f"] * SLEW["slow"] <= 2.0  # what VGS_START allows for at the slow corner
SOA_LAY125 = [(1e-6, "1us", [12, 20, 40, 50, 80]), (1e-5, "10us", [20, 40, 80]), (1e-4, "100us", [12, 40, 50, 80]),
              (1e-3, "1ms", [12, 40, 50, 80]), (1e-2, "10ms", [12, 20, 40, 50, 80]),
              (1e-1, "100ms", [12, 20, 40, 50, 80]), (math.inf, "dc", [12, 20, 40, 50, 80])]
SOA125 = {lab: [(float(v), fet.param(f"soa_tc125_{lab}_{v}v").typ) for v in vs] for _, lab, vs in SOA_LAY125}


def _loglog(pts, x):
    i = 0
    while i < len(pts) - 2 and pts[i + 1][0] <= x:
        i += 1
    (x0, y0), (x1, y1) = pts[i], pts[i + 1]
    return y0 * (x / x0) ** (math.log(y1 / y0) / math.log(x1 / x0))


SOA_LAY25 = [(1e-6, "1us", [12, 20, 40, 50, 80]), (1e-5, "10us", [50, 80]), (1e-4, "100us", [20, 40, 50, 80]),
             (1e-3, "1ms", [20, 40, 50, 80]), (1e-2, "10ms", [20, 40, 50, 80])]
SOA25 = {lab: [(float(v), fet.param(f"soa_tc25_{lab}_{v}v").typ) for v in vs] for _, lab, vs in SOA_LAY25}


def soa_limit(vds, tp, lay=SOA_LAY125, soa=SOA125):
    """ID limit on the TC 125 degC SOA (or the table given) at VDS for pulse width tp: log-log in VDS per line, then log-log in tp between
    the lines that cover VDS; None when no line applies (more than a decade past the longest covering line)."""
    vds = max(vds, 12.0)  # the curve starts at 12 V; the limit at a lower VDS is no lower (power-limited lines)
    avail = [(w, _loglog(soa[lab], vds)) for w, lab, _ in lay
             if w != math.inf and soa[lab][0][0] <= vds <= soa[lab][-1][0]]
    if not avail:
        return None
    if tp <= avail[0][0]:
        return avail[0][1]
    if tp >= avail[-1][0]:
        return avail[-1][1] if tp <= 10 * avail[-1][0] else None
    for (w0, y0), (w1, y1) in zip(avail, avail[1:]):
        if w0 <= tp <= w1:
            return _loglog([(w0, y0), (w1, y1)], tp)


def ramp_power(vb, s, load, t):
    """FET power and current at time t of the ramp into the 200 uF load: constant-current ('CC') or resistive load."""
    vout = min(s * t, vb)
    i = (I_DES if load == "CC" else I_DES * vout / vb) + D["cload_f"] * s
    return (vb - vout) * i, i


def turn_on(vb, s, load, base=TA_MAX, n=200, m=200):
    """One turn-on case: (peak Tj, I_eq / SOA limit or None). Tj by causal superposition of power steps on the ZthJC
    step response: n ramp steps (each at the larger of its end powers), then m log-spaced steps from 1 us to 1 s after
    the ramp with the FET at the design current, P = I^2 Rds8(Tj). I_eq = peak power / VBUS, against the SOA at the ramp
    time."""
    T = vb / s
    edges = [T * k / n for k in range(n + 1)]
    p_edge = [ramp_power(vb, s, load, t)[0] for t in edges]
    p_step = [max(a, b) for a, b in zip(p_edge, p_edge[1:])]
    z_ramp = [zth(T * d / n) for d in range(n + 1)]  # ramp edges are evenly spaced: n + 1 distinct delays
    ts, dp, prev = edges[:-1], [], 0.0
    for p in p_step:
        dp.append(p - prev)
        prev = p
    tj_pk = tj = base
    for k in range(n):
        tj = base + sum(dp[j] * z_ramp[k + 1 - j] for j in range(k + 1))
        tj_pk = max(tj_pk, tj)
    ts, tprev = list(ts), T
    for k in range(1, m + 1):
        t1 = T + 1e-6 * (1e6 ** (k / m))
        pss = I_DES ** 2 * rds8(tj)
        ts.append(tprev)
        dp.append(pss - prev)
        prev = pss
        tj = base + sum(d * zth(t1 - t0) for d, t0 in zip(dp, ts))
        tj_pk = max(tj_pk, tj)
        tprev = t1
    pmax = max(max(p_step), max(ramp_power(vb, s, load, T * k / 4000)[0] for k in range(4001)))
    lim = soa_limit(vb, T)
    return tj_pk, (None if lim is None else pmax / vb / lim)


def case_ok(r):
    return r[0] <= TJMAX and r[1] is not None and r[1] <= 1.0


CASES = [(load, s) for load in ("CC", "R") for s in ("slow", "fast")]


@functools.cache
def turn_on_cases():
    """The judged cases: both loads, both ramp corners, the lowest and highest bus of the block range."""
    return {(load, s, vb): turn_on(vb, SLEW[s], load) for load, s in CASES for vb in (VBUS.min, VBUS.max)}


@functools.cache
def largest_pass():
    """Largest grid bus voltage (12 V + 0.5 V steps, to 80 V) up to which every grid point passes, worst over the
    four load and ramp cases. Each sweep stops at its first failure: only the passing run from 12 V counts (vbus_lo_v is a TURNON-SOA case)."""
    out = []
    for load, s in CASES:
        last = None
        for k in range(int((80.0 - 12.0) / 0.5) + 1):
            vb = 12.0 + 0.5 * k
            if not case_ok(turn_on(vb, SLEW[s], load)):
                break
            last = vb
        out.append(last)
    return None if None in out else min(out)


# ---------------------------------------------------------------- fault

VTMR = tps.param("v_tmr_sc")
T_FAULT = tps.param("t_sc_hard").max  # current past the fast trip to PD low: comparator only, no timer capacitor (C(TMR) open row)
Z_OVER = zth(T_ALERT_RUN)


def tj_fault_end(i, tj0):
    """Tj after current i for T_ALERT_RUN: Tj = Tj0 + i^2 Z Rds8(Tj), damped fixed point; FET fully enhanced (ESTIMATE)."""
    t = tj0
    for _ in range(3000):
        tn = tj0 + i * i * Z_OVER * rds8(t)
        if tn > 2000.0 or abs(tn - t) < 1e-9:
            return tn
        t = 0.5 * (t + tn)
    return t


def e_aval(l, i, vb):
    """Not a DS equation: ideal-clamp avalanche energy 0.5 L i^2 V(BR) / (V(BR) - VBUS), clamp at V(BR) min."""
    vbr = fet.param("vbr_dss").min
    return 0.5 * l * i * i * vbr / (vbr - vb)


# ---------------------------------------------------------------- divider

def nodes(vin, r1, r2, r3, iu, io):
    """KCL at the EN/UVLO and OV nodes of BUS_IN - r1 - EN/UVLO - r2 - OV - r3 - GND (iu, io: pin currents out of the
    nodes). Returns (V(EN/UVLO), V(OV))."""
    a, b, c = 1 / r1, 1 / r2, 1 / r3
    m11, m12, m21, m22 = a + b, -b, b, -(b + c)
    q1, q2 = a * vin - iu, io
    det = m11 * m22 - m12 * m21
    return (q1 * m22 - m12 * q2) / det, (m11 * q2 - m21 * q1) / det


def trip_vin(vth, k, r1, r2, r3, iu, io):
    """Bus voltage at which node k (0 EN/UVLO, 1 OV) reaches vth: the node voltage is linear in the bus voltage."""
    v0, v1 = nodes(0.0, r1, r2, r3, iu, io)[k], nodes(1.0, r1, r2, r3, iu, io)[k]
    return (vth - v0) / (v1 - v0)


_ien, _iov = tps.param("i_en"), tps.param("i_ov")
I_EN, I_OV = _ien.max, _iov.max  # no min printed: both signs
LEAK = dict(iu=Param(min=-I_EN, max=I_EN, unit="A", ref=_ien.ref, review=_ien.review),
            io=Param(min=-I_OV, max=I_OV, unit="A", ref=_iov.ref, review=_iov.review))


def _ladder(f1, f2, f3):
    return R_DIV[0] * f1, R_DIV[1] * f2, R_DIV[2] * f3


# ---------------------------------------------------------------- monitor stage (INA229, shares the shunt)

CUR = ina.inputs("current_error")  # vos25, vos_drift, gserr, gs_drift (DS p.5)
VOS_DRIFT = CUR["vos_drift"]
GS_DRIFT = CUR["gs_drift"].with_typ(0.0)  # bound-only row
VOS = ina.param("vos_vcm48_25c")
LSB = ina.param("lsb_vshunt_adcr0_25c").typ / R0  # one shunt voltage step (ADCRANGE 0); SHUNT_CAL makes it CURRENT_LSB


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


# ---------------------------------------------------------------- requirements

def req_vsense_headroom():
    lim = D["adc_use_max"] * limit(HERE, "VSENSE-HEADROOM")  # 90 % of the ADCRANGE 0 full-scale sense voltage
    return wca(lambda ta: lim - I_DES * r_hi(sh_elem(I_DES, ta)), unit="V", ta=TA)  # solder-heat shift included


def req_ina_tj():
    lim = limit(HERE, "INA-TJ")
    rtja = ina.param("rtheta_ja").typ  # typical only: the result is a typical-based ESTIMATE
    iq = ina.param("iq_full").max  # active supply current, max only
    vol = ina.param("vol_25c").max  # ALERT_N low level at 1 mA

    def margin(ta, vs, r_tol, r_tcr, t_pu, vbus, zv, ib):
        i_alert = vs / r_era(D["r_alert_ohm"], r_tol, r_tcr, t_pu)  # ALERT_N asserted, sunk at VOL max
        p = vs * iq + vol * i_alert + vbus ** 2 / zv + vbus * ib  # V3V3 side plus the VBUS divider and input bias
        return lim - (ta + p * rtja)
    return wca(margin, unit="degC", ta=TA.max, vs=V3V3, r_tol=ERA_TOL, r_tcr=ERA_TCR, t_pu=TA,
               vbus=VBUS, zv=ina.param("zvbus_25c"), ib=ina.param("ib_25c"))


def req_diff_short():
    lim = limit(HERE, "DIFF-SHORT")
    return wca(lambda vbus: lim - vbus, unit="V", vbus=VBUS_HI)  # the open shunt path: the highest bus across IN+ / IN-


def req_vio_high():
    lim = limit(HERE, "VIO-HIGH")  # referenced to VS (DS p.3: VS + 0.3 V), so the rail and the level are separate
    return wca(lambda rail, level: rail + lim - level, unit="V", rail=V3V3, level=V3V3)


def i_v3v3():
    """Highest V3V3 current (A), worst corner: U_MON, both pull-ups held low, its digital pins' leakage, and U_MON charging c_miso_f from V3V3 on
    every second clock (alternating data, the most edges SPI can have)."""
    pins = 5  # CS_N, SCLK, MOSI, MISO, ALERT_N of U_MON
    return wca(lambda v, f1, f2: ina.param("iq_full").max + pins * I_INA_IO.max + v / (D["r_fault_ohm"] * f1) + v / (D["r_pgood_ohm"] * f2)
               + D["c_miso_f"] * v * D["spi_hz"] / 2, unit="A", v=V3V3, f1=RF_AGED, f2=RF_AGED).max


def req_v3v3_i():
    lim = limit(HERE, "V3V3-I")
    return wca(lambda: lim - i_v3v3(), unit="A")


def req_miso_rout():
    lim = abs(limit(HERE, "MISO-ROUT"))
    i_test = 1e-3  # A, IOL = 1 mA: the voh_25c row condition
    return wca(lambda f: lim - D["r_miso_ohm"] * f * i_test, unit="V", f=RJ_AGED)


def req_iout():
    lim = limit(HERE, "IOUT")

    def margin(tol, tcr, ta):
        return lim - V3V3.max / r_era(D["r_alert_ohm"], tol, tcr, ta)  # ALERT_N sink: VS max into R_ALERT
    return wca(margin, unit="A", tol=ERA_TOL, tcr=ERA_TCR, ta=TA)


def req_uvlo_rise():
    lim = limit(HERE, "UVLO-RISE")
    return wca(lambda vth, f1, f2, f3, iu, io: lim - trip_vin(vth, 0, *_ladder(f1, f2, f3), iu, io), unit="V",
               vth=tps.param("v_uvlor"), f1=RF_AGED, f2=RF_AGED, f3=RF_AGED, **LEAK)


def req_ov_rise():
    lim = limit(HERE, "OV-RISE")
    return wca(lambda vth, f1, f2, f3, iu, io: trip_vin(vth, 1, *_ladder(f1, f2, f3), iu, io) - lim, unit="V",
               vth=tps.param("v_ovr"), f1=RF_AGED, f2=RF_AGED, f3=RF_AGED, **LEAK)


def req_ov_release():
    lim = limit(HERE, "OV-RELEASE")
    return wca(lambda vth, f1, f2, f3, iu, io: trip_vin(vth, 1, *_ladder(f1, f2, f3), iu, io) - lim, unit="V",
               vth=tps.param("v_ovf"), f1=RF_AGED, f2=RF_AGED, f3=RF_AGED, **LEAK)


def req_en_pin_vbus_hi():
    lim = limit(HERE, "EN-PIN-VBUS-HI")
    return wca(lambda f1, f2, f3, iu, io: lim - nodes(VBUS_HI.max, *_ladder(f1, f2, f3), iu, io)[0], unit="V",
               f1=RF, f2=RF, f3=RF, **LEAK)


def req_ov_pin_vbus_hi():
    lim = limit(HERE, "OV-PIN-VBUS-HI")
    return wca(lambda f1, f2, f3, iu, io: lim - nodes(VBUS_HI.max, *_ladder(f1, f2, f3), iu, io)[1], unit="V",
               f1=RF, f2=RF, f3=RF, **LEAK)


def req_sc_trip_min():
    """The lowest fast trip against the highest slow trip: an overload is left to the INA229."""
    return wca(lambda: I_TRIP[0] - I_ALERT[1], unit="A")


def req_alert_run():
    """The lowest ALERT trip against the design current. Another channel's fault may trip it (engineer 2026-12-31: channels need not ride through)."""
    return wca(lambda: I_ALERT[0] - I_DES, unit="A")


def shunt_pulse():
    """ESTIMATE, not a requirement (the datasheet prints no pulse limit): (energy J, Vishay's single-pulse energy J) for the shunt.
    Pulse: the highest fast-trip current for the longest ALERT time, from the element temperature at the highest ALERT trip and
    TA max. Limit: Vishay's online calculator, E = E25 (rise - (T - 25)) / rise; it holds for pulses shorter than the calculator's
    cross-over time (27 ms at 70 degC), which T_ALERT_RUN is."""
    t = sh_elem(I_ALERT[1], TA_MAX)
    rise = D["shunt_pulse_rise_c"]
    return I_TRIP[1] ** 2 * r_hi(t) * T_ALERT_RUN, D["shunt_pulse_j_per_ohm"] * R0 * (rise - (t - 25.0)) / rise


def req_soft_shunt_p():
    i = I_ALERT[1]
    return wca(lambda: RATED_SH - shunt.calc.dissipation(i, r_hi(sh_elem(i, TA_MAX))), unit="W")


def req_soft_fet_tj():
    lim = limit(HERE, "SOFT-FET-TJ")
    return wca(lambda: lim - tj_nt(TA_MAX), unit="degC")


def req_fet_tj():
    lim = limit(HERE, "FET-TJ")
    return wca(lambda: lim - tj_steady(I_DES, TA_MAX), unit="degC")


def req_shunt_p():
    return wca(lambda: RATED_SH - shunt.calc.dissipation(I_DES, r_hi(sh_elem(I_DES, TA_MAX))), unit="W")


def req_shunt_elem_t():
    lim = limit(HERE, "SHUNT-ELEM-T")
    return wca(lambda: lim - sh_elem(I_DES, TA_MAX), unit="degC")


def req_tps_tj():
    lim = limit(HERE, "TPS-TJ")
    rpd = tps.param("r_flt_pd").max  # FLT and FLT_GD pull-down resistance, max
    ignd, rtja = tps.param("i_gnd_full").max, tps.param("rth_ja").typ  # rth_ja typical only: ESTIMATE

    def margin(v33, f_fault, f_pgood, vbus):
        i_flt = v33 / (D["r_fault_ohm"] * f_fault)
        i_pg = v33 / (D["r_pgood_ohm"] * f_pgood)
        p = vbus * ignd + rpd * i_flt * i_flt + rpd * i_pg * i_pg
        return lim - (TA_MAX + p * rtja)
    return wca(margin, unit="degC", v33=V3V3, f_fault=RF, f_pgood=RF, vbus=VBUS)


def req_turnon_tj():
    lim = limit(HERE, "TURNON-TJ")
    return wca(lambda: lim - max(r[0] for r in turn_on_cases().values()), unit="degC")


def req_turnon_soa():
    lim = limit(HERE, "TURNON-SOA")
    ratios = [r[1] for r in turn_on_cases().values()]
    return wca(lambda: -math.inf if None in ratios else lim - max(ratios), unit="1")


def req_turnon_soa_25():
    """The 25 degC curves start at 20 V from 100 us up: the limit at 20 V stands for a lower VDS (it is no higher)."""
    lim, out = limit(HERE, "TURNON-SOA-25"), []
    for (load, s, vb), r in turn_on_cases().items():
        t = vb / SLEW[s]
        out.append(r[1] * soa_limit(vb, t) / soa_limit(max(vb, 20.0), t, SOA_LAY25, SOA25))
    return wca(lambda: lim - max(out), unit="1")


def req_turnon_vmax():
    lim, v = limit(HERE, "TURNON-VMAX"), largest_pass()
    return wca(lambda: -math.inf if v is None else v - lim, unit="V")


def req_fault_tj():
    lim = limit(HERE, "FAULT-TJ")
    return wca(lambda: lim - tj_fault_end(max(I_FAULT, I_TRIP[1]), tj_nt(TA_MAX)), unit="degC")


def req_fault_i_limit():
    lim = limit(HERE, "FAULT-I-LIMIT")
    lo, hi = 0.0, 5000.0  # bisection on the fault current that ends at TJMAX
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if tj_fault_end(mid, tj_nt(TA_MAX)) <= TJMAX else (lo, mid)
    return wca(lambda: lo - lim, unit="A")


def req_fault_id_pulse():
    lim = limit(HERE, "FAULT-ID-PULSE")
    return wca(lambda: lim - max(I_FAULT, I_TRIP[1]), unit="A")


def req_fault_cs():
    """ESTIMATE: uses the cable-short model (fault_far)."""
    lim = limit(HERE, "FAULT-CS")
    return wca(lambda: lim - fault_far_worst()["i"] * r_hi(TA_MAX), unit="V")  # cable-short peak, no self-heating


def req_avalanche_e():
    lim = limit(HERE, "AVALANCHE-E")
    ls = [x * 1e-6 for x in D["l_lead_uh"]]
    return wca(lambda l, i, vb: lim - e_aval(l, i, vb), unit="J", l=Param(min=min(ls), max=max(ls), unit="H"),
               i=Param(min=I_ALERT[1], max=max(I_FAULT, I_TRIP[1]), unit="A"), vb=VBUS)


def req_cbst_min():
    lim = limit(HERE, "CBST-MIN")
    need = tps.calc.cbst_min(fet.param("qg").max, D["dv_bst_v"], D["c1_f"] * C1_HI)  # DS eq. 4, C1 at its max
    return wca(lambda: lim * CB_LO - need, unit="F")


def req_gate_good():
    lim = limit(HERE, "GATE-GOOD")
    return wca(lambda good, off: lim - (good - off), unit="V", good=tps.param("v_g_good"), off=VBST_OFF)


def req_c1_voltage():
    rated = SEL_C1.part.param("rated_v").max
    return wca(lambda vbus: rated - (vbus + VBST_OFF.max), unit="V", vbus=VBUS)


def ratings():
    """(name, applied lo, applied hi, rating Param) for every rating row the design applies (old report section 10)."""
    v3 = V3V3.max
    i_fpu = v3 / (D["r_fault_ohm"] * RF.min)
    i_ppu = v3 / (D["r_pgood_ohm"] * RF.min)
    vbst_max = max(VBST_OFF.max, VBST_ON.max)  # highest charge-pump row
    v_sh = max(I_DES * r_hi(sh_elem(I_DES, ta)) for ta in (TA.min, TA.max))
    pin_max = [nodes(VBUS_HI.max, *_ladder(*f), su * I_EN, so * I_OV)
               for f in itertools.product((RF.min, RF.max), repeat=3) for su in (-1, 1) for so in (-1, 1)]
    en_hi = (min(p[0] for p in pin_max), max(p[0] for p in pin_max))
    ov_hi = (min(p[1] for p in pin_max), max(p[1] for p in pin_max))
    rtop = [(VBUS_HI.max - nodes(VBUS_HI.max, *_ladder(*f), su * I_EN, so * I_OV)[0], R_DIV[0] * f[0])
            for f in itertools.product((RF.min, RF.max), repeat=3) for su in (-1, 1) for so in (-1, 1)]
    vs_lo = VBUS.min
    t = tps.param
    return [
        ("BUS_IN at VS, rec, cable-short peak", vs_lo, fault_far_worst()["bus"], t("rec_vs")),
        ("BUS_IN at VS, abs", vs_lo, VBUS.max, t("abs_input_vs_pos")),
        ("VS, CS+, CS- to GND, abs, cable-short peak", vs_lo, fault_far_worst()["bus"], t("abs_vs_cs_gnd")),
        ("SRC to GND, abs", -vf_hi(fault_far_worst()["i"]), VBUS.max, t("abs_src_gnd")),
        ("CS+ to CS-, normal", 0.0, v_sh, t("abs_cs_pair")),
        ("CS+ to CS-, fault (reverse: this load feeding another channel's short)", -max(I_FAULT, fault_far_worst()["reverse"]) * r_hi(TA_MAX),
         fault_far_worst()["i"] * r_hi(TA_MAX), t("abs_cs_pair")),
        ("EN/UVLO at vbus_hi, rec", *en_hi, t("rec_en_inp_cs_sel")),
        ("EN/UVLO at vbus_hi, abs", *en_hi, t("abs_input_vs_pos")),
        ("OV at vbus_hi, abs", *ov_hi, t("abs_input_vs_pos")),
        ("EN (INP) logic high, rec", 0.0, v3, t("rec_en_inp_cs_sel")),
        ("FAULT_N / PGOOD_N at V3V3 max, rec", 0.0, v3, t("rec_flt")),
        ("FAULT_N / PGOOD_N at V3V3 max, abs", 0.0, v3, t("abs_flt_gnd")),
        ("FLT sink current", 0.0, max(i_fpu, i_ppu), t("abs_i_flt_sink")),
        ("ISCP pin", 0.0, t("i_iscp").max * D["riscp_ohm"] * RF.max, t("abs_iscp_tmr_scp_test")),
        ("TMR pin", 0.0, VTMR.max, t("abs_iscp_tmr_scp_test")),
        ("V(BST-SRC) and gate to SRC", 0.0, vbst_max, t("abs_gate_bst_src")),
        ("FET VGS", 0.0, vbst_max, fet.param("vgs")),
        ("BST, PU, PD to GND", 0.0, VBUS.max + vbst_max, t("abs_gate_out_gnd")),
        ("FET VDS, TVS conducting at turn-off", 0.0, VBUS.max + vf_hi(fault_far_worst()["i"]), fet.param("vds_rating")),
        ("TA ambient (grade 1)", TA.min, TA.max, t("ta_grade_1")),
        ("FET drain current, continuous", 0.0, I_DES, fet.param("id_pcb")),
        ("FET drain current, fault", 0.0, fault_far_worst()["i"], fet.param("id_pulse")),
        ("C1 gate to GND", 0.0, VBUS.max + VBST_OFF.max, SEL_C1.part.param("rated_v")),
        ("CBST, BST to SRC", 0.0, vbst_max, SEL_BST.part.param("rated_v")),
        ("VS and SRC bypass", 0.0, VBUS.max, SEL_BYP.part.param("rated_v")),
        ("R_TOP voltage at vbus_hi", 0.0, max(v for v, _ in rtop), era.param("v_limit")),
        ("R_TOP power at vbus_hi", 0.0, max(v * v / r for v, r in rtop), era.param("p85")),
        ("VS and SRC bypass, low corner", D["cbyp_f"] * cap_factors(SEL_BYP)[0], D["cbyp_f"], t("rec_cap_vs_src")),
        ("CBST, low corner", D["cbst_f"] * CB_LO, D["cbst_f"], t("rec_cap_bst_src")),
        ("TPS48000 Tj, rec", TA.min, tps.param("tj_abs").max - req_tps_tj().min, t("rec_tj")),
        ("FET drain current vs TC 100 degC rating", 0.0, I_DES, fet.param("id_tc100")),
        ("FET drain current vs TC 25 degC rating", 0.0, I_DES, fet.param("id_tc25")),
        ("FET dissipation vs TC 25 degC rating, derated to a case at ta_max_c", 0.0,
         I_DES ** 2 * rds8(tj_steady(I_DES, TA_MAX)),
         Param(max=fet.param("ptot_tc25").max * (TJMAX - TA_MAX) / (TJMAX - 25.0), unit="W")),
        ("FET dissipation, PCB, derated from TA 25 degC to ta_max_c", 0.0,
         I_DES ** 2 * rds8(tj_steady(I_DES, TA_MAX)),
         Param(max=fet.param("ptot_pcb").max * (TJMAX - TA_MAX) / (TJMAX - 25.0), unit="W")),
        ("Shunt sense voltage vs (P x R)^1/2, lowest R", 0.0, v_sh,
         Param(max=shunt.calc.max_working_voltage(RATED_SH, r_lo(TA_MAX)), unit="V")),
    ]


def rating_margin(lo, hi, rating):
    """Margin of one row as a fraction of the rating: min over its bounds of (room to the bound) / |bound|. A 0 V
    applied low against a 0 V rating low (GND-referenced) is not a margin."""
    out = []
    if rating.max is not None:
        out.append((rating.max - hi) / abs(rating.max))
    if rating.min is not None and not (lo == 0.0 and rating.min == 0.0):
        out.append((lo - rating.min) / (abs(rating.min) or 1.0))
    return min(out)


def req_ratings():
    rows = ratings()
    return wca(lambda: min(rating_margin(lo, hi, r) for _, lo, hi, r in rows), unit="1")


def req_trip_max():
    lim = limit(HERE, "TRIP-MAX")  # design:trip_max_a, the lowest supply limit the block is proven for
    return wca(lambda: lim - I_ALERT[1], unit="A")


def req_ov_rise_max():
    lim = limit(HERE, "OV-RISE-MAX")
    return wca(lambda vth, f1, f2, f3, iu, io: lim - trip_vin(vth, 1, *_ladder(f1, f2, f3), iu, io), unit="V",
               vth=tps.param("v_ovr"), f1=RF_AGED, f2=RF_AGED, f3=RF_AGED, **LEAK)


def _i_div(vbus, f):
    return vbus / (sum(R_DIV) * f)


def req_div_i_max():
    lim = limit(HERE, "DIV-I-MAX")
    return wca(lambda f: lim - _i_div(VBUS.max, f), unit="A", f=RF_AGED)


def req_div_i_min():
    lim = limit(HERE, "DIV-I-MIN")
    return wca(lambda f: _i_div(VBUS.min, f) - lim, unit="A", f=RF_AGED)


def req_start_blank():
    """MODEL, ESTIMATE: square law ID = K (VGS - Vth)^2 with K from gfs min at its 50 A row condition (gfs = 2 (K ID)^1/2)
    and Vth max plus its typical rise to 0 degC (curve); ID = design current plus the fast-corner inrush into cload_f. The SCP comparator is watched
    only after PD-SRC passes V(G_GOOD) (DS 7.3.3), so VGS below its min during the ramp means the inrush cannot trip."""
    lim = limit(HERE, "START-BLANK")
    i = I_DES + D["cload_f"] * SLEW["fast"]
    cold = fet.param("vgs_th_typ_0c").typ - fet.param("vgs_th_typ_25c").typ
    return wca(lambda vth: lim - (vth + cold + math.sqrt(i / K_LO)), unit="V", vth=fet.param("vgs_th").max)


# ---------------------------------------------------------------- accuracy (one-point gain calibration at cal_i_a, cal_ta_c)

# EOL is information only (OI-eol): the fixed 0.5 mohm test-limit term is 10 % of 5 mohm.
LIFE = shunt.param("perf_load_life").max * R0 + BOLO  # EOL: load-life test limit, +/-(1 % + 0.0005 ohm)


def meas_i(i_true, tau, alpha, s_abs, t_el, t_amb, gserr, gs_drift, vos25, vos_drift):
    """INA229 current reading (A) before calibration (ported from INA229HighSideMonitor)."""
    i_seen = i_true * (shunt.calc.resistance_worst(R0, tau, alpha, t_el, T_REF) + s_abs) / R0
    return i_seen + ina.calc.current_error(i_seen, R0, vos25, vos_drift, gserr, gs_drift, t_amb)


def cal_error(i_true, tau, alpha, s_abs, aging, t_cal, t_cal_amb, t_sh, t_amb, gserr, gs_drift, vos25, vos_drift, e_ref, q_cal, q_run):
    """Calibrated current error (fraction of reading), one gain written at the calibration point; aging is the shunt
    shift after calibration (ohm). q_cal, q_run: what adds to the reading (A) at calibration and in use. Ported from INA229HighSideMonitor, plus aging."""
    reading = meas_i(D["cal_i_a"], tau, alpha, s_abs, t_cal, t_cal_amb, gserr, gs_drift, vos25, vos_drift) + q_cal
    gain = D["cal_i_a"] * (1.0 + e_ref) / reading
    return (gain * (meas_i(i_true, tau, alpha, s_abs + aging, t_sh, t_amb, gserr, gs_drift, vos25, vos_drift) + q_run)
            - i_true) / i_true


@functools.cache
def cur_err(aging, at=(I_DES, -I_DES)):
    """Worst |calibrated current error| at the currents `at` (+/-6 A), as a fraction. Quantisation, common-mode and supply rejection count in both
    readings, so the calibration gain scales them too. INL is left out: it has a typical figure only (inl_err)."""
    s_max = R0 * BOLP + BOLO
    t_sh = Param(min=TA.min, max=sh_elem(I_DES, TA.max), unit="degC")
    tc = D["cal_ta_c"]
    es = [wca(cal_error, unit="1", i_true=i, tau=TOL_SH, alpha=TCR_SH, s_abs=Param(min=-s_max, max=s_max, unit="ohm"),
            aging=Param(min=-aging, max=aging, unit="ohm"), t_cal=Param(min=tc - D["cal_ta_tol_c"], max=sh_elem(D["cal_i_a"], tc + D["cal_ta_tol_c"]), unit="degC"),
            t_cal_amb=Param(min=tc - D["cal_ta_tol_c"], max=tc + D["cal_ta_tol_c"], unit="degC"), t_sh=t_sh, t_amb=TA, gserr=GSERR, gs_drift=GS_DRIFT, vos25=VOS, vos_drift=VOS_DRIFT,
            e_ref=Param(min=-D["cal_ref_pct"] / 100, max=D["cal_ref_pct"] / 100, unit="1"),
            q_cal=q, q_run=q) for i in at for q in cm_reading()]  # calibrated at a positive current: an offset partly cancels at +6 A and adds at -6 A
    return max(max(abs(e.min), abs(e.max)) for e in es)


def cm_reading():
    """What bus voltage (CMRR), V3V3 (PSRR) and quantisation add to a reading (A), as two ranges, one for each sign the CMRR can have. The offset row is
    at 48 V and 3.3 V: the bus is always below that, so the CMRR part has the same sign at calibration and in use, and any size within the range."""
    dvs = max(V3V3.max - D["v3v3_nom_v"], D["v3v3_nom_v"] - V3V3.min)
    k, b = 10 ** (-ina.param("cmrr_full").min / 20) / R0, ina.param("vos_psrr_full").max * dvs / R0 + LSB
    lo, hi = k * (VBUS.min - 48.0), k * (VBUS.max - 48.0)  # INA229 DS p.5, table header: VCM = 48 V
    return Param(min=lo - b, max=hi + b, unit="A"), Param(min=-hi - b, max=-lo + b, unit="A")


def cm_err(i):
    """Current error (fraction, at current i) from the offset that moves with the bus voltage (CMRR) and with V3V3 (PSRR), calibrated at any point of both ranges and
    used at any other. The offset row is at 48 V and 3.3 V; both changes from there count, less what the calibration removes."""
    cmrr, dvs = 10 ** (-ina.param("cmrr_full").min / 20), max(V3V3.max - D["v3v3_nom_v"], D["v3v3_nom_v"] - V3V3.min)
    v0, bus = 48.0, (VBUS.min, VBUS.max)  # INA229 DS p.5, table header: VCM = 48 V
    cm = max(abs((u - v0) / i - (c - v0) / D["cal_i_a"]) for u in bus for c in bus) * cmrr
    return (cm + ina.param("vos_psrr_full").max * dvs * (1 / I_DES + 1 / D["cal_i_a"])) / R0


@functools.cache
def vbus_err():
    """Worst |bus voltage error| (fraction of reading, no gain calibration) over the bus range: gain, drift, offset, 1 LSB, and
    R_VB against the VBUS input impedance ZVBUS (25 degC row) after the fixed firmware factor 1 + R_VB / ZVBUS typ. ESTIMATE: INL and
    the supply rejection of the offset have typical figures only (vbus_err_typ)."""
    p, lsb = ina.param, ina.param("lsb_vbus_25c").typ

    zv = p("zvbus_25c")
    corr = 1 + D["r_vb_ohm"] / zv.typ

    def err(v, g, d, o, od, t, z, f):
        return (1 + g + d * (t - T_REF) + (o + od * (t - T_REF)) / v) * corr * z / (z + D["r_vb_ohm"] * f) - 1
    e = wca(err, unit="1", v=VBUS, g=p("gberr_25c"), d=p("gb_drift_25c"), o=p("vos_bus_25c"),
            od=p("vos_bus_drift_full"), t=TA, z=Param(min=zv.min, max=zv.max, unit="ohm"), f=RF_AGED)
    return max(abs(e.min), abs(e.max)) + lsb / VBUS.min + vbus_err_typ()


def vbus_err_typ():
    """The part of the bus voltage error (fraction) that has typical figures only: INL, and the offset's supply rejection at the lowest bus. The datasheet
    does not say what the INL is a fraction of: full scale, the usual meaning, is the larger."""
    dvs = max(V3V3.max - D["v3v3_nom_v"], D["v3v3_nom_v"] - V3V3.min)
    return ina.param("inl_25c").typ_spread * ina.param("vcm_abs").max / VBUS.min + ina.param("vos_bus_psrr_25c").typ_spread * dvs / VBUS.min


def inl_err():
    """ESTIMATE, not in any requirement: what the typical INL, taken as a fraction of the full input range, adds to the calibrated current error (fraction)."""
    return ina.param("inl_25c").typ_spread * ina.param("vdiff_adcr0_full").max * (1 / I_DES + 1 / D["cal_i_a"]) / R0 * (R0 / r_lo(TA_MAX))


def bus_alert(v):
    """(lowest, highest) BUS_OUT at which a bus voltage limit of the INA229 set to v trips: the reading error, and half a step of the limit register."""
    e, half = vbus_err(), 0.5 * BUS_LIMIT_LSB / v
    return v * (1 - e - half), v * (1 + e + half)


BUS_LIMIT_LSB = 3.125e-3  # V, BUVL and BOVL registers (INA229 DS p.26 and p.27, Tables 7-19 and 7-20)


def v_drop_run():
    """Highest drop from BUS_IN to BUS_OUT while the slow trip allows it: shunt and FET, both hot."""
    i = I_ALERT[1]
    return i * (r_hi(sh_elem(i, TA_MAX)) + rds8(tj_steady(i, TA_MAX)))


def req_bus_uv_latch():
    lim = limit(HERE, "BUS-UV-LATCH")
    return wca(lambda vth, f1, f2, f3, iu, io: bus_alert(D["v_buvl_v"])[0] - trip_vin(vth, 0, *_ladder(f1, f2, f3), iu, io) - lim, unit="V",
               vth=tps.param("v_uvlof"), f1=RF_AGED, f2=RF_AGED, f3=RF_AGED, **LEAK)


def req_bus_uv_run():
    lim = limit(HERE, "BUS-UV-RUN")
    return wca(lambda: lim - v_drop_run() - bus_alert(D["v_buvl_v"])[1], unit="V")


def req_bus_ov_latch():
    lim = limit(HERE, "BUS-OV-LATCH")
    return wca(lambda vth, f1, f2, f3, iu, io: trip_vin(vth, 1, *_ladder(f1, f2, f3), iu, io) - bus_alert(D["v_bovl_v"])[1] - lim, unit="V",
               vth=tps.param("v_ovr"), f1=RF_AGED, f2=RF_AGED, f3=RF_AGED, **LEAK)


def req_bus_ov_run():
    lim = limit(HERE, "BUS-OV-RUN")
    return wca(lambda: bus_alert(D["v_bovl_v"])[0] - lim, unit="V")


def _pwr(aging):
    return (1 + cur_err(aging, (I_DES,))) * (1 + vbus_err()) - 1  # PWR-ERR-BOL is stated at +6 A; firmware or POWER register product; register LSB negligible


def req_cur_err_bol():
    lim = limit(HERE, "CUR-ERR-BOL")
    return wca(lambda: lim - cur_err(0.0), unit="1")


def req_vbus_err_bol():
    lim = limit(HERE, "VBUS-ERR-BOL")
    return wca(lambda: lim - vbus_err(), unit="1")


def req_pwr_err_bol():
    lim = limit(HERE, "PWR-ERR-BOL")
    return wca(lambda: lim - _pwr(0.0), unit="1")


# ---------------------------------------------------------------- turn-on into a short (ESTIMATE)

T_CONV = t_conv(0)  # 50 us typ, +/-1 % oscillator (DS p.5 FOSC_TOL)


def short_on_tj(vb, i_lim, vth, gfs, vbst, tau, phase, dt=1e-6, t_alert=None):
    """MODEL, ESTIMATE: peak FET Tj when switched on into a dead short. Bus: cbus_f, the supply's c_psu_f
    and the cload_f of the other channels in one capacitor at vb (no wiring), refilled by the supply at up to i_lim. Gate: exponential to vbst with tau = R1 C1 (source at 0 V). ID = K (VGS - vth)^2,
    K = gfs^2 / (4 x 50 A). The TPS48000 comparator is blind until V(G_GOOD) (DS 7.3.3) and is not credited. The INA229
    averages the current over back-to-back shunt-only conversions; the first average over the ALERT limit ends in
    t_alert_extra_s, then INP low to PD low. Cut-off is the later of that and 1.5 conversions after the current itself
    crosses the limit (INA229 DS 8.2: plan for 1.5 x the conversion time from the fault). phase: how far into a conversion the FET starts to conduct (0 to 1).
    t_alert (s): replaces that rule with a fixed time from the crossing to ALERT low."""
    k, t = gfs ** 2 / (4 * 50.0), -tau * math.log(1 - vth / vbst)
    v, acc, edge, off, cross, p = vb, 0.0, t + phase * T_CONV, None, None, []
    c_all = D["cbus_f"] * (1 + D["cbus_tol"]) + D["c_psu_f"] + (D["n_ch_bus"] - 1) * D["cload_f"]
    n, t_pd = T_CONV / dt, tps.param("t_pd_inp_l").max  # n: samples in a full conversion, FET-off time included
    while off is None or t < off:
        t += dt
        i = k * (vbst * (1 - math.exp(-t / tau)) - vth) ** 2 if v > 0 else 0.0
        p.append(v * i)
        v = max(0.0, min(vb, v + (i_lim - i) * dt / c_all))
        acc += i
        cross = t if cross is None and i > I_ALERT[1] else cross
        if t_alert is not None:
            off = cross + t_alert + t_pd if cross is not None else None
        elif off is None and t >= edge:
            if acc / n > I_ALERT[1]:
                off = max(t + D["t_alert_extra_s"], cross + 1.5 * T_CONV) + t_pd
            acc, edge = 0.0, edge + T_CONV
    w = max(1, len(p) // 250)
    q = [max(p[j:j + w]) for j in range(0, len(p), w)]
    dp = [b - a for a, b in zip([0.0] + q, q)]
    z = [zth(j * w * dt) for j in range(len(q) + 1)]
    return max(TA_MAX + sum(dp[j] * z[n - j] for j in range(n)) for n in range(1, len(q) + 1))


def req_short_on_tj():
    lim = limit(HERE, "SHORT-ON-TJ")
    vth, gfs, r1c1 = fet.param("vgs_th"), fet.param("gfs"), D["r1_ohm"] * D["c1_f"]
    cases = itertools.product(((vth.min, gfs.typ), (vth.max, gfs.min)), (VBST_ON.min, VBST_OFF.max),
                              (RF.min * C1_LO, RF.max * C1_HI), (0.02, 0.25, 0.5, 0.75, 1.0))
    tj = max(short_on_tj(VBUS.max, I_FAULT, vt, g, vbst, r1c1 * f, ph) for (vt, g), vbst, f, ph in cases)
    return wca(lambda: lim - tj, unit="degC")


def alert_time_max():
    """ESTIMATE: the longest time (s, to 1 us, rounded down) from the current passing the ALERT limit to ALERT low that keeps
    SHORT-ON-TJ, over the same gate and FET corners: the number to hold a bench measurement against."""
    lim = limit(HERE, "SHORT-ON-TJ")
    vth, gfs, r1c1 = fet.param("vgs_th"), fet.param("gfs"), D["r1_ohm"] * D["c1_f"]
    cases = list(itertools.product(((vth.min, gfs.typ), (vth.max, gfs.min)), (VBST_ON.min, VBST_OFF.max),
                                   (RF.min * C1_LO, RF.max * C1_HI)))
    lo, hi = 0, 256
    while hi - lo > 1:
        m = (lo + hi) // 2
        ok = all(short_on_tj(VBUS.max, I_FAULT, vt, g, vbst, r1c1 * f, 0.0, t_alert=m * 1e-6) <= lim
                 for (vt, g), vbst, f in cases)
        lo, hi = (m, hi) if ok else (lo, m)
    return lo * 1e-6


def req_alert_start():
    return wca(lambda: I_ALERT[0] - (I_DES + D["cload_f"] * SLEW["fast"]), unit="A")


def req_en_level():
    """INP high level: the host EN port at V3V3 min (ASSUMPTION: rail-level high) less the INP leakage in R_ALERT."""
    lim = limit(HERE, "EN-LEVEL")
    return wca(lambda f, v: v - tps.param("i_inp").max * D["r_alert_ohm"] * f - lim, unit="V", f=RF_AGED, v=V3V3)


def v_inp_off(i_en, i_alert, i_ina, f_pd, f_alert):
    """ESTIMATE: INP voltage while the host pin on EN floats. Leakage i_en enters at EN, i_alert (host pin on ALERT_N) and i_ina (INA229
    ALERT) at INP; all of it leaves through R_EN_PD. The INP current is left out: it only lowers the voltage."""
    return (i_en + i_alert + i_ina) * D["r_en_pd_ohm"] * f_pd + (i_alert + i_ina) * D["r_alert_ohm"] * f_alert


I_HOST, I_INA_IO = Param(min=-D["i_host_leak_a"], max=D["i_host_leak_a"]), Param(min=0.0, max=ina.param("io_leak_25c").max)


def req_en_off():
    lim = limit(HERE, "EN-OFF")
    return wca(lambda **x: lim - v_inp_off(**x), unit="V", i_en=I_HOST, i_alert=I_HOST, i_ina=I_INA_IO, f_pd=RF_AGED, f_alert=RF_AGED)


def cbyp_biased():
    """ESTIMATE: C_VS and C_SRC (F) at vbus_hi_v: Murata's typical DC bias curve times the lowest tolerance and temperature factor."""
    return SEL_BYP.nominal_at(VBUS.max).typ * cap_factors(SEL_BYP)[0]


def req_cbyp_min():
    """Direct: the lowest corner at the highest bus voltage, where the curve is lowest."""
    lim = limit(HERE, "CBYP-MIN")
    return wca(lambda: cbyp_biased() - lim, unit="F")


# ---------------------------------------------------------------- short at the end of the load lead, FET on (ESTIMATE)

def fault_far(vbst, vth, gfs, l_uh, l_sup, cbus, esr, n, cl, t_post=1e-4, dt=2e-8, vb=None):
    """MODEL, ESTIMATE: {result: worst value} of one short at the end of a load lead. Three sources at vb (default vbus_hi_v) discharge
    through the load-lead inductance l_uh (uH) and its lowest resistance, the shunt and the FET, from 6 A: the board capacitor cbus
    with esr, the supply's own output capacitor c_psu_f behind the supply lead l_sup (uH), and the load capacitor cl (no ESR) of n other
    channels, back through each one's lead (l_load_lo_uh), FET and shunt. The FET turns off T_FAULT after the current passes the highest
    fast trip; then the lead currents run on into cbus for t_post (s). FET: Rds8 at 125 degC, or saturated at K (VGS - vth)^2 with
    the bus less the resistive drops across it. Every on-time is under 10 us but for the longest leads, so Tj is the start Tj (tj_nt)
    plus the peak power x ZthJC of the whole on-time. """
    isat, rds = gfs ** 2 / (4 * 50.0) * (vbst - vth) ** 2, rds8(125.0)
    rs, l = D["r_load_lead_ohm"] + r_lo(TA_MAX), l_uh * 1e-6
    l_ch, r_ch, l_s = D["l_load_lo_uh"] * 1e-6, rs + rds, l_sup * 1e-6
    v = v_c = v_psu = v_ch = vb or VBUS.max
    i, i_psu, i_ch, t, t_off = I_DES, 0.0, 0.0, 0.0, None
    ipk = v_pk = p_pk = e_sh = rev = 0.0
    while t_off is None or t < t_off + t_post:
        t += dt
        if t_off is None or t < t_off:
            i = min(i + (v - i * (rs + rds)) / l * dt, isat)
            p_pk = max(p_pk, i * (max(isat * rds, v - isat * rs) if i >= isat else i * rds))
            ipk, e_sh = max(ipk, i), e_sh + i * i * r_hi(TA_MAX) * dt
            if t_off is None and i > I_TRIP[1]:
                t_off = t + T_FAULT
            if t_off is None and t > T_ALERT_RUN:
                raise ValueError("the short never reaches the fast trip")
        else:
            i = 0.0
        i_psu += (v_psu - v) / l_s * dt
        v_psu -= i_psu * dt / D["c_psu_f"]
        if n:
            i_ch += (v_ch - v - i_ch * r_ch) / l_ch * dt
            v_ch -= i_ch * dt / cl
            rev = max(rev, i_ch)
        i_b = i_psu + n * i_ch - i
        v_c += i_b * dt / cbus
        v = v_c + i_b * esr
        v_pk = max(v_pk, v)
    return {"tj": tj_nt(TA_MAX) + p_pk * zth(t_off), "i": ipk, "bus": v_pk, "reverse": rev, "e_shunt": e_sh, "t_on": t_off}


L_LOAD = [D["l_load_lo_uh"], 4.0, 6.2, 6.5, D["l_load_hi_uh"]]  # sweep of the load-lead inductance, uH
L_SUP = (D["l_supply_lo_uh"], 2.0, D["l_supply_hi_uh"])
C_BUS = (D["cbus_f"] * (1 - D["cbus_tol"]), D["cbus_f"] * (1 + D["cbus_tol"]))
# the other channels: how many have a load capacitor, and its size (a use limit: anything from 0 to cload_f)
OTHERS = [(0, None)] + [(n, D["cload_f"] * f) for n in (1, 2, 4, 8, D["n_ch_bus"] - 1) for f in (0.1, 0.25, 0.5, 0.75, 1.0)]


@functools.cache
def fault_far_cases():
    """{load-lead inductance: {result: worst value}} at the highest bus, and at the lowest, over the gate-drive and FET, supply-lead, board-capacitor and other-load corners."""
    vth, gfs, out = fet.param("vgs_th"), fet.param("gfs"), {}
    gate = ((VBST_OFF.max, vth.min, gfs.typ), (VBST_ON.min, vth.max, gfs.min))
    for l_uh in L_LOAD:
        r = {vb: [fault_far(*g, l_uh, ls, cb, esr, n, cl, vb=vb, dt=2e-8 if vb == VBUS.max else 1e-7) for g in gate for ls in L_SUP for cb in C_BUS
                  for esr in (0.0, D["cbus_esr_max_ohm"]) for n, cl in OTHERS] for vb in (VBUS.max, VBUS.min)}
        out[l_uh] = {k: max(x[k] for v in r.values() for x in v) for k in r[VBUS.max][0]} | {"t_on": max(x["t_on"] for x in r[VBUS.max])}
    return out


@functools.cache
def fault_far_worst():
    return {k: max(x[k] for x in fault_far_cases().values()) for k in next(iter(fault_far_cases().values()))}


@functools.cache
def short_cable(ft):
    """ESTIMATE: {tj, i, pin} of a short at the end of a load cable of ft feet (12 ft: l_load_lo_uh and r_load_lead_ohm, both
    scaled with length), strongest and weakest FET, no board-capacitor ESR. pin: current (A) into the INA229 VBUS pin."""
    old = {k: D[k] for k in ("l_load_lo_uh", "r_load_lead_ohm")}
    D.update({k: v * ft / 12 for k, v in old.items()})
    try:
        vth, gfs = fet.param("vgs_th"), fet.param("gfs")
        r = [fault_far(*g, D["l_load_lo_uh"], ls, cb, 0.0, n, cl) for g in ((VBST_OFF.max, vth.min, gfs.typ), (VBST_ON.min, vth.max, gfs.min)) for ls in L_SUP for cb in C_BUS for n, cl in OTHERS]
    finally:
        D.update(old)
    out = {k: max(x[k] for x in r) for k in ("tj", "i")}
    return out | {"pin": vf_hi(out["i"]) / (D["r_vb_ohm"] * RF_AGED.min)}


def bare_bus_peak():
    """ESTIMATE: BUS_IN peak of a cable short with only the channels' own bypass capacitors on the bus, at the lowest
    capacitance they have at vbus_hi_v (above it they lose more)."""
    g = (VBST_OFF.max, fet.param("vgs_th").min, fet.param("gfs").typ)
    return fault_far(*g, L_LOAD[0], D["l_supply_hi_uh"], D["n_ch_bus"] * cbyp_biased(), 0.0, 0, None)["bus"]


def req_fault_far_tj():
    lim = limit(HERE, "FAULT-FAR-TJ")
    return wca(lambda: lim - fault_far_worst()["tj"], unit="degC")


def req_fault_far_i():
    lim = limit(HERE, "FAULT-FAR-I")
    return wca(lambda: lim - fault_far_worst()["i"], unit="A")


# ---------------------------------------------------------------- output TVS and turn-off (ESTIMATE where labelled)

def vbr(t_c):
    """Lowest breakdown voltage at t_c: DS p.1, VBR(TJ) = VBR(25 degC) (1 + aT (TJ - 25))."""
    return tvs.param("vbr").min * (1 + tvs.param("tc_vbr").max * (t_c - 25.0))


def vf_hi(i):
    """ESTIMATE: TVS forward voltage at i (at least 50 A), straight line through the typical 50 and 100 A curve points,
    raised so that it meets the 50 A maximum row."""
    v50, v100 = tvs.param("vf_typ_50a").typ, tvs.param("vf_typ_100a").typ
    return max(v50, tvs.param("vf_50a").max) + (v100 - v50) / 50.0 * (i - 50.0)


def req_tvs_standoff():
    lim = limit(HERE, "TVS-STANDOFF")
    return wca(lambda: lim - VBUS.max, unit="V")


def req_tvs_ov():
    """The bus can sit anywhere up to the OV trip: the TVS must not conduct there."""
    return wca(lambda vth, f1, f2, f3, iu, io: vbr(TA.min) - trip_vin(vth, 1, *_ladder(f1, f2, f3), iu, io), unit="V",
               vth=tps.param("v_ovr"), f1=RF_AGED, f2=RF_AGED, f3=RF_AGED, **LEAK)


def req_tvs_fwd_i2t():
    """ESTIMATE: the far-short peak current decays to 0 at L I / VF with VF taken as low as the typical 10 A curve point:
    I^2 t = I^2 t / 3 (triangle), over the half-sine IFSM^2 x 8.3 ms / 2. Adiabatic scaling, not a datasheet rule."""
    used = max(i * i * (l * 1e-6 * i / tvs.param("vf_typ_10a").typ) / 3 for l, i in ((l, x["i"]) for l, x in fault_far_cases().items()))
    return wca(lambda: 1 - used / (tvs.param("ifsm").max ** 2 * 8.3e-3 / 2), unit="1")


def req_tvs_fwd_e():
    """ESTIMATE: 1/2 L I^2, all of it in the TVS (wire resistance ignored), over PPPM x 1 ms x 0.75: the 10/1000 us pulse
    falls to half in 1 ms, so its energy to that point is about the mean of 1 and 1/2. Derating line: DS p.4, Fig. 3."""
    e = max(0.5 * l * 1e-6 * i * i for l, i in ((l, x["i"]) for l, x in fault_far_cases().items()))
    k = 1 - (1 - tvs.param("pulse_derate_150c").typ) * (TA_MAX - 25.0) / 125.0
    return wca(lambda: 1 - e / (tvs.param("pppm").max * 1e-3 * 0.75 * k), unit="1")


def req_tvs_idle():
    """BUS_OUT stays below VBR (TVS-OV), so the only reverse current is the leakage row (25 degC, at VR above the bus:
    ESTIMATE at 70 degC). PD (TL 50 degC) is taken down on a straight line to zero at TJ max (ASSUMPTION)."""
    t, i = tvs.param, tvs.param("ir").max
    p = VBUS.max * i
    tj = TA_MAX + p * t("rth_ja").typ
    tjm = t("tj_oper").max
    m = [1 - i / t("ipp").max, 1 - p / (t("pd").max * (tjm - TA_MAX) / (tjm - 50.0)), 1 - tj / tjm,
         1 - TA_MAX / t("tstg").max, (TA.min - t("tj_oper").min) / 65.0, (TA.min - t("tstg").min) / 65.0]
    return wca(lambda: min(m), unit="1")


def req_vbus_neg_i():
    """ESTIMATE: current out of the INA229 VBUS pin through R_VB while the TVS conducts the far-short peak current; the
    pin's own clamp voltage (not printed) is taken as 0 V."""
    lim = limit(HERE, "VBUS-NEG-I")
    return wca(lambda f: lim - vf_hi(fault_far_worst()["i"]) / (D["r_vb_ohm"] * f), unit="A", f=RF_AGED)


def bus_overload_peak(i, esr=0.0):
    """ESTIMATE: BUS_IN peak (V) when the supply-lead current i is cut off at the highest bus: a source at VBUS, the lead and the board capacitor.
    ESR 0: the closed form VBUS + I (L / C)^1/2. Otherwise stepped every 10 ns to the first peak."""
    l, c = D["l_supply_hi_uh"] * 1e-6, C_BUS[0]
    if not esr:
        return VBUS.max + i * math.sqrt(l / c)
    v_c, peak = VBUS.max, 0.0
    while i > 0:
        v = v_c + esr * i
        peak, i, v_c = max(peak, v), i + (VBUS.max - v) / l * 1e-8, v_c + i / c * 1e-8
    return peak


def supply_lead_max():
    """ESTIMATE: the supply-lead inductance (H) at which BUS_IN peaks at its limit (BUS-IN-PEAK, overload case)."""
    return C_BUS[0] * ((D["cbyp_rated_v"] - VBUS.max) / (max(I_FAULT, I_TRIP[1]) + I_FAULT)) ** 2


def others_off_rise():
    """ESTIMATE: what the other channels add to a BUS_IN peak (V). The peak is above their lowest OV trip, so they can turn off as well, and their load
    current, up to the highest supply limit in total, has nowhere to go but the board capacitor. All of it at the same moment, without damping: the worst."""
    return I_FAULT * math.sqrt(D["l_supply_hi_uh"] * 1e-6 / C_BUS[0])


def req_bus_in_peak():
    """ESTIMATE, not a DS equation: the highest overload current (i_fault_hi_a or the highest fast trip) in the supply lead rings into the smallest
    board capacitor while the supply still holds its far end, V = VBUS + I (L / C)^1/2 without damping (its ESR only lowers it), or the peak after the
    cable-short cut-off (fault_far), whichever is higher; plus the other channels turning off (others_off_rise). The circuit is linear: the two add."""
    lim = limit(HERE, "BUS-IN-PEAK")
    i = max(I_FAULT, I_TRIP[1])
    return wca(lambda: lim - max(bus_overload_peak(i), fault_far_worst()["bus"]) - others_off_rise(), unit="V")
