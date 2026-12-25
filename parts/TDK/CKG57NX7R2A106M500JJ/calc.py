"""CKG57NX7R2A106M500JJ: typical curves of the characterization sheet. SI units; temperatures in degC.

The curves are typical: tolerance and temperature go on top. Only math is imported."""

import math


def c_typ(v, c0, d10, d16, d25, d30, d40, d50, d65):
    """Capacitance (F) at v volts DC, 25 degC: DC Bias Characteristic (DS p.1), straight lines between the read points.
    v: 0 to 65 V. c0: nominal (F). d10 to d65: change at 10 to 65 V, as fractions."""
    pts = ((0.0, 0.0), (10.0, d10), (16.0, d16), (25.0, d25), (30.0, d30), (40.0, d40), (50.0, d50), (65.0, d65))
    if not math.isfinite(v) or not 0.0 <= v <= 65.0:
        raise ValueError(f"{v} V: the read points cover 0 to 65 V")
    for (a, da), (b, db) in zip(pts, pts[1:]):
        if v <= b:
            return c0 * (1.0 + da + (db - da) * (v - a) / (b - a))


def t_rise(i, r1, r1a5, r2):
    """Self-heating (degC) at i amperes rms: the 1 MHz (highest) line of Ripple Temperature Rise Characteristics (DS p.1), straight lines
    between the read points. The curve bends upward, so this reads high between them. i: 0 to 2 A."""
    pts = ((0.0, 0.0), (1.0, r1), (1.5, r1a5), (2.0, r2))
    if not math.isfinite(i) or not 0.0 <= i <= 2.0:
        raise ValueError(f"{i} A: the read points cover 0 to 2 A")
    for (a, ta), (b, tb) in zip(pts, pts[1:]):
        if i <= b:
            return ta + (tb - ta) * (i - a) / (b - a)


_D = dict(d10=0.005, d16=-0.027, d25=-0.105, d30=-0.161, d40=-0.28, d50=-0.398, d65=-0.542)
# (function, arguments, expected, relative tolerance, cite): points of the drawn lines between the stored ones
EXAMPLES = [
    ("c_typ", dict(v=20.0, c0=10e-6, **_D), 9.404e-6, 0.015, "DS p.1, DC Bias Characteristic, line at 20 V: -5.96 %"),
    ("c_typ", dict(v=35.0, c0=10e-6, **_D), 7.79e-6, 0.01, "DS p.1, DC Bias Characteristic, line at 35 V: -22.1 %"),
    ("c_typ", dict(v=37.8, c0=10e-6, **_D), 7.46e-6, 0.01, "DS p.1, DC Bias Characteristic, line at 37.8 V: -25.4 %"),
    ("t_rise", dict(i=1.5, r1=4.0, r1a5=9.0, r2=16.0), 9.03, 0.01, "DS p.1, Ripple Temperature Rise, green line at 1.5 A"),
]

INPUTS = {
    "c_typ": {"c0": "capacitance.typ", "d10": "c_dc_10v.typ", "d16": "c_dc_16v.typ", "d25": "c_dc_25v.typ", "d30": "c_dc_30v.typ",
              "d40": "c_dc_40v.typ", "d50": "c_dc_50v.typ", "d65": "c_dc_65v.typ"},
    "t_rise": {"r1": "t_rise_1a.typ", "r1a5": "t_rise_1a5.typ", "r2": "t_rise_2a.typ"},
}
