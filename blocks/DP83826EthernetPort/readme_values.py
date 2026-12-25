"""Numbers README.in.md and ANALYSIS.in.md quote beyond the limits, margins and [design] values (python -m eda.readme). Every one is
computed by this block's analysis.py; units are in the names (none: SI)."""

# (closed form, analysis result, relative tolerance): eda.readme stops when they drift apart
HAND_CHECKS = (("h_tj", "tj_hi", 1e-6), ("h_strap", "strap_hi", 1e-6), ("h_ch", "v_ch", 0.01))


def values(A, results):
    D, phy, mcu, osc, v = A.D, A.phy.param, A.mcu.param, A.osc.param, A.V3V3.max
    r, ra = A.r_factor(A.erj), A.r_factor(A.era)
    v_ch, i_led, leak = A.v_chassis(), A.i_led(v, r.min), phy("iil_105c").max
    r_hi, rpd = D["r_strap_ohm"] * r.max, phy("rpd")
    p = v * (A.I_PHY + 2 * i_led)
    n = 40
    c_avg = sum(A.c_chassis(v_ch * (k + 0.5) / n) for k in range(n)) / n
    tx = [mcu(k) for k in ("td_txen_full", "td_txd_full")]
    return {
        "v_lo": A.V3V3.min, "v_hi": v, "i_total_ma": A.i_block(v, r.min) * 1e3, "tj_hi": A.tj(v, r.min, D["ta_max_c"]),
        "h_tj": D["ta_max_c"] + phy("rthetajb").typ * p, "p_w": p, "theta": phy("rthetajb").typ, "i_phy_ma": A.I_PHY * 1e3,
        "i_osc_ma": osc("idd").max * 1e3, "i_led_ma": i_led * 1e3, "i_pull_ma": A.i_pullups(v, r.min) * 1e3, "r_led_lo": D["r_led_ohm"] * r.min,
        "ppm": A.PPM * 1e6, "stab": osc("f_stab").max * 1e6, "aging": osc("aging").max * 1e6, "t_clk_ns": A.T_CLK * 1e9,
        "tx_max": max(t.max for t in tx) * 1e9, "tx_min": min(t.min for t in tx) * 1e9,
        "rx_max": phy("t_rmii_follower_delay").max * 1e9, "rx_min": phy("t_rmii_follower_delay").min * 1e9,
        "mdc_half": D["mdc_duty_min"] * D["t_mdc_s"] * 1e9, "mdio_max": mcu("td_mdio_full_x2").max * 1e9, "mdio_min": mcu("td_mdio_full_x2").min * 1e9,
        "rd_min": phy("t_smi_mdio_delay").min * 1e9, "rd_max": phy("t_smi_mdio_delay").max * 1e9,
        "cin_phy": phy("cin_xi").typ * 1e12, "cin_mcu": mcu("io_cio").typ * 1e12,
        "r_hi": r_hi, "rpd_lo": rpd.min, "rpd_hi": rpd.max, "i_phy_ua": leak * 1e6, "i_mcu_ua": mcu("io_ilkg_ft_u_in_range").max * 1e6,
        "h_strap": (A.V3V3.min / r_hi - leak) / (1 / r_hi + 1 / rpd.min), "strap_hi": results["STRAP-HIGH"]["margin"].min + results["STRAP-HIGH"]["limit_si"],
        "rbias_pct": 100 * max(ra.max - 1, 1 - ra.min), "erj_pct": 100 * max(r.max - 1, 1 - r.min),
        "t_ramp_lo_ms": phy("t_pwrup_vddio_ramp").min * 1e3, "t_ramp_hi_ms": phy("t_pwrup_vddio_ramp").max * 1e3,
        "v_pedestal": phy("t_pwrup_pedestal").max, "t_pwr_ms": phy("t_pwrup_smi_ready").max * 1e3, "t_osc_ms": osc("t_start").max * 1e3,
        "t_rst_us": phy("t_reset_pulse").min * 1e6, "t_smi_ms": phy("t_reset_smi_ready").max * 1e3,
        "mdc_mhz": 1e-6 / D["t_mdc_s"], "t_flp_s": phy("t_reset_flp").typ, "v_iso": A.jack.param("v_iso").typ,
        "v_ch": v_ch, "c_avg_nf": c_avg * 1e9, "h_ch": D["c_esd_f"] * D["v_esd_v"] / (c_avg + D["c_esd_f"]),
    }
