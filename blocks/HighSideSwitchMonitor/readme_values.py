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

    def leak_max():
        """Largest leakage current (A) into the OV node that keeps OV-RELEASE (more pulls the release below the bus)."""
        lo, hi, p, fs = 0.0, 1e-4, tps.param("v_ovf"), (A.RF_BOL.min, A.RF_BOL.max)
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
    return out | dict(
        uv_on_hi=max(trips("v_uvlor", 0)), ov_off_lo=min(trips("v_ovr", 1)), ov_off_hi=max(trips("v_ovr", 1)),
        ov_release_lo=min(trips("v_ovf", 1)),
        trip_lo=A.I_TRIP[0], trip_hi=A.I_TRIP[1], t_off=A.T_FAULT, alert_lo=A.I_ALERT[0], alert_hi=A.I_ALERT[1],
        t_alert_run_ms=A.T_ALERT_RUN * 1e3, i_far=far["i"], i_other=far["recharge"],
        i_ok_5k=A.I_ALERT[0] - A.recharge_avg(ina.param(f"tct_{A.RATES['r5000'][0]}h_25c").typ / A.FOSC), tvs_surge=A.tvs.param("ifsm").max,
        inrush_slow=A.SLEW["slow"] * D["cload_f"], inrush_fast=A.SLEW["fast"] * D["cload_f"],
        t_drv_hi=tps.calc.t_drv_en(D["cbst_f"] * A.CB_HI, tps.param("v_bst_uvlor").max, tps.param("i_bst").min),
        sovl_hex=f"{sovl:X}h", shunt_cal=f"{round(ina.calc.shunt_cal(A.LSB, A.R0, D['adcrange'])):X}h", i_lsb_ua=A.LSB * 1e6,
        spi_us=D["n_ch_bus"] * 2 * 32 / D["spi_hz"] * 1e6,  # every channel's CURRENT and VBUS, each 8 address and 24 data bits (DS p.18, 7.5.1.1)
        t_conv_us=ina.param("tct_0h_25c").typ * 1e6,
        e_shunt_mj=far["e_shunt"] * 1e3, e_over_mj=A.shunt_pulse()[0] * 1e3, e_pulse_mj=A.shunt_pulse()[1] * 1e3,
        t_alert_max_us=A.alert_time_max() * 1e6, t_alert_plan_us=1.5 * A.T_CONV * 1e6,
        leak_ua=leak * 1e6, leak_mohm=(D["vbus_nom_v"] - tps.param("v_ovf").min) / leak / 1e6,
        t_cs_gap_ns=ina.param("tcs_miso_hiz_na").max * 1e9, err_i_aged=A.cur_err(A.LIFE) * 100,
        err_i=err_i, err_v=A.vbus_err() * 100, k_vb=1 + D["r_vb_ohm"] / ina.param("zvbus_25c").typ,
        solder_pct=A.BOLP * 100, solder_mohm=A.BOLO * 1e3, solder_offset_share=A.BOLO / A.R0 * 100)
