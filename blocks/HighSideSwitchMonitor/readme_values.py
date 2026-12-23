"""Numbers README.in.md quotes beyond the limits, margins and [design] values (python -m eda.readme). Every one is
computed by this block's analysis.py or a part's calc.py; units are in the names (none: SI)."""

import itertools


def values(A, results):
    D, tps, ina = A.D, A.tps, A.ina

    def trips(row, k):
        """Every corner of the bus voltage at a divider threshold row (k: 0 EN/UVLO, 1 OV)."""
        p, f = tps.param(row), (A.RF_BOL.min, A.RF_BOL.max)
        return [A.trip_vin(vth, k, *A._ladder(*fs), iu, io) for vth in (p.min, p.max)
                for fs in itertools.product(f, repeat=3) for iu in (-A.I_EN, A.I_EN) for io in (-A.I_OV, A.I_OV)]

    # SOVL LSB: INA229 DS p.26, Table 7-17, 5 uV (ADCRANGE 0) or 1.25 uV (ADCRANGE 1)
    sovl = round(D["i_alert_a"] * D["rshunt_ohm"] / 5e-6)
    return dict(
        uv_on_hi=max(trips("v_uvlor", 0)), ov_off_lo=min(trips("v_ovr", 1)), ov_off_hi=max(trips("v_ovr", 1)),
        ov_release_lo=min(trips("v_ovf", 1)),
        trip_lo=min(A.trip_i(A.VSCP_MIN, t, A.r_hi) for t in A.TA_GRID), trip_hi=A.trip_max(), t_off=A.T_FAULT,
        tj_fet_soft=A.tj_nt(A.TA_MAX), i_far=A.fault_far_worst()[1], tvs_surge=A.tvs.param("ifsm").max,
        inrush_slow=A.SLEW["slow"] * D["cload_f"], inrush_fast=A.SLEW["fast"] * D["cload_f"],
        vbst_lo=A.VBST_ON.min, v_good_hi=tps.param("v_g_good").max,
        t_drv_hi=tps.calc.t_drv_en(D["cbst_f"] * A.CB_HI, tps.param("v_bst_uvlor").max, tps.param("i_bst").min),
        sovl=sovl, sovl_range1_a=sovl * 1.25e-6 / D["rshunt_ohm"], range0_mv=ina.param("vdiff_adcr0_full").max * 1e3,
        t_conv_us=ina.param("tct_0h_25c").typ * 1e6,
        err_i=A.cur_err(0.0) * 100, err_v=A.vbus_err() * 100, k_vb=1 + D["r_vb_ohm"] / ina.param("zvbus_25c").typ,
        solder_pct=A.BOLP * 100, solder_mohm=A.BOLO * 1e3, solder_offset_share=A.BOLO / A.R0 * 100)
