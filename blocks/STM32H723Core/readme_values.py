"""Numbers README.in.md and ANALYSIS.in.md quote beyond the limits, margins and [design] values (python -m eda.readme). Every one is
computed by this block's analysis.py; units are in the names (none: SI)."""

import math

# (closed form, analysis result, relative tolerance): eda.readme stops when they drift apart
HAND_CHECKS = (("h_tj", "tj_hi", 1e-6),)


def values(A, results):
    D, mcu, v = A.D, A.mcu, A.V3V3.max
    i105 = mcu.param("idd_run_flash_cacheon_pen_vos1_300mhz_max_tj105").max
    p105 = A.p_chip(v) - v * (A.I_RUN - i105)  # the same heat, with the run current of a junction at or below 105 degC
    lo, hi = A.cap_factors(A.SEL_VREF)
    r = A.r_factor()
    r_edge = D["r_drv_max_ohm"] + D["r_spi_ohm"] * r.max
    x = A.xtal
    theta_jb = mcu.param("theta_jb_lqfp144").max
    return {
        "v_lo": A.V3V3.min, "v_hi": v, "i_run_ma": A.I_RUN * 1e3, "i_run105_ma": i105 * 1e3, "i_usb_ma": A.I_USB * 1e3, "i_ref_ma": A.I_REF * 1e3,
        "i_ports_ma": A.i_ports(v) * 1e3, "i_total_ma": A.i_supply(v) * 1e3, "i_vdd_ma": A.i_vdd(v) * 1e3, "n_vdd": A.N_VDD,
        "p_hi": A.p_chip(v), "p105": p105, "theta_jb": theta_jb, "tj_hi": A.tj(v, D["ta_max_c"]),
        "h_tj": D["ta_max_c"] + theta_jb * A.p_chip(v), "v_drop": A.V_DROP, "v_ref_min": A.V_REF_MIN,
        **{f"theta_at_{t}": math.floor((D["ta_max_c"] - t) / p105) for t in (40, 50, 60)},  # a limit: rounded down
        "theta_50": (D["ta_max_c"] - 50) / p105,
        "k_lo": lo, "k_hi": hi, "r_k_lo": r.min, "r_k_hi": r.max, "c_bus_pf": A.C_BUS * 1e12, "c_pin_pf": A.C_PIN * 1e12, "r_edge": r_edge,
        "t_edge_ns": math.log(9.0) * r_edge * A.C_BUS * 1e9, "t_half_ns": 0.5e9 / D["spi_hz"],
        "esr": x.param("esr").max, "f_xtal": x.param("f_nom").typ, "c0_pf": x.param("c0").max * 1e12, "cx_hi_pf": A.cx_max() * 1e12, "cl_hi_pf": A.cl_xtal(D["cx_stray_max_f"]) * 1e12,
        "ilkg_ua": mcu.param("io_ilkg_vpp_vdd").max * 1e6,
    }
