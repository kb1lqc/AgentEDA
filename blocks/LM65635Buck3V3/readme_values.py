"""Numbers README.in.md and ANALYSIS.in.md quote beyond the limits, margins and [design] values (python -m eda.readme). Every one is
computed by this block's analysis.py; units are in the names (none: SI)."""

import math
from itertools import product

# (closed form, analysis result, relative tolerance): eda.readme stops when they drift apart
# h_dip_us leaves out a term of relative size ln(V_step / V_room) / 18, about 2 % here.
HAND_CHECKS = (("h_dip_us", "t_dip_us", 0.03), ("h_peak", "i_pk", 1e-6), ("ci_half", "ci_worst", 1e-6))


def values(A, results):
    D, reg = A.D, A.reg
    ends = {k: (p.min, p.max) for k, p in A.STEP.items()}
    corners = [dict(zip(ends, v)) for v in product(*ends.values())]
    s = max(corners, key=lambda x: A.deviation(D["istep_max_a"], **x))  # worst corner of the large step
    di = A.i_ripple(s["vin"], s["vout"], s["l"], s["f"])
    rel = max(corners, key=lambda x: A.dv_release(D["istep_max_a"], A.i_ripple(x["vin"], x["vout"], x["l"], x["f"]), x["l"], x["vout"], x["c"]))
    rel_di = A.i_ripple(rel["vin"], rel["vout"], rel["l"], rel["f"])
    g = max(corners, key=lambda x: A.pg_time(**x))
    vr = A.v_ripple(A.i_ripple(g["vin"], g["vout"], g["l"], g["f"]), g["f"], g["c"])
    dip = A.dv_loop(D["istep_max_a"], g["f"], g["c"])
    v_pg = reg.param("vpg_uvp_f_full").max * D["vout_nom_v"]
    room = g["vout"] - vr / 2 - v_pg
    tau = 1 / (2 * math.pi * D["fc_frac"] * g["f"])
    di_hi = max(A.i_ripple(x["vin"], x["vout"], x["l"], x["f"]) for x in corners)
    t = lambda f, row, *a: f(A.v_trip(getattr(reg.param(row), f.__name__), x, y, i) for x, y, i in
                             product((A.RF.min, A.RF.max), (A.RF.min, A.RF.max), (A.I_LEAK.min, A.I_LEAK.max)))
    c, (k_lo, k_hi) = A.cout(), A.c_factors(A.SEL_OUT)
    p, ta = A.p_loss(), D["ta_max_c"]
    vi, fi, vo = D["vin_lo_v"], A.FSW.min, A.VOUT.max  # CIN-RIPPLE's worst corner: the hand check below stops a move
    en = lambda vin: vin * D["r_enb_ohm"] / (D["r_enb_ohm"] + D["r_ent_ohm"])
    return {
        "v_dev_pct": results["VOUT-STEP-CORE"]["limit_si"] * 100, "v_dev_max_pct": results["VOUT-STEP-MAX"]["limit_si"] * 100,
        "steady_pct": (results["VOUT-STEADY"]["limit_si"] - results["VOUT-STEADY"]["margin"].min) * 100,
        "core_pct": (results["VOUT-STEP-CORE"]["limit_si"] - results["VOUT-STEP-CORE"]["margin"].min) * 100,
        "max_pct": (results["VOUT-STEP-MAX"]["limit_si"] - results["VOUT-STEP-MAX"]["margin"].min) * 100,
        "rise_lo": t(min, "ven_th_r_full"), "rise_hi": t(max, "ven_th_r_full"), "fall_lo": t(min, "ven_th_f_full"), "fall_hi": t(max, "ven_th_f_full"),
        "ven_r_hi": reg.param("ven_th_r_full").max, "i_en_na": A.I_LEAK.max * 1e9, "r_k_lo": A.RF.min, "r_k_hi": A.RF.max,
        "acc_edge": (A.VOUT.max / D["vout_nom_v"] - 1 + results["VOUT-STEP-CORE"]["margin"].min) * 100,
        "acc_pct": (A.VOUT.max / D["vout_nom_v"] - 1) * 100, "acc_row_pct": (reg.param("vout_3_3v_full").max / D["vout_nom_v"] - 1) * 100,
        "en_hi": en(D["vin_hi_v"]), "en_pk": en(D["vin_pk_v"]),
        "c_raw_uf": A.SEL_OUT.capacitance_at(A.VOUT.max).typ * 1e6, "c_start_uf": A.SEL_OUT.capacitance_at(0, ac=0.5).typ * 1e6,
        "c_one_uf": c.typ / D["n_cout"] * 1e6, "c_typ_uf": c.typ * 1e6, "c_lo_uf": c.min * 1e6, "k_lo": k_lo,
        "s_vin": s["vin"], "s_vout": s["vout"], "s_l_uh": s["l"] * 1e6, "s_f_khz": s["f"] * 1e-3, "s_di": di,
        "s_rip_mv": A.v_ripple(di, s["f"], s["c"]) * 1e3, "s_dip_mv": A.dv_loop(D["istep_max_a"], s["f"], s["c"]) * 1e3,
        "rel_l_uh": rel["l"] * 1e6, "rel_di": rel_di, "rel_vout": rel["vout"], "rel_mv": A.dv_release(D["istep_max_a"], rel_di, rel["l"], rel["vout"], rel["c"]) * 1e3,
        "s_dev_mv": A.deviation(D["istep_max_a"], **s) * 1e3,
        "spread_pct": A.SPREAD * 100, "sweep_pct": reg.param("dfss1_lf_25c").typ * 100, "hop_pct": reg.param("dfss_hf_25c").typ * 100, "fm_lo_khz": reg.param("fm1_lf_full").min * 1e-3, "fm_hi_khz": reg.param("fm1_lf_full").max * 1e-3,
        "duty_lo_pct": D["vout_nom_v"] / D["vin_hi_v"] * 100, "duty_hi_pct": D["vout_nom_v"] / D["vin_lo_v"] * 100,
        "pg_ov_lo": reg.param("vpg_ovp_r_full").min * D["vout_nom_v"], "sw_neg": reg.param("abs_sw_10ns").min,
        "i_step_lo": D["iout_max_a"] - D["istep_max_a"], "v_pg": v_pg, "g_vout": g["vout"], "g_rip_mv": vr / 2 * 1e3, "room_mv": room * 1e3, "tau_us": tau * 1e6,
        "t_dip_us": A.pg_time(**g) * 1e6, "h_dip_us": 2 * tau * math.sqrt(2 * math.log(dip / room)) * 1e6,
        "di_hi": di_hi, "i_pk": max(A.i_peak(x["vin"], x["vout"], x["l"], x["f"]) for x in corners), "h_peak": D["iout_max_a"] + di_hi / 2,
        "ilim_hi": reg.param("ihs_lim_full").max,
        "p_loss": p, "theta_jb": reg.param("rth_jb").typ, "tj_hi": A.tj(ta),
        **{f"theta_at_{a}": math.floor((ta - a) / p) for a in (40, 50, 60)}, "theta_50": (ta - 50) / p,  # a limit: rounded down
        "ci_one_uf": A.cin_one(vi)[1] * 1e6, "ci_hi_uf": A.cin_one(D["vin_hi_v"])[1] * 1e6, "ci_min_uf": A.cin_one(D["vin_hi_v"])[0] * 1e6, "ci_k": A.cin_one(vi)[0] / A.cin_one(vi)[1],
        "ci_h_mm": A.CAP_IN.param("height").max * 1e3,
        "ci_lo_uf": A.cin(vi) * 1e6, "ci_f_khz": fi * 1e-3, "ci_d": vo / vi, "ci_half": A.v_ripple_in(vi, vo, fi, A.cin(vi)) / 2,
        "ci_worst": results["CIN-RIPPLE"]["limit_si"] - results["CIN-RIPPLE"]["margin"].min, "ci_rms": A.i_cin(), "ci_rise": A.cin_rise(), "ci_share": A.cin_share_max(), "ci_rms_one": A.i_cin() * A.cin_share_max(),
        "chf_hi_nf": A.cinhf_one(D["vin_hi_v"])[0] * 1e9, "chf_lo_nf": A.cinhf_one(vi)[0] * 1e9,
        "ci_side_uf": (A.cin_one(D["vin_hi_v"])[0] + A.cinhf_one(D["vin_hi_v"])[0]) * 1e6,
        "i_in": A.VOUT.max * D["iout_max_a"] / D["eff_min"] / D["vin_lo_v"], "vout_hi": A.VOUT.max,
        "theta_jb_max": (results["TJ-MAX"]["limit_si"] - ta) / p, "ten_ms": reg.param("ten_high_25c").typ * 1e3,
        "tpg_lo_ms": reg.param("tpg_deglitch_r_full").min * 1e3, "tpg_hi_ms": reg.param("tpg_deglitch_r_full").max * 1e3,
        "fc_khz": D["fc_frac"] * s["f"] * 1e-3, "fc_min_khz": D["fc_frac"] * s["f"] * 1e-3 * A.dv_loop(D["istep_max_a"], s["f"], s["c"])
        / (A.dv_loop(D["istep_max_a"], s["f"], s["c"]) + results["VOUT-STEP-MAX"]["margin"].min * D["vout_nom_v"]),
        "tss_lo_ms": reg.param("tss_full").min * 1e3, "tss_hi_ms": reg.param("tss_full").max * 1e3, "thic_ms": reg.param("thic_25c").typ * 1e3,
    }
