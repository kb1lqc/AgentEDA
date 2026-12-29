"""STM32H723ZET6 datasheet equations (DS13313 Rev 5). Arguments and return values are SI floats, temperatures in degC.
Only math is imported. INPUTS maps an argument to the component.toml row that supplies it."""


def tj_max(t_ref_c, pd, theta):
    """TJ max = TA max + (PD max x theta_JA). DS p.229, 7.6 Thermal characteristics. The same form holds from the board with
    theta_JB (DS p.229, Table 127). t_ref_c: air temperature with theta_JA, board temperature at the package with theta_JB, degC.
    pd: W, heat in the chip. theta: degC/W, matching t_ref_c. Returns: degC."""
    return t_ref_c + pd * theta


def vil_boot0_max(vdd):
    """VIL(BOOT0) max = 0.19 x VDD + 0.1 V. DS p.126, Table 51, VIL, BOOT0 (row io_vil_boot0_max, a printed formula).
    Valid for 1.62 V < VDD < 3.6 V. Returns: V."""
    return 0.19 * vdd + 0.1


def i_switch(vdd, f_sw, c_l):
    """ISW = VDDx x fSW x CL: current an I/O pin draws to charge its load. DS p.103, I/O dynamic current consumption. f_sw: Hz,
    full charge and discharge cycles per second. c_l: F, pin plus external capacitance. Returns: A."""
    return vdd * f_sw * c_l


EXAMPLES = [
    # (function, kwargs, expected, tolerance, cite). The DS prints no worked numbers: these evaluate the printed formulas.
    ("tj_max", {"t_ref_c": 85.0, "pd": 0.5, "theta": 44.8}, 107.4, 1e-9, "DS p.229, 7.6, formula with theta_JA 44.8 degC/W"),
    ("vil_boot0_max", {"vdd": 3.3}, 0.727, 1e-9, "DS p.126, Table 51, VIL BOOT0, formula at 3.3 V"),
    ("i_switch", {"vdd": 3.3, "f_sw": 1.0e6, "c_l": 50e-12}, 1.65e-4, 1e-9, "DS p.103, formula at 1 MHz, 50 pF"),
]

# Rows whose numbers a function holds in its code: calling it records them as read (eda.part).
ROWS = {"vil_boot0_max": ["io_vil_boot0_max"]}

INPUTS = {"tj_max": {"theta": "theta_jb_lqfp144.max"}}
