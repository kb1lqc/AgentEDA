"""TPS48000HighSideSwitch worst-case analysis: one function per requirement (requirements.toml), each returning its
margin as a Param from eda.wca (min = worst margin, >= 0 passes).

Ported from AgentEDA-Blocks main 4cc8c4f (blocks/TPS48000HighSideSwitch/analysis.py and equations.py), in plain Python
(numpy replaced by the few interpolations and sums it did). Every datasheet number is read from the library through
eda.part; every other number is in topology.toml [design] with its basis. The E96 divider search of the old analysis
is not ported: the ladder is a design value, and the requirements check it.

ESTIMATES (labelled in requirements.toml): shunt self-heating (theta from the WSK2512-LOW derating curve), FET Rds(on)
below VGS 10 V and its temperature curve (typical rows), the ZthJC and SOA curves (typical rows), TPS48000 rth_ja.
"""

import bisect
import functools
import itertools
import math
from pathlib import Path

from eda.param import Param
from eda.part import load, read_toml
from eda.report import limit
from eda.wca import wca

HERE = Path(__file__).parent
D = read_toml(HERE / "topology.toml")["design"]

tps = load("TPS48000QDGXQ1")
fet = load("ISC035N10NM5LF2")
shl = load("WSK2512-LOW")
erj = load("ERJ-3EKF")
gcm = load("GCM188")
gcb = load("GCM21B")

I_DES, I_FAULT = D["i_design_a"], D["i_fault_a"]
TA = Param(min=D["ta_min_c"], max=D["ta_max_c"], unit="degC")
TA_MAX = TA.max
VBUS = Param(min=D["vbus_lo_v"], max=D["vbus_hi_v"], unit="V")
V3V3 = Param(min=D["v3v3_nom_v"] * (1 - D["v3v3_tol"]), typ=D["v3v3_nom_v"], max=D["v3v3_nom_v"] * (1 + D["v3v3_tol"]),
             unit="V")
R_DIV = (D["r_top_ohm"], D["r_mid_ohm"], D["r_bot_ohm"])


# ---------------------------------------------------------------- resistors and capacitors

def r_erj(r0, tol, tcr, t_c):
    """ERJ-3EKF resistance: tolerance with no temperature term, TCR referenced to 25 degC (the TCR test start)."""
    return erj.calc.resistance_worst(r0, tol, 0.0, t_c, t_c) * (1.0 + tcr * (t_c - 25.0))


ERJ_TOL, ERJ_TCR = erj.param("tol"), erj.param("tcr_10r_1m")
_rf = wca(r_erj, r0=1.0, tol=ERJ_TOL, tcr=ERJ_TCR, t_c=TA)
RF = Param(min=_rf.min, max=_rf.max, unit="1")  # ERJ-3EKF factor over tolerance and TCR, 5 to 40 degC
BOL = erj.param("perf_soldering_heat").max  # +/-1 % solder-heat test limit, in the judged divider windows
RF_BOL = Param(min=RF.min - BOL, max=RF.max + BOL, unit="1")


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
SEL_CT = gcm.select(D["ctmr_f"], D["c_small_rated_v"], D["c_small_dielectric"], D["c_small_tolerance"])
SEL_BST = gcb.select(D["cbst_f"], D["cbst_rated_v"], D["cbst_dielectric"], D["cbst_tolerance"])
SEL_BYP = gcm.select(D["cbyp_f"], D["cbyp_rated_v"], "X7R")
C1_LO, C1_HI = cap_factors(SEL_C1)
CT_LO, CT_HI = cap_factors(SEL_CT)
CB_LO, CB_HI = cap_factors(SEL_BST)


# ---------------------------------------------------------------- shunt (ESTIMATE: self-heating)

R0, T_REF = D["rshunt_ohm"], D["t_ref_c"]
TOL_SH, TCR_SH = shl.tolerance(D["rshunt_tol"]), shl.tcr(R0)
BOLP, BOLO = shl.param("perf_solder_heat").max, shl.param("perf_offset_ohm").max  # solder-heat test limit
RATED_KW = shl.inputs("rated_power")
THETA = (RATED_KW["zero_c"] - RATED_KW["knee_c"]) / RATED_KW["p70"]  # K/W, ESTIMATE from the derating curve
RATED_SH = shl.calc.rated_power(ta_c=TA_MAX, **RATED_KW) * D["derate"]


def r_hi(t):
    """Highest shunt resistance at element temperature t: tolerance, TCR sign that raises R, solder-heat shift."""
    sign = 1.0 if t >= T_REF else -1.0
    return shl.calc.resistance_worst(R0, TOL_SH.max, sign * TCR_SH.max, t, T_REF) + R0 * BOLP + BOLO


def r_lo(t):
    """Lowest shunt resistance at element temperature t."""
    sign = 1.0 if t >= T_REF else -1.0
    return shl.calc.resistance_worst(R0, TOL_SH.min, sign * TCR_SH.min, t, T_REF) - R0 * BOLP - BOLO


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


def trip_i(v, ta, r_of_t):
    """Current at which I R(element) reaches the threshold v, with the element self-heated by that current."""
    i = v / r_of_t(ta)
    for _ in range(400):
        i_new = v / r_of_t(sh_elem(i, ta, r_of_t))
        if abs(i_new - i) < 1e-12:
            break
        i = i_new
    return i


VSCP = tps.param("v_scp_r10k5") if D["riscp_ohm"] == 10500.0 else None
assert VSCP is not None, "riscp_ohm has no bounded V(SCP) row in this port (10.5 kohm: v_scp_r10k5)"
# V(SCP) moves with RISCP by eq. 5 (vscp_from_riscp): the RISCP error widens each side of the row
VSCP_MIN = VSCP.min + tps.calc.vscp_from_riscp(D["riscp_ohm"] * RF.min) - tps.calc.vscp_from_riscp(D["riscp_ohm"])
VSCP_MAX = VSCP.max + tps.calc.vscp_from_riscp(D["riscp_ohm"] * RF.max) - tps.calc.vscp_from_riscp(D["riscp_ohm"])
TA_GRID = [TA.min + (TA.max - TA.min) * k / 14 for k in range(15)]


@functools.cache
def trip_max():
    """Highest non-tripping current: V(SCP) max over the lowest R, self-heated, worst ambient."""
    return max(trip_i(VSCP_MAX, ta, r_lo) for ta in TA_GRID)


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
def tj_nt():
    """FET Tj at the highest non-tripping current, 40 degC: the start of the fault."""
    return tj_steady(trip_max(), TA_MAX)


# ---------------------------------------------------------------- turn-on (ESTIMATE: Zth and SOA curves)

VBST_ON, VBST_OFF = tps.param("v_bst_src_on"), tps.param("v_bst_src_off")


def slew_rate(vbst, c1, r1):
    """Gate ramp dV/dt of BUS_OUT: DS eq. 3 solved for IINRUSH / CLOAD, 0.63 V(BST-SRC) / (R1 C1)."""
    return 0.63 * vbst / (r1 * c1)


SLEW = {"slow": slew_rate(VBST_ON.min, D["c1_f"] * C1_HI, D["r1_ohm"] * RF.max),
        "fast": slew_rate(VBST_OFF.max, D["c1_f"] * C1_LO, D["r1_ohm"] * RF.min)}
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


def soa_limit(vds, tp):
    """ID limit on the TC 125 degC SOA at VDS for pulse width tp: log-log in VDS per line, then log-log in tp between
    the lines that cover VDS; None when no line applies (more than a decade past the longest covering line)."""
    avail = [(w, _loglog(SOA125[lab], vds)) for w, lab, _ in SOA_LAY125
             if w != math.inf and SOA125[lab][0][0] <= vds <= SOA125[lab][-1][0]]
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
    """The judged cases: both loads, both ramp corners, bus 12 and 40 V."""
    return {(load, s, vb): turn_on(vb, SLEW[s], load) for load, s in CASES for vb in (VBUS.min, VBUS.max)}


@functools.cache
def largest_pass():
    """Largest grid bus voltage (12 V + 0.5 V steps, to 80 V) up to which every grid point passes, worst over the four
    load and ramp cases. Each sweep stops at its first failure: only the passing run from 12 V counts."""
    out = []
    for load, s in CASES:
        last = None
        for k in range(int((80.0 - VBUS.min) / 0.5) + 1):
            vb = VBUS.min + 0.5 * k
            if not case_ok(turn_on(vb, SLEW[s], load)):
                break
            last = vb
        out.append(last)
    return None if None in out else min(out)


# ---------------------------------------------------------------- fault

ITMR, VTMR = tps.param("i_tmr_src_cb"), tps.param("v_tmr_sc")


def tsc_ext(c, r, i, v):
    """Latch-off delay, DS eq. 8 with the TMR threshold V(TMR_SC) as a variable instead of the printed 1.1 V."""
    return c * r * math.log(1.0 / (1.0 - v / (r * i)))


T_FAULT = max(tsc_ext(D["ctmr_f"] * fc, D["rtmr_ohm"] * fr, i, VTMR.max)
              for fc in (CT_LO, CT_HI) for fr in (RF.min, RF.max) for i in (ITMR.min, ITMR.max)) \
    + tps.param("t_sc_hard").max  # longest time at the fault current: timer, then comparator to PD
Z_FAULT = zth(T_FAULT)


def tj_fault_end(i, tj0):
    """Tj at the end of the fault: Tj = Tj0 + i^2 Z Rds8(Tj), damped fixed point; FET fully enhanced (ESTIMATE)."""
    t = tj0
    for _ in range(3000):
        tn = tj0 + i * i * Z_FAULT * rds8(t)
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


# ---------------------------------------------------------------- requirements

def req_uvlo_rise():
    lim = limit(HERE, "UVLO-RISE")
    return wca(lambda vth, f1, f2, f3, iu, io: lim - trip_vin(vth, 0, *_ladder(f1, f2, f3), iu, io), unit="V",
               vth=tps.param("v_uvlor"), f1=RF_BOL, f2=RF_BOL, f3=RF_BOL, **LEAK)


def req_ov_rise():
    lim = limit(HERE, "OV-RISE")
    return wca(lambda vth, f1, f2, f3, iu, io: trip_vin(vth, 1, *_ladder(f1, f2, f3), iu, io) - lim, unit="V",
               vth=tps.param("v_ovr"), f1=RF_BOL, f2=RF_BOL, f3=RF_BOL, **LEAK)


def _i_div(tol, tcr, ta):
    return D["vbus_bench_v"] / (sum(R_DIV) * r_erj(1.0, tol, tcr, ta))


def req_div_i_max():
    lim = limit(HERE, "DIV-I-MAX")
    return wca(lambda tol, tcr, ta: lim - _i_div(tol, tcr, ta), unit="A", tol=ERJ_TOL, tcr=ERJ_TCR, ta=TA)


def req_div_i_min():
    lim = limit(HERE, "DIV-I-MIN")
    return wca(lambda tol, tcr, ta: _i_div(tol, tcr, ta) - lim, unit="A", tol=ERJ_TOL, tcr=ERJ_TCR, ta=TA)


def req_en_pin_40v():
    lim = limit(HERE, "EN-PIN-40V")
    return wca(lambda f1, f2, f3, iu, io: lim - nodes(VBUS.max, *_ladder(f1, f2, f3), iu, io)[0], unit="V",
               f1=RF, f2=RF, f3=RF, **LEAK)


def req_ov_pin_40v():
    lim = limit(HERE, "OV-PIN-40V")
    return wca(lambda f1, f2, f3, iu, io: lim - nodes(VBUS.max, *_ladder(f1, f2, f3), iu, io)[1], unit="V",
               f1=RF, f2=RF, f3=RF, **LEAK)


def req_sc_trip_min():
    lim = limit(HERE, "SC-TRIP-MIN")
    vscp = Param(min=VSCP_MIN, max=VSCP_MAX, unit="V", ref=VSCP.ref, review=VSCP.review)
    return wca(lambda vscp: min(trip_i(vscp, ta, r_hi) for ta in TA_GRID) - lim, unit="A", vscp=vscp)


def req_soft_shunt_p():
    i = trip_max()
    return wca(lambda: RATED_SH - shl.calc.dissipation(i, r_hi(sh_elem(i, TA_MAX))), unit="W")


def req_soft_fet_tj():
    lim = limit(HERE, "SOFT-FET-TJ")
    return wca(lambda: lim - tj_nt(), unit="degC")


def req_fet_tj():
    lim = limit(HERE, "FET-TJ")
    return wca(lambda ta: lim - tj_steady(I_DES, ta), unit="degC", ta=TA)


def req_shunt_p():
    return wca(lambda ta: RATED_SH - shl.calc.dissipation(I_DES, r_hi(sh_elem(I_DES, ta))), unit="W", ta=TA)


def req_shunt_elem_t():
    lim = limit(HERE, "SHUNT-ELEM-T")
    return wca(lambda ta: lim - sh_elem(I_DES, ta), unit="degC", ta=TA)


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


def req_turnon_vmax():
    lim, v = limit(HERE, "TURNON-VMAX"), largest_pass()
    return wca(lambda: -math.inf if v is None else v - lim, unit="V")


def req_fault_tj():
    lim = limit(HERE, "FAULT-TJ")
    return wca(lambda: lim - tj_fault_end(I_FAULT, tj_nt()), unit="degC")


def req_fault_i_limit():
    lim = limit(HERE, "FAULT-I-LIMIT")
    lo, hi = 0.0, 5000.0  # bisection on the fault current that ends at TJMAX
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if tj_fault_end(mid, tj_nt()) <= TJMAX else (lo, mid)
    return wca(lambda: lo - lim, unit="A")


def req_fault_id_pulse():
    lim = limit(HERE, "FAULT-ID-PULSE")
    return wca(lambda: lim - I_FAULT, unit="A")


def req_fault_cs():
    lim = limit(HERE, "FAULT-CS")
    return wca(lambda: lim - I_FAULT * r_hi(TA_MAX), unit="V")  # no self-heating in the fault: R_hi at 40 degC


def req_avalanche_e():
    lim = limit(HERE, "AVALANCHE-E")
    ls = [x * 1e-6 for x in D["l_lead_uh"]]
    return wca(lambda l, i, vb: lim - e_aval(l, i, vb), unit="J", l=Param(min=min(ls), max=max(ls), unit="H"),
               i=Param(min=trip_max(), max=I_FAULT, unit="A"), vb=Param(min=D["vbus_bench_v"], max=VBUS.max, unit="V"))


def req_avalanche_clamp():
    lim = limit(HERE, "AVALANCHE-CLAMP")
    vbr = fet.param("vbr_dss")
    clamp = Param(min=vbr.min, max=math.inf, unit="V", ref=vbr.ref, review=vbr.review)  # no max printed
    return wca(lambda clamp: lim - clamp, unit="V", clamp=clamp)


def req_cbst_min():
    lim = limit(HERE, "CBST-MIN")
    need = tps.calc.cbst_min(fet.param("qg").max, D["dv_bst_v"], D["c1_f"] * C1_HI)  # DS eq. 4, C1 at its max
    return wca(lambda: lim * CB_LO - need, unit="F")


def req_gate_overlap():
    lim = limit(HERE, "GATE-OVERLAP")
    return wca(lambda good, on: lim - (good - on), unit="V", good=tps.param("v_g_good"), on=VBST_ON)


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
    pin40 = [nodes(VBUS.max, *_ladder(*f), su * I_EN, so * I_OV)
             for f in itertools.product((RF.min, RF.max), repeat=3) for su in (-1, 1) for so in (-1, 1)]
    en40 = (min(p[0] for p in pin40), max(p[0] for p in pin40))
    ov40 = (min(p[1] for p in pin40), max(p[1] for p in pin40))
    rtop = [(VBUS.max - nodes(VBUS.max, *_ladder(*f), su * I_EN, so * I_OV)[0], R_DIV[0] * f[0])
            for f in itertools.product((RF.min, RF.max), repeat=3) for su in (-1, 1) for so in (-1, 1)]
    vs_lo = min(10.8, VBUS.min)  # 10.8 V: the minimum bus in normal use (UVLO-RISE)
    t = tps.param
    return [
        ("BUS_IN at VS, rec", vs_lo, VBUS.max, t("rec_vs")),
        ("BUS_IN at VS, abs", vs_lo, VBUS.max, t("abs_input_vs_pos")),
        ("VS, CS+, CS- to GND, abs", vs_lo, VBUS.max, t("abs_vs_cs_gnd")),
        ("SRC to GND, abs", 0.0, VBUS.max, t("abs_src_gnd")),
        ("CS+ to CS-, normal", 0.0, v_sh, t("abs_cs_pair")),
        ("CS+ to CS-, fault", -I_FAULT * r_hi(TA_MAX), I_FAULT * r_hi(TA_MAX), t("abs_cs_pair")),
        ("EN/UVLO at 40 V, rec", *en40, t("rec_en_inp_cs_sel")),
        ("EN/UVLO at 40 V, abs", *en40, t("abs_input_vs_pos")),
        ("OV at 40 V, abs", *ov40, t("abs_input_vs_pos")),
        ("EN (INP) logic high, rec", 0.0, v3, t("rec_en_inp_cs_sel")),
        ("FAULT_N / PGOOD_N at V3V3 max, rec", 0.0, v3, t("rec_flt")),
        ("FAULT_N / PGOOD_N at V3V3 max, abs", 0.0, v3, t("abs_flt_gnd")),
        ("FLT sink current", 0.0, max(i_fpu, i_ppu), t("abs_i_flt_sink")),
        ("ISCP pin", 0.0, t("i_iscp").max * D["riscp_ohm"] * RF.max, t("abs_iscp_tmr_scp_test")),
        ("TMR pin", 0.0, VTMR.max, t("abs_iscp_tmr_scp_test")),
        ("V(BST-SRC) and gate to SRC", 0.0, vbst_max, t("abs_gate_bst_src")),
        ("FET VGS", 0.0, vbst_max, fet.param("vgs")),
        ("BST, PU, PD to GND", 0.0, VBUS.max + vbst_max, t("abs_gate_out_gnd")),
        ("FET VDS static", 0.0, VBUS.max, fet.param("vds_rating")),
        ("TA ambient (grade 1)", TA.min, TA.max, t("ta_grade_1")),
        ("FET drain current, continuous", 0.0, I_DES, fet.param("id_pcb")),
        ("FET drain current, fault", 0.0, I_FAULT, fet.param("id_pulse")),
        ("C1 gate to GND", 0.0, VBUS.max + VBST_OFF.max, SEL_C1.part.param("rated_v")),
        ("CBST, BST to SRC", 0.0, vbst_max, SEL_BST.part.param("rated_v")),
        ("VS and SRC bypass", 0.0, VBUS.max, SEL_BYP.part.param("rated_v")),
        ("ERJ-3EKF R_top voltage at 40 V", 0.0, max(v for v, _ in rtop), erj.param("v_limit")),
        ("ERJ-3EKF R_top power at 40 V", 0.0, max(v * v / r for v, r in rtop), erj.param("p70")),
        ("Shunt sense voltage vs (P x R)^1/2, lowest R", 0.0, v_sh,
         Param(max=shl.calc.max_working_voltage(RATED_SH, r_lo(TA_MAX)), unit="V")),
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
