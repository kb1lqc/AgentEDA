"""Numbers README.in.md quotes beyond the limits, margins and [design] values (python -m eda.readme). Every one is
computed by this block's analysis.py or a part's calc.py; units are in the names (none: SI)."""

import itertools
import math

# (closed form, analysis result, relative tolerance): eda.readme stops when they drift apart
HAND_CHECKS = (("h_i_far", "cab0_i", 0.03), ("h_tj_far", "m_tj_far", 0.01), ("h_err_i", "err_i", 0.01), ("h_err_v", "err_v", 0.01),
               ("h_uv_on", "uv_on_hi", 1e-6), ("h_ov_hi", "ov_off_hi", 1e-6), ("h_ov_lo", "ov_off_lo", 1e-6),
               ("h_ov_rel", "ov_release_lo", 1e-6), ("h_leak_ua", "leak_ua", 0.01),
               ("h_inp_off", "inp_off", 1e-6))


def values(A, results):
    D, tps, ina = A.D, A.tps, A.ina

    def trips(row, k):
        """Every corner of the bus voltage at a divider threshold row (k: 0 EN/UVLO, 1 OV)."""
        p, f = tps.param(row), (A.RF_AGED.min, A.RF_AGED.max)
        return [A.trip_vin(vth, k, *A._ladder(*fs), iu, io) for vth in (p.min, p.max)
                for fs in itertools.product(f, repeat=3) for iu in (-A.I_EN, A.I_EN) for io in (-A.I_OV, A.I_OV)]

    def leak_max():
        """Largest leakage current (A) into the OV node that keeps OV-RELEASE (more pulls the release below the bus)."""
        lo, hi, p, fs = 0.0, 1e-4, tps.param("v_ovf"), (A.RF_AGED.min, A.RF_AGED.max)
        for _ in range(30):
            m = (lo + hi) / 2
            v = min(A.trip_vin(p.min, 1, *A._ladder(*f), iu, -A.I_OV - m)
                    for f in itertools.product(fs, repeat=3) for iu in (-A.I_EN, A.I_EN))
            lo, hi = (m, hi) if v >= D["vbus_nom_v"] else (lo, m)
        return lo

    leak, far = leak_max(), A.fault_far_worst()
    sovl = round(D["i_alert_a"] * D["rshunt_ohm"] / 5e-6)  # SOVL LSB 5 uV at ADCRANGE 0 (INA229 DS p.26, Table 7-17)
    err_i, out = A.cur_err(0.0) * 100, {}
    for name, (sh, bus, avg) in A.RATES.items():
        t = [ina.param(f"tct_{k}h_25c").typ for k in (sh, bus)]
        n = 4 ** avg if avg < 4 else 2 ** (avg + 3)
        rate = 1 / (sum(t) * n * (1 + ina.param("fosc_tol_full").max))
        if rate < int(name[1:]):
            raise ValueError(f"{name}: updates at only {rate:.1f} Hz")
        noise = 2 * ina.param("vdiff_adcr0_full").max / 2 ** ina.param(f"enob_adcr0_{t[0] * 1e6:.0f}us_avg{n}").typ / A.R0
        out |= {f"{name}_cfg": f"{0xB << 12 | bus << 9 | sh << 6 | avg:04X}h", f"{name}_sh_us": t[0] * 1e6, f"{name}_bus_us": t[1] * 1e6,
                f"{name}_avg": n, f"{name}_noise_ma": noise * 1e3}
        i = out[f"{name}_err_i"] = err_i + noise / 2 / A.I_DES * 100
        out[f"{name}_err_p"] = ((1 + i / 100) * (1 + A.vbus_err()) - 1) * 100
    uv, k_vb = trips("v_uvlof", 0), 1 + D["r_vb_ohm"] / ina.param("zvbus_25c").typ
    rc = [D["c1_f"] * c * D["r1_ohm"] * r for c, r in ((A.C1_LO, A.RF.min), (A.C1_HI, A.RF.max))]
    return out | math_values(A) | dict(
        vgs_lo=A.VGS_START[0], vgs_hi=A.VGS_START[1], rc_lo_ms=rc[0] * 1e3, rc_hi_ms=rc[1] * 1e3, start_v_max=A.largest_pass(),
        # what the limit registers compare is the uncorrected VBUS register, which reads low by k_vb
        buvl_hex=f"{round(D['v_buvl_v'] / k_vb / A.BUS_LIMIT_LSB):X}h", bovl_hex=f"{round(D['v_bovl_v'] / k_vb / A.BUS_LIMIT_LSB):X}h",
        buvl_lo=A.bus_alert(D["v_buvl_v"])[0], buvl_hi=A.bus_alert(D["v_buvl_v"])[1], bovl_lo=A.bus_alert(D["v_bovl_v"])[0], bovl_hi=A.bus_alert(D["v_bovl_v"])[1],
        # C1 charge, the slowest ramp at the highest bus, then five time constants for the gate to settle; rounded up to 10 ms
        t_on_wait_ms=math.ceil((tps.calc.t_drv_en(D["cbst_f"] * A.CB_HI, tps.param("v_bst_uvlor").max, tps.param("i_bst").min)
                                + A.VBUS.max / A.SLEW["slow"] + 5 * rc[1]) * 100) * 10,
        v_drop_mv=A.v_drop_run() * 1e3, r_sh_mohm=A.R0 * 1e3, i_fs=ina.param("vdiff_adcr0_full").max / A.R0,
        inp_off=tps.param("v_inp_l").min - results["EN-OFF"]["margin"].min,
        uv_on_hi=max(trips("v_uvlor", 0)), ov_off_lo=min(trips("v_ovr", 1)), ov_off_hi=max(trips("v_ovr", 1)),
        ov_release_lo=min(trips("v_ovf", 1)),
        trip_lo=A.I_TRIP[0], trip_hi=A.I_TRIP[1], t_off=A.T_FAULT, alert_lo=A.I_ALERT[0], alert_hi=A.I_ALERT[1],
        t_alert_run_ms=A.T_ALERT_RUN * 1e3, i_far=far["i"],
        tvs_surge=A.tvs.param("ifsm").max,
        uv_off_lo=min(uv), uv_off_hi=max(uv),
        inrush_slow=A.SLEW["slow"] * D["cload_f"], inrush_fast=A.SLEW["fast"] * D["cload_f"],
        t_drv_hi=tps.calc.t_drv_en(D["cbst_f"] * A.CB_HI, tps.param("v_bst_uvlor").max, tps.param("i_bst").min),
        sovl_hex=f"{sovl:X}h", shunt_cal=f"{round(ina.calc.shunt_cal(A.LSB, A.R0, D['adcrange'])):X}h", i_lsb_ua=A.LSB * 1e6,
        spi_us=D["n_ch_bus"] * 2 * 32 / D["spi_hz"] * 1e6,  # every channel's CURRENT and VBUS, each 8 address and 24 data bits (DS p.18, 7.5.1.1)
        t_conv_us=ina.param("tct_0h_25c").typ * 1e6,
        bus_short=far["bus"], inl_i=A.inl_err() * 100, err_i3=A.cur_err(0.0) * 100, err_p3=A._pwr(0.0) * 100, err_p_rev=((1 + A.cur_err(0.0)) * (1 + A.vbus_err()) - 1) * 100,
        t_gate_us=-D["r1_ohm"] * D["c1_f"] * A.RF.min * A.C1_LO * math.log(1 - A.VGS_START[0] / A.VBST_OFF.max) * 1e6,
        l_sup_max_uh=A.supply_lead_max() * 1e6, ft_sup_max=A.supply_lead_max() * 1e6 / D["l_supply_hi_uh"] * 5,
        e_shunt_mj=far["e_shunt"] * 1e3, e_over_mj=A.shunt_pulse()[0] * 1e3, e_pulse_mj=A.shunt_pulse()[1] * 1e3,
        t_alert_max_us=A.alert_time_max() * 1e6, t_alert_plan_us=1.5 * A.T_CONV * 1e6,
        leak_ua=leak * 1e6, leak_mohm=(D["vbus_nom_v"] - tps.param("v_ovf").min) / leak / 1e6,
        t_cs_gap_ns=ina.param("tcs_miso_hiz_na").max * 1e9, err_i_aged=A.cur_err(A.LIFE) * 100,
        err_i=err_i, err_v=A.vbus_err() * 100, k_vb=k_vb,
        solder_pct=A.BOLP * 100, solder_mohm=A.BOLO * 1e3, solder_offset_share=A.BOLO / A.R0 * 100)


def math_values(A):
    """Inputs, steps and hand checks (h_: a closed form, see HAND_CHECKS) that only ANALYSIS.in.md prints."""
    D, tps, ina, fet, tvs = A.D, A.tps, A.ina, A.fet, A.tvs
    p, far, lo, hi = tps.param, A.fault_far_cases(), A.RF_AGED.min, A.RF_AGED.max
    r9, r6, r1 = A.R_DIV

    def uvlo(vth, a, b, ien, iov):  # a: factor on R9, b: on R6 and R1
        return vth + r9 * a * ((vth + iov * r1 * b) / ((r6 + r1) * b) + ien)

    def ov(vth, a, b, ien, iov):  # a: factor on R9 and R6, b: on R1
        return vth * (1 + (r9 + r6) * a / (r1 * b)) + iov * (r9 + r6) * a + ien * r9 * a

    rel = ov(p("v_ovf").min, lo, hi, -A.I_EN, -A.I_OV)
    t_hot, t_max = A.sh_elem(A.I_ALERT[1], A.TA_MAX), A.TA_MAX
    r_cable = D["r_load_lead_ohm"] + A.r_lo(t_max)
    r_loop, l0 = r_cable + A.rds8(125.0), A.L_LOAD[0] * 1e-6
    i_end = A.VBUS.max / r_loop
    isat = fet.param("gfs").min ** 2 / 200 * (A.VBST_ON.min - fet.param("vgs_th").max) ** 2
    l_hot = max(far, key=lambda k: far[k]["tj"])
    p_sat = isat * (A.VBUS.max - isat * r_cable)
    i_over = max(A.I_FAULT, A.I_TRIP[1])
    t6, tc = A.sh_elem(D["i_design_a"], t_max), D["cal_ta_c"] - D["cal_ta_tol_c"]
    k_r = A.R0 * (1 - A.TOL_SH.max) / A.r_lo(A.T_REF)  # the solder shift lowers R but not its temperature term: larger share
    g = A.R0 / A.r_lo(A.T_REF)  # the calibration gain with the lowest shunt
    e = dict(ref=D["cal_ref_pct"] / 100, tcr=A.TCR_SH.max * (t6 - tc) * k_r, gain=A.GS_DRIFT.max * (t_max - tc),
             vos=g * A.VOS.max / A.R0 * (1 / D["cal_i_a"] + 1 / A.I_DES) + A.VOS_DRIFT.max * (t_max - tc) / (A.I_DES * A.R0),
             lsb=g * A.LSB * (1 / D["cal_i_a"] + 1 / A.I_DES), cm=g * A.cm_err(-A.I_DES))
    dt, zv, vlo = t_max - A.T_REF, ina.param("zvbus_25c"), A.VBUS.min
    k_vb = 1 + D["r_vb_ohm"] / zv.typ
    u = dict(gain=ina.param("gberr_25c").max, drift=ina.param("gb_drift_25c").max * dt,
             vos=(ina.param("vos_bus_25c").max + ina.param("vos_bus_drift_full").max * dt) / vlo,
             zin=1 - k_vb * zv.min / (zv.min + D["r_vb_ohm"] * hi), lsb=ina.param("lsb_vbus_25c").typ / vlo, typ=A.vbus_err_typ())
    sh1, bus1, _ = A.RATES["r1000"]
    slow = max(A.RATES.values(), key=lambda r: 2 * A.t_conv(r[0]) + A.t_conv(r[1]))
    out = {f"cab{k}_{n}": v for k, l_uh in enumerate(A.L_LOAD) for n, v in
           (("l", l_uh), ("i", far[l_uh]["i"]), ("t", far[l_uh]["t_on"] * 1e6), ("tj", far[l_uh]["tj"]), ("bus", far[l_uh]["bus"]))}
    out |= {f"ft{ft}_{n}": v * s for ft in (9, 6, 3) for n, v, s in ((n, A.short_cable(ft)[n], 1e3 if n == "pin" else 1) for n in ("i", "tj", "pin"))}
    out |= {f"ei_{k}": v * 100 for k, v in e.items()} | {f"ev_{k}": v * 100 for k, v in u.items()}
    vb = A.VBST_ON.min, A.VBST_OFF.max
    return out | dict(
        r_lo_m=min(map(A.r_lo, A._T_EL)) * 1e3, r_hi_m=max(map(A.r_hi, A._T_EL)) * 1e3, vscp_lo_mv=A.VSCP_MIN * 1e3, vscp_hi_mv=A.VSCP_MAX * 1e3,
        row28_lo_mv=p("v_scp_r28k").min * 1e3, row28_hi_mv=p("v_scp_r28k").max * 1e3, row140_lo_mv=p("v_scp_r140k5").min * 1e3, row140_hi_mv=p("v_scp_r140k5").max * 1e3,
        alert_err=A.ALERT_ERR * 100, sh_tol=A.TOL_SH.max * 100, sh_tcr=A.TCR_SH.max * 1e6, gain_err=A.GSERR.max * 100, theta=A.THETA, t_hot=t_hot, r_hot_m=A.r_hi(t_hot) * 1e3,
        ts_us=A.t_conv(slow[0]) * 1e6, tb_us=A.t_conv(slow[1]) * 1e6, tpd_us=p("t_pd_inp_l").max * 1e6,
        cab_others=D["n_ch_bus"] - 1, i_start=A.I_DES + D["cload_f"] * A.SLEW["fast"],
        r_loop_m=r_loop * 1e3, i_end=i_end, tau_us=l0 / r_loop * 1e6,
        h_i_far=i_end - (i_end - A.I_TRIP[1]) * math.exp(-A.T_FAULT * r_loop / l0), isat=isat, vgs_weak=vb[0], vth_hi=fet.param("vgs_th").max, gfs_lo=fet.param("gfs").min,
        p_sat=p_sat, l_hot=l_hot, t_hot_us=far[l_hot]["t_on"] * 1e6, z_hot=A.zth(far[l_hot]["t_on"]), h_tj_far=A.tj_nt(t_max) + p_sat * A.zth(far[l_hot]["t_on"]), m_tj_far=far[l_hot]["tj"],
        tj0=A.tj_nt(t_max), rds_tj0_m=A.rds8(A.tj_nt(t_max)) * 1e3, rthja=A.RTHJA, rds10_m=A.RDS10 * 1e3, z_over=A.Z_OVER, rds_over_m=A.rds8(A.tj_fault_end(i_over, A.tj_nt(t_max))) * 1e3,
        tj6=A.tj_steady(A.I_DES, t_max), h_bus=A.bus_overload_peak(i_over), h_others=A.others_off_rise(), 
        bus_200=A.VBUS.max + (i_over + A.I_FAULT) * math.sqrt(D["l_supply_hi_uh"] / 160),  # 200 uF less cbus_tol
        cbus_lo_uf=A.C_BUS[0] * 1e6, bare_bus=A.bare_bus_peak(),
        vf=A.vf_hi(A.fault_far_worst()["i"]), i_pin_ma=A.vf_hi(A.fault_far_worst()["i"]) / (D["r_vb_ohm"] * lo) * 1e3, e_tvs_mj=max(0.5 * l_uh * 1e-3 * x["i"] ** 2 for l_uh, x in far.items()),
        i_host_na=A.I_HOST.max * 1e9, i_ina_ua=A.I_INA_IO.max * 1e6, i_off_ua=(2 * A.I_HOST.max + A.I_INA_IO.max) * 1e6,
        i_off2_ua=(A.I_HOST.max + A.I_INA_IO.max) * 1e6, r_pd_hi_k=D["r_en_pd_ohm"] * hi / 1e3, r_al_hi_k=D["r_alert_ohm"] * hi / 1e3,
        h_inp_off=(2 * A.I_HOST.max + A.I_INA_IO.max) * D["r_en_pd_ohm"] * hi + (A.I_HOST.max + A.I_INA_IO.max) * D["r_alert_ohm"] * hi,
        cbyp_typ_nf=A.SEL_BYP.nominal_at(A.VBUS.max).typ * 1e9, cbyp_lo_nf=A.cbyp_biased() * 1e9,
        cbyp_tol=-A.SEL_BYP.part.param("tolerance").min, cbyp_tc=-A.SEL_BYP.part.param("tc").min,
        rf_pct=(hi - 1) * 100, vth_uv=p("v_uvlor").max, vth_ovr_lo=p("v_ovr").min, vth_ovr_hi=p("v_ovr").max, vth_ovf=p("v_ovf").min, ien_na=A.I_EN * 1e9, iov_na=A.I_OV * 1e9,
        h_uv_on=uvlo(p("v_uvlor").max, hi, lo, A.I_EN, A.I_OV), h_ov_lo=ov(p("v_ovr").min, lo, hi, -A.I_EN, -A.I_OV), h_ov_hi=ov(p("v_ovr").max, hi, lo, A.I_EN, A.I_OV), h_ov_rel=rel,
        h_leak_ua=(rel - D["vbus_nom_v"]) / ((r9 + r6) * lo) * 1e6, slew_lo=A.SLEW["slow"], slew_hi=A.SLEW["fast"], vbst_lo=vb[0], vbst_hi=vb[1],
        cbst_hi_nf=D["cbst_f"] * A.CB_HI * 1e9, v_uvb=p("v_bst_uvlor").max, ibst_ua=p("i_bst").min * 1e6,
        h_err_i=sum(e.values()) * 100, h_err_v=sum(u.values()) * 100, t6=t6, p6=A.I_DES ** 2 * A.r_hi(t6), t_cal_lo=tc, k_r=k_r,
        iq_ma=ina.param("iq_full").max * 1e3, v33_hi=A.V3V3.max, r_pu_lo_k=D["r_fault_ohm"] * lo / 1e3, i_v3v3_ma=A.i_v3v3() * 1e3,
        pulse25_mj=D["shunt_pulse_j_per_ohm"] * A.R0 * 1e3, vfs_mv=ina.param("vdiff_adcr0_full").max * 1e3)
