"""Numbers README.in.md quotes beyond the limits, margins and [design] values (python -m eda.readme). Every one is
computed by this block's analysis.py or a part's calc.py; units are in the names (none: SI)."""

import itertools


def values(A, results):
    D, tps, c = A.D, A.tps, A.tps.calc
    out = {}

    def divider(name, row, k):
        """Lowest, nominal and highest bus voltage at a divider threshold row (k: 0 EN/UVLO, 1 OV)."""
        p, f = tps.param(row), (A.RF_BOL.min, A.RF_BOL.max)
        v = [A.trip_vin(vth, k, *A._ladder(*fs), iu, io) for vth in (p.min, p.max)
             for fs in itertools.product(f, repeat=3) for iu in (-A.I_EN, A.I_EN) for io in (-A.I_OV, A.I_OV)]
        out.update({f"{name}_lo": min(v), f"{name}_nom": A.trip_vin(p.typ, k, *A.R_DIV, 0, 0), f"{name}_hi": max(v)})

    for args in (("uv_on", "v_uvlor", 0), ("uv_off", "v_uvlof", 0), ("ov_off", "v_ovr", 1), ("ov_release", "v_ovf", 1)):
        divider(*args)

    # shunt and FET at the design current, and at the highest current that does not trip
    trip_lo, trip_hi = min(A.trip_i(A.VSCP_MIN, t, A.r_hi) for t in A.TA_GRID), A.trip_max()
    p_sh = [i * i * A.r_hi(A.sh_elem(i, A.TA_MAX)) for i in (A.I_DES, trip_hi)]
    tj = A.tj_steady(A.I_DES, A.TA_MAX)
    out |= dict(trip_lo=trip_lo, trip_hi=trip_hi, p_shunt=p_sh[0], p_shunt_soft=p_sh[1], p_shunt_rated=A.RATED_SH,
                v_sense_mv=A.I_DES * max(A.r_hi(A.sh_elem(A.I_DES, t)) for t in (A.TA.min, A.TA.max)) * 1e3,
                v_sense_allowed_mv=D["adc_use_max"] * results["VSENSE-HEADROOM"]["limit_si"] * 1e3,
                p_fet=A.I_DES ** 2 * A.rds8(tj), tj_fet=tj, tj_fet_soft=A.tj_nt(A.TA_MAX))

    # soft start
    for k, s in A.SLEW.items():
        out |= {f"slew_{k}": s, f"inrush_{k}": s * D["cload_f"], f"ramp_lo_{k}": D["vbus_lo_v"] / s,
                f"ramp_hi_{k}": D["vbus_hi_v"] / s}
    uvb, ib = tps.param("v_bst_uvlor"), tps.param("i_bst")
    out |= dict(vbst_lo=A.VBST_ON.min, vbst_hi=A.VBST_OFF.max, v_good=tps.param("v_g_good").typ,
                v_good_hi=tps.param("v_g_good").max, v_uvlor=tps.param("v_uvlor").typ,
                c_byp_min=tps.param("rec_cap_vs_src").min,
                cbst_need=c.cbst_min(A.fet.param("qg").max, D["dv_bst_v"], D["c1_f"] * A.C1_HI),
                cbst_lo=D["cbst_f"] * A.CB_LO, t_drv_nom=c.t_drv_en(D["cbst_f"], uvb.typ, ib.typ),
                t_drv_hi=c.t_drv_en(D["cbst_f"] * A.CB_HI, uvb.max, ib.min))

    # short-circuit trip
    vscp = c.vscp_from_riscp(D["riscp_ohm"])
    tsc = [A.tsc_ext(D["ctmr_f"] * f, D["rtmr_ohm"] * r, i, v) for f in (A.CT_LO, A.CT_HI) for r in (A.RF.min, A.RF.max)
           for i in (A.ITMR.min, A.ITMR.max) for v in (A.VTMR.min, A.VTMR.max)]
    out |= dict(vscp_nom=vscp, i_sc_nom=c.i_sc_from_vscp(vscp, D["rshunt_ohm"]), vscp_lo=A.VSCP_MIN, vscp_hi=A.VSCP_MAX,
                tsc_lo=min(tsc), tsc_hi=max(tsc), t_off=A.T_FAULT,
                tsc_nom=A.tsc_ext(D["ctmr_f"], D["rtmr_ohm"], A.ITMR.typ, A.VTMR.typ))

    # turn-on alert. SOVL LSB: INA229 DS p.26, Table 7-17, 5 uV (ADCRANGE 0) or 1.25 uV (ADCRANGE 1)
    sovl = round(D["i_alert_a"] * D["rshunt_ohm"] / 5e-6)
    out |= dict(i_alert_lo=A.I_ALERT[0], i_alert_hi=A.I_ALERT[1], sovl=sovl, sovl_hex=f"{sovl:X}h",
                sovl_mv=D["i_alert_a"] * D["rshunt_ohm"] * 1e3, sovl_reset_a=A.ina.param("vdiff_adcr0_full").max / D["rshunt_ohm"],
                sovl_range1_a=sovl * 1.25e-6 / D["rshunt_ohm"],
                range1_a=A.ina.param("vdiff_adcr1_full").max / D["rshunt_ohm"],
                range1_mv=A.ina.param("vdiff_adcr1_full").max * 1e3, range0_mv=A.ina.param("vdiff_adcr0_full").max * 1e3,
                t_conv_us=A.ina.param("tct_0h_25c").typ * 1e6, vio_over=A.ina.param("vio_abs").max)

    # short at the end of the load cable, and the TVS
    out |= dict(i_far=A.fault_far_worst()[1], tj_far=A.fault_far_worst()[0], vbr_cold=A.vbr(A.TA.min),
                e_tvs=max(0.5 * l * 1e-6 * i * i for l, (_, i) in A.fault_far_cases().items()),
                tvs_standoff=A.tvs.param("vr").max, tvs_surge=A.tvs.param("ifsm").max)

    # accuracy, in percent of reading
    out |= dict(err_i=A.cur_err(0.0) * 100, err_v=A.vbus_err() * 100, err_p=A._pwr(0.0) * 100,
                k_vb=1 + D["r_vb_ohm"] / A.ina.param("zvbus_25c").typ, solder_pct=A.BOLP * 100, solder_mohm=A.BOLO * 1e3,
                solder_offset_share=A.BOLO / A.R0 * 100, zvbus=A.ina.param("zvbus_25c").typ)
    return out
