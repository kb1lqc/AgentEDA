"""Numbers README.in.md quotes beyond the limits, margins and [design] values (python -m eda.readme). Every one is
computed by this block's analysis.py or a part's calc.py; units are in the names (none: SI)."""

import itertools

# Update rate: codes of VSHCT, VBUSCT and AVG (INA229 DS p.22, Table 7-6), MODE Bh. The least noise in DS Table 8-2 that keeps
# the rate at the slowest clock, with shunt conversions over 280 us up to 1 kHz: Vos has
# no limit at or below that (DS p.5), so the faster errors assume it still holds. 10 kHz is the chip's limit, at the nominal clock.
RATES = {"r10": (4, 2, 4), "r100": (4, 0, 2), "r1000": (4, 3, 0), "r5000": (1, 1, 0), "r10000": (0, 0, 0)}


def values(A, results):
    D, tps, ina = A.D, A.tps, A.ina

    def trips(row, k):
        """Every corner of the bus voltage at a divider threshold row (k: 0 EN/UVLO, 1 OV)."""
        p, f = tps.param(row), (A.RF_BOL.min, A.RF_BOL.max)
        return [A.trip_vin(vth, k, *A._ladder(*fs), iu, io) for vth in (p.min, p.max)
                for fs in itertools.product(f, repeat=3) for iu in (-A.I_EN, A.I_EN) for io in (-A.I_OV, A.I_OV)]

    sovl = round(D["i_alert_a"] * D["rshunt_ohm"] / 5e-6)  # SOVL LSB 5 uV at ADCRANGE 0 (INA229 DS p.26, Table 7-17)
    err_i, out = A.cur_err(0.0) * 100, {}
    for name, (sh, bus, avg) in RATES.items():
        t = [ina.param(f"tct_{k}h_25c").typ for k in (sh, bus)]
        n = 4 ** avg if avg < 4 else 2 ** (avg + 3)
        rate = 1 / (sum(t) * n * (1 if name == "r10000" else 1 + ina.param("fosc_tol_full").max))
        if round(rate, 6) < int(name[1:]):
            raise ValueError(f"{name}: updates at only {rate:.1f} Hz")
        noise = 2 * ina.param("vdiff_adcr0_full").max / 2 ** ina.param(f"enob_adcr0_{t[0] * 1e6:.0f}us_avg{n}").typ / A.R0
        out |= {f"{name}_cfg": f"{0xB << 12 | bus << 9 | sh << 6 | avg:04X}h", f"{name}_sh_us": t[0] * 1e6, f"{name}_bus_us": t[1] * 1e6,
                f"{name}_avg": n, f"{name}_noise_ma": noise * 1e3}
        i = out[f"{name}_err_i"] = err_i + noise / 2 / A.I_DES * 100
        out[f"{name}_err_p"] = ((1 + i / 100) * (1 + A.vbus_err()) - 1) * 100
    return out | dict(
        uv_on_hi=max(trips("v_uvlor", 0)), ov_off_lo=min(trips("v_ovr", 1)), ov_off_hi=max(trips("v_ovr", 1)),
        ov_release_lo=min(trips("v_ovf", 1)),
        trip_lo=min(A.trip_i(A.VSCP_MIN, t, A.r_hi) for t in A.TA_GRID), trip_hi=A.trip_max(), t_off=A.T_FAULT,
        tj_fet_soft=A.tj_nt(A.TA_MAX), i_far=A.fault_far_worst()[1], tvs_surge=A.tvs.param("ifsm").max,
        inrush_slow=A.SLEW["slow"] * D["cload_f"], inrush_fast=A.SLEW["fast"] * D["cload_f"],
        vbst_lo=A.VBST_ON.min, v_good_hi=tps.param("v_g_good").max,
        t_drv_hi=tps.calc.t_drv_en(D["cbst_f"] * A.CB_HI, tps.param("v_bst_uvlor").max, tps.param("i_bst").min),
        sovl_hex=f"{sovl:X}h", shunt_cal=f"{round(ina.calc.shunt_cal(A.LSB, A.R0, D['adcrange'])):X}h", i_lsb_ua=A.LSB * 1e6,
        spi_us=D["n_ch_bus"] * 2 * 32 / D["spi_hz"] * 1e6,  # every channel's CURRENT and VBUS, each 8 address and 24 data bits (DS p.18, 7.5.1.1)
        t_conv_us=ina.param("tct_0h_25c").typ * 1e6,
        err_i=err_i, err_v=A.vbus_err() * 100, k_vb=1 + D["r_vb_ohm"] / ina.param("zvbus_25c").typ,
        solder_pct=A.BOLP * 100, solder_mohm=A.BOLO * 1e3, solder_offset_share=A.BOLO / A.R0 * 100)
