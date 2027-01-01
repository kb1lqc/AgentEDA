"""DP83826EthernetPort worst-case analysis: one function per requirement (requirements.toml), each returning its margin as a Param
from eda.wca (min = worst margin, >= 0 passes).

Datasheet numbers are read from the library (load(...).param(...)); every other number is in topology.toml [design] with its
basis.

ESTIMATES and ASSUMPTIONS: theta_JB is typical and TI prints no junction limit; pin capacitances are typical; the MDC duty cycle, the
RMII skew and the clock wiring are assumed; the chassis capacitor follows Murata's typical curve under voltage.
"""

from functools import cache
from pathlib import Path

from eda.param import Param
from eda.part import load, read_toml
from eda.report import limit
from eda.resistor import window
from eda.wca import wca

HERE = Path(__file__).parent
D = read_toml(HERE / "topology.toml")["design"]

phy, mcu = load("DP83826ERHB"), load("STM32H723ZET6")
osc, jack = load("ASE-50.000MHZ-LR-T"), load("ARJM11A1-009-AB-EW2")
erj, era, bleed = load("ERJ-3EKF"), load("ERA-3AEB"), load("ERJ-6ENF")
SEL_CH = load("GCM31B").select(D["c_ch_f"], D["c_ch_rated_v"], D["c_ch_dielectric"], D["c_ch_tolerance"])

V3V3 = Param(min=D["v3v3_nom_v"] * (1 - D["v3v3_tol"]), typ=D["v3v3_nom_v"], max=D["v3v3_nom_v"] * (1 + D["v3v3_tol"]), unit="V")
TA = Param(min=D["ta_min_c"], max=D["ta_max_c"], unit="degC")
PPM = osc.param("f_stab").max + osc.param("aging").max
T_CLK = (1 - PPM) / osc.param("f_nom").typ  # shortest clock period
I_PHY = phy.param("i_vdda_worst_rmii_follower_100m").max + phy.param("i_vddio3v3_worst_rmii_follower_100m").max
VIH_K, VIL_K = (float(mcu.param(k).text.split(" x ")[0]) for k in ("io_vih_cmos_min", "io_vil_cmos_max"))  # printed as a share of VDD


def r_factor(part):
    """Resistor factor over tolerance, temperature coefficient, the solder-heat and the endurance test limit."""
    f = window(part, TA.min, TA.max, "aged").factor
    return Param(min=f.min, max=f.max)


def leak(*rows):
    """Total leakage of the pins on a net, either way."""
    i = sum(p.max for p in rows)
    return Param(min=-i, max=i)


def i_led(v3v3, r_f):
    """Current of one jack LED with the LED shorted: the datasheet prints no minimum forward voltage."""
    return v3v3 / (D["r_led_ohm"] * r_f)


def i_mdio(v3v3, r_f, r_pu):
    """Current into the pin that holds MDIO low: external and internal pull-up."""
    return v3v3 / (D["r_mdio_ohm"] * r_f) + v3v3 / r_pu


def i_pullups(v3v3, r_f):
    """The MDIO pull-up and the three mode pull-ups, every pin held low: the mode pins are outputs after reset."""
    return v3v3 / (D["r_mdio_ohm"] * r_f) + 3 * v3v3 / (D["r_strap_ohm"] * r_f)


def i_block(v3v3, r_f):
    return I_PHY + osc.param("idd").max + 2 * i_led(v3v3, r_f) + i_pullups(v3v3, r_f)


def p_phy(v3v3, r_f):
    """Heat in the PHY: its supply current and both LED currents across the whole rail (more than the pins drop)."""
    return v3v3 * (I_PHY + 2 * i_led(v3v3, r_f))


def v_strap_high(v3v3, r_f, r_pd, i):
    """Pull-up against the PHY's pull-down, with leakage i into the net."""
    return (v3v3 / (D["r_strap_ohm"] * r_f) + i) / (1 / (D["r_strap_ohm"] * r_f) + 1 / r_pd)


def c_chassis(v):
    """Smallest chassis capacitance at v: Murata's typical curve for a nominal part, less tolerance and temperature."""
    p = SEL_CH.part
    return SEL_CH.nominal_at(v).typ * (1 + p.param("tolerance").min) * (1 + p.param("tc").min)


@cache
def v_chassis(dv=0.5):
    """Voltage at which the charge taken by the capacitor, the sum of C(v) dv, equals the charge the tester has given up."""
    v = q = 0.0
    while q < D["c_esd_f"] * (D["v_esd_v"] - v):
        q += c_chassis(v + dv / 2) * dv
        v += dv
    return v


def v_bleed():
    """Highest voltage on one of the two equal bleed resistors in series after the discharge: one high, the other low."""
    r = r_factor(bleed)
    return v_chassis() * r.max / (r.max + r.min)


def _skew(margin):
    """Worst margin over the clock-to-data mismatch, either way."""
    return wca(margin, skew=Param(min=-D["t_skew_s"], max=D["t_skew_s"]), unit="s")


def req_rmii_tx_setup():
    """ESTIMATE: the RMII skew between clock and data (t_skew_s) is assumed."""
    t = max(mcu.param(k).max for k in ("td_txen_full", "td_txd_full"))
    return _skew(lambda skew: T_CLK - t - skew - limit(HERE, "RMII-TX-SETUP"))


def req_rmii_tx_hold():
    """ESTIMATE: the RMII skew between clock and data (t_skew_s) is assumed."""
    t = min(mcu.param(k).min for k in ("td_txen_full", "td_txd_full"))
    return _skew(lambda skew: t - skew - limit(HERE, "RMII-TX-HOLD"))


def req_rmii_rx_setup():
    """ESTIMATE: the RMII skew (t_skew_s) is assumed. RXD against the limit; CRS_DV needs less, so RXD decides."""
    lim = max(limit(HERE, "RMII-RX-SETUP"), mcu.param("tsu_crs_full").min)
    return _skew(lambda skew: T_CLK - phy.param("t_rmii_follower_delay").max - skew - lim)


def req_rmii_rx_hold():
    """ESTIMATE: the RMII skew between clock and data (t_skew_s) is assumed."""
    lim = max(limit(HERE, "RMII-RX-HOLD"), mcu.param("tih_crs_full").min)
    return _skew(lambda skew: phy.param("t_rmii_follower_delay").min - skew - lim)


def _mdc_half():
    return Param(min=D["mdc_duty_min"] * D["t_mdc_s"], max=(1 - D["mdc_duty_min"]) * D["t_mdc_s"])


def req_mdio_write_setup():
    """ESTIMATE: the MDC duty cycle (mdc_duty_min) is assumed."""
    lim, t = limit(HERE, "MDIO-WRITE-SETUP"), mcu.param("td_mdio_full_x2").max
    return wca(lambda low: low - t - lim, low=_mdc_half(), unit="s")


def req_mdio_write_hold():
    """ESTIMATE: the MDC duty cycle (mdc_duty_min) is assumed."""
    lim, t = limit(HERE, "MDIO-WRITE-HOLD"), mcu.param("td_mdio_full_x2").min
    return wca(lambda high: high + t - lim, high=_mdc_half(), unit="s")


def req_mdio_read_setup():
    lim = limit(HERE, "MDIO-READ-SETUP")
    return wca(lambda delay: D["t_mdc_s"] - delay - lim, delay=phy.param("t_smi_mdio_delay"), unit="s")


def req_mdio_read_hold():
    lim = limit(HERE, "MDIO-READ-HOLD")
    return wca(lambda delay: delay - lim, delay=phy.param("t_smi_mdio_delay"), unit="s")


def req_clk_ppm():
    return wca(lambda f: limit(HERE, "CLK-PPM") - f, f=PPM, unit="1")


def req_clk_duty():
    """The smaller of the margins to the highest and to the lowest duty cycle the PHY takes."""
    lim, lo = limit(HERE, "CLK-DUTY"), phy.param("t_xi50_duty").min
    return wca(lambda duty: min(lim - duty, duty - lo), duty=osc.param("duty"), unit="1")


def req_clk_edge():
    return wca(lambda t: limit(HERE, "CLK-EDGE") - t, t=osc.param("t_edge").max, unit="s")


def req_clk_jitter():
    return wca(lambda t: limit(HERE, "CLK-JITTER") - t, t=osc.param("jitter_rms").max, unit="s")


def req_clk_load():
    """ESTIMATE: both pin capacitances are typical values."""
    c = phy.param("cin_xi").typ + mcu.param("io_cio").typ
    return wca(lambda c_trace: limit(HERE, "CLK-LOAD") - c - c_trace, c_trace=D["c_clk_trace_f"], unit="F")


def req_strap_high():
    lim = limit(HERE, "STRAP-HIGH")
    return wca(lambda v3v3, r_f, r_pd, i: v_strap_high(v3v3, r_f, r_pd, i) - lim, v3v3=V3V3, r_f=r_factor(erj),
               r_pd=phy.param("rpd"), i=leak(phy.param("iil_105c")), unit="V")


def req_strap_low():
    lim = limit(HERE, "STRAP-LOW")
    return wca(lambda r_pd, i: lim - i * r_pd, r_pd=phy.param("rpd"),
               i=leak(phy.param("iih_105c"), mcu.param("io_ilkg_ft_u_in_range")), unit="V")


def req_logic_rx_high():
    return wca(lambda v3v3: limit(HERE, "LOGIC-RX-HIGH") - VIH_K * v3v3, v3v3=V3V3, unit="V")


def req_logic_rx_low():
    return wca(lambda v3v3: VIL_K * v3v3 - limit(HERE, "LOGIC-RX-LOW"), v3v3=V3V3, unit="V")


def req_logic_tx_high():
    """The MCU row prints VOH as an offset from VDD."""
    return wca(lambda v3v3: v3v3 + mcu.param("io_voh_cmos_8ma").min - limit(HERE, "LOGIC-TX-HIGH"), v3v3=V3V3, unit="V")


def req_logic_tx_low():
    return wca(lambda vol: limit(HERE, "LOGIC-TX-LOW") - vol, vol=mcu.param("io_vol_cmos_8ma").max, unit="V")


def req_supply_osc_min():
    return wca(lambda v3v3: v3v3 - limit(HERE, "SUPPLY-OSC-MIN"), v3v3=V3V3, unit="V")


def req_supply_osc_max():
    return wca(lambda v3v3: limit(HERE, "SUPPLY-OSC-MAX") - v3v3, v3v3=V3V3, unit="V")


def tj(v3v3, r_f, ta):
    return ta + phy.param("rthetajb").typ * p_phy(v3v3, r_f)


def req_tj_max():
    """ESTIMATE: typical thermal resistance, and the ambient rating as the limit."""
    lim = limit(HERE, "TJ-MAX")
    return wca(lambda v3v3, r_f, ta: lim - tj(v3v3, r_f, ta), v3v3=V3V3, r_f=r_factor(erj), ta=TA, unit="degC")


def req_i_block():
    lim = limit(HERE, "I-BLOCK")
    return wca(lambda v3v3, r_f: lim - i_block(v3v3, r_f), v3v3=V3V3, r_f=r_factor(erj), unit="A")


def req_led_i():
    lim = limit(HERE, "LED-I")
    return wca(lambda v3v3, r_f: lim - i_led(v3v3, r_f), v3v3=V3V3, r_f=r_factor(erj), unit="A")


def req_rbias_tol():
    return wca(lambda r_f: limit(HERE, "RBIAS-TOL") - abs(r_f - 1), r_f=r_factor(era), unit="1")


def req_chassis_esd():
    """ESTIMATE: every coulomb of the discharge lands on the capacitor, which follows its typical curve."""
    return wca(lambda v: limit(HERE, "CHASSIS-ESD") - v, v=v_chassis(), unit="V")


def req_ports():
    """Count, not a corner: the jacks of topology.toml, each an isolated port with its own magnetics (ARJM11)."""
    """Ethernet jacks the block brings out: roles whose part is the jack of role J."""
    jack = read_toml(HERE / "topology.toml")["role"]["J"]["part"]
    n = sum(r["part"] == jack for r in read_toml(HERE / "topology.toml")["role"].values())
    return wca(lambda: n - limit(HERE, "PORTS"), unit="")


def req_speed():
    return wca(lambda: phy.param("data_rate").max - limit(HERE, "SPEED"), unit="bit/s")
