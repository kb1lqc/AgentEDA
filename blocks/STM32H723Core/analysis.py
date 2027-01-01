"""STM32H723Core worst-case analysis: one function per requirement (requirements.toml), each returning its margin as a Param
from eda.wca (min = worst margin, >= 0 passes).

Datasheet numbers are read from the library (load(...).param(...)); every other number is in topology.toml [design] with its
basis.

ESTIMATES and ASSUMPTIONS: theta_JB is judged from the board temperature at the package (ta_max_c); the VDD pins share the current equally; the pin's output
resistance comes from its VOL limit; SPI and RMII load capacitances are assumed; the VREFBUF output is its 30 degC row; the
capacitor corners hold tolerance and temperature only, no DC bias, low-ripple or aging loss (OI-cap-bias).
"""

import math
from pathlib import Path

from eda.param import Param
from eda.part import load, read_toml
from eda.report import limit
from eda.resistor import window
from eda.wca import wca

HERE = Path(__file__).parent
D = read_toml(HERE / "topology.toml")["design"]

mcu = load("STM32H723ZET6")
erj = load("ERJ-3EKF")
xtal = load("ABM8-25.000MHZ-10-D1G-T")
SEL_VREF = load("GCM21B").select(D["cvref_f"], D["cvref_rated_v"], D["cvref_dielectric"], D["cvref_tolerance"])
SEL_VREF_HF = load("GCM188").select(D["cvref_hf_f"], D["cvref_hf_rated_v"], D["cvref_dielectric"], D["cvref_tolerance"])
SEL_CX = load("GCM188").select(D["cx_f"], D["cx_rated_v"], D["cx_dielectric"], D["cx_tolerance"])
T_REF_CX = 25.0  # degC, reference of the C0G coefficient (its row's conditions)

V3V3 = Param(min=D["v3v3_nom_v"] * (1 - D["v3v3_tol"]), typ=D["v3v3_nom_v"], max=D["v3v3_nom_v"] * (1 + D["v3v3_tol"]), unit="V")
TA = Param(min=D["ta_min_c"], max=D["ta_max_c"], unit="degC")
N_VDD = sum(p["name"] == "VDD" for p in mcu.raw["pin"])

I_RUN = mcu.param("idd_run_flash_cacheon_pen_vos1_300mhz_max_tj125").max  # DS p.99, Table 21; covers VDD and VDDA (p.88, Figure 11)
I_USB = mcu.param("iout_usb").max  # the USB block's own current, on VDD33USB
I_REF = mcu.param("vrefbuf_iload").max  # full load on the VREF port, from VDDA through the reference buffer
V_REF_MIN = mcu.param("vrefbuf_out_normal_v000").min  # 30 degC row: only a heat term reads it, drift is negligible there
V_DROP = -mcu.param("io_voh_cmos_8ma").min  # most a pin loses at 8 mA; the LED draws less
C_PIN = mcu.param("io_cio").typ
C_BUS = D["n_spi"] * D["c_spi_pin_f"] + D["c_spi_trace_f"] + C_PIN  # one SPI line
C_RMII = D["c_rmii_f"] + C_PIN


def i_ports(v3v3):
    """Supply current that charges the SPI outputs (SCLK, and MOSI at most every other bit) and the RMII outputs (TXD0 and
    TXD1 at the highest data rate, TX_EN once per frame, MDC)."""
    i = mcu.calc.i_switch
    return (i(v3v3, D["spi_hz"], C_BUS) + i(v3v3, D["spi_hz"] / 2, C_BUS) + 2 * i(v3v3, D["f_rmii_hz"], C_RMII)
            + i(v3v3, D["f_frame_hz"], C_RMII) + i(v3v3, D["f_mdc_hz"], C_RMII))


def p_chip(v3v3):
    """Heat in the chip: run, USB and port switching current across the whole rail, the reference load across the buffer, the LED
    current across its pin."""
    return (v3v3 * (I_RUN + I_USB + i_ports(v3v3)) + (v3v3 - V_REF_MIN) * I_REF + V_DROP * D["i_led_max_a"])


def tj(v3v3, ta):
    return mcu.calc.tj_max(ta, p_chip(v3v3), mcu.param("theta_jb_lqfp144").max)


def i_vdd(v3v3):
    """Current into the VDD pins. The run current's VDDA share is counted here too."""
    return I_RUN + i_ports(v3v3) + D["i_led_max_a"]


def i_supply(v3v3):
    """Current into every supply pin: VDD, VDDA with the reference load, VDD33USB (the sum DS p.89, Table 10 limits)."""
    return i_vdd(v3v3) + I_USB + I_REF


def cap_factors(sel):
    """(low, high) capacitance factor of an X7R catalog part: tolerance x temperature."""
    tol, tc = sel.part.param("tolerance"), sel.part.param("tc")
    return (1 + tol.min) * (1 + tc.min), (1 + tol.max) * (1 + tc.max)


def r_factor():
    """ERJ-3EKF factor over tolerance, temperature coefficient, the solder-heat and the endurance test limit (engineer 2026-12-24)."""
    return window(erj, TA.min, TA.max, "aged").factor


def req_tj_max():
    lim = limit(HERE, "TJ-MAX")
    return wca(lambda v3v3, ta: lim - tj(v3v3, ta), v3v3=V3V3, ta=TA, unit="degC")


def req_idd_sum():
    lim = limit(HERE, "IDD-SUM")
    return wca(lambda v3v3: lim - i_supply(v3v3), v3v3=V3V3, unit="A")


def req_idd_pin():
    lim = limit(HERE, "IDD-PIN")
    return wca(lambda v3v3: lim - i_vdd(v3v3) / N_VDD, v3v3=V3V3, unit="A")


def req_i_block():
    lim = limit(HERE, "I-BLOCK")
    return wca(lambda v3v3: lim - i_supply(v3v3), v3v3=V3V3, unit="A")


def req_clk_max():
    return wca(lambda f: limit(HERE, "CLK-MAX") - f, f=D["f_cpu_hz"], unit="Hz")


def req_start_up():
    lim = limit(HERE, "START-UP")
    return wca(lambda v3v3: v3v3 - lim, v3v3=V3V3, unit="V")


def req_usb_supply():
    lim = limit(HERE, "USB-SUPPLY")
    return wca(lambda v3v3: v3v3 - lim, v3v3=V3V3, unit="V")


def req_vref_supply():
    lim = max(limit(HERE, "VREF-SUPPLY"), mcu.param("vdda_op_vrefbuf").min)
    return wca(lambda v3v3: v3v3 - lim, v3v3=V3V3, unit="V")


def req_vref_cap_max():
    lim, (_, hi), (_, hi_hf) = limit(HERE, "VREF-CAP-MAX"), cap_factors(SEL_VREF), cap_factors(SEL_VREF_HF)
    return wca(lambda c_board: lim - (D["cvref_f"] * hi + D["cvref_hf_f"] * hi_hf + c_board), c_board=Param(min=0.0, max=D["cvref_board_max_f"]), unit="F")


def req_vref_cap_min():
    lim, (lo, hi), (lo_hf, hi_hf) = limit(HERE, "VREF-CAP-MIN"), cap_factors(SEL_VREF), cap_factors(SEL_VREF_HF)
    return wca(lambda k, k_hf: D["cvref_f"] * k + D["cvref_hf_f"] * k_hf - lim, k=Param(min=lo, max=hi), k_hf=Param(min=lo_hf, max=hi_hf), unit="F")


def req_boot_low():
    lim, ilkg = limit(HERE, "BOOT-LOW"), mcu.param("io_ilkg_vpp_vdd").max
    r = r_factor()
    return wca(lambda v3v3, r_f: mcu.calc.vil_boot0_max(v3v3) - ilkg * D["r_boot_ohm"] * r_f - lim,
               v3v3=V3V3, r_f=Param(min=r.min, max=r.max), unit="V")


def req_led_i():
    lim, r = min(limit(HERE, "LED-I"), mcu.param("abs_i_io").max), r_factor()
    return wca(lambda v3v3, r_f: lim - v3v3 / (D["r_led_ohm"] * r_f), v3v3=V3V3, r_f=Param(min=r.min, max=r.max), unit="A")


def cx_max():
    """Highest value of one crystal capacitor (C_X1 and C_X2 are the same part): tolerance, and the larger temperature change of the
    coefficient above 25 degC and the printed limit at -10 degC, because the coefficient is not printed below 25 degC."""
    tol, tc, cold = SEL_CX.part.param("tolerance"), SEL_CX.part.param("tc"), SEL_CX.part.param("capdrift_m10_c0g")
    return D["cx_f"] * (1 + tol.max) * (1 + max(tc.max * (TA.max - T_REF_CX), cold.max))


def cl_xtal(stray):
    """Load the crystal sees: C_X1 and C_X2, each with the stray capacitance of its pin, in series. The two sides are equal."""
    return (cx_max() + stray) / 2


def req_xtal_start():
    """4 ESR (2 pi f)^2 (C0 + CL)^2 with CL from the fitted capacitors and the stray capacitance per pin (AN2867, gm critical)."""
    lim, f = limit(HERE, "XTAL-START"), xtal.param("f_nom").typ
    esr, c0 = xtal.param("esr").max, xtal.param("c0").max
    return wca(lambda stray: lim - 4 * esr * (2 * math.pi * f) ** 2 * (c0 + cl_xtal(stray)) ** 2,
               stray=Param(min=0.0, max=D["cx_stray_max_f"]), unit="A/V")


def req_spi_read():
    lim = limit(HERE, "SPI-READ")
    t = D["n_spi"] * (D["spi_bits"] / D["spi_hz"] + D["spi_frames"] * D["t_spi_gap_s"])
    return wca(lambda t_read: lim - t_read, t_read=t, unit="s")


def req_spi_edge():
    """SCLK pin at output speed 10 or faster (firmware rule): at the slowest setting the driver, not the RC, sets the edge (DS p.131, Table 54).
    High time left = half a period - ln(9) x R x C, the 10 to 90 % edge of one RC."""
    lim, r = limit(HERE, "SPI-EDGE"), r_factor()
    half = 0.5 / D["spi_hz"]
    return wca(lambda r_f: half - math.log(9.0) * (D["r_drv_max_ohm"] + D["r_spi_ohm"] * r_f) * C_BUS - lim,
               r_f=Param(min=r.min, max=r.max), unit="s")


AF = read_toml(Path(mcu.path) / "alternate_functions.toml")
TOPO = read_toml(HERE / "topology.toml")


def _groups():
    """{group: {signal: pin}} of [pinmap] and [banks]; a pin is named without its suffix (PH0-OSC_IN -> PH0)."""
    g = {k: v for k, v in TOPO["pinmap"].items() if isinstance(v, dict)} | TOPO["banks"]
    return {k: {s: p.split("-")[0] for s, p in v.items()} for k, v in g.items()}


def gpio_left():
    """(GPIOs in no [pinmap] group, those of them outside the bootloader and debug lists); banks count as free."""
    taken = {p for k, v in _groups().items() if k not in TOPO["banks"] for p in v.values()}
    free = set(AF) - taken
    return len(free), len(free - set(TOPO["pinmap"]["bootloader"]) - set(TOPO["pinmap"]["debug"]))


ALIAS = {"SCLK": "SCK"}  # the block's port name for the SPI clock, ST's function name


def bank_problems():
    """Each [pinmap] bus pin or [banks] pin that does not carry its function, and each pin in two groups."""
    out, seen = [], {}
    for k, v in _groups().items():
        for s, p in v.items():
            if p in seen:
                out.append(f"{p} in {seen[p]} and {k}")
            seen[p] = k
            fn = f"{k}_{ALIAS.get(s, s)}"
            if (k in TOPO["banks"] or k.startswith(("SPI", "I2C"))) and fn not in AF.get(p, []):
                out.append(f"{p} has no {fn}")
    return out


def req_io_16ch():
    """Count, not a corner: the pin table of the datasheet and the pin map decide it."""
    n, safe = gpio_left()
    need = limit(HERE, "IO-16CH")
    return wca(lambda: min(n - need, safe - D["n_channels"] * D["n_channel_safe_signals"]), unit="")


def req_banks_af():
    return wca(lambda: limit(HERE, "BANKS-AF") - len(bank_problems()), unit="")


def interfaces(kind):
    """Buses of one kind (SPI, I2C, UART or CAN) that [pinmap] and [banks] bring out; BANKS-AF checks their pins' functions."""
    pre = {"SPI": ("SPI",), "I2C": ("I2C",), "UART": ("USART", "UART", "LPUART"), "CAN": ("FDCAN",)}[kind]
    return sorted(k for k in _groups() if k.startswith(pre))


def _if(kind):
    n = len(interfaces(kind))
    return wca(lambda: n - limit(HERE, f"IF-{kind}"), unit="")


def req_if_spi():
    """Count, not a corner: the SPI buses of the pin map and the banks."""
    return _if("SPI")


def req_if_i2c():
    """Count, not a corner: the I2C buses of the pin map and the banks."""
    return _if("I2C")


def req_if_uart():
    """Count, not a corner: the UART buses of the banks."""
    return _if("UART")


def req_if_can():
    """Count, not a corner: the CAN buses of the banks."""
    return _if("CAN")
