"""Passive series by part number: resistor series (ERJ, ERA, WSK) whose value is a design input, and capacitor
series (GCM) whose orderable values are the rows of catalog.csv.

A resistor series names its rows in [part]: value_param (range), e_series, series_tol or series_tolerances (code ->
tolerance and range rows), series_tcr, series_power, series_vlimit; calc.mpn(value[, code]) builds the PN from the
datasheet's decode rule. decode(pn) inverts it by enumerating the allowed values. A capacitor series lists
catalog.csv rows (value, dielectric, capacitance, tolerance, rated_voltage, thickness, source); its PN is the
catalog value plus the package letter.
"""

import csv
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .param import Param

# IEC 60063 preferred-number mantissas for one decade. Literal lists, so a person can compare them with the standard.
E24 = [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5,
       8.2, 9.1]
E96 = [1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30, 1.33, 1.37, 1.40, 1.43, 1.47, 1.50,
       1.54, 1.58, 1.62, 1.65, 1.69, 1.74, 1.78, 1.82, 1.87, 1.91, 1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32,
       2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80, 2.87, 2.94, 3.01, 3.09, 3.16, 3.24, 3.32, 3.40, 3.48, 3.57,
       3.65, 3.74, 3.83, 3.92, 4.02, 4.12, 4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 4.99, 5.11, 5.23, 5.36, 5.49,
       5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32, 7.50, 7.68, 7.87, 8.06, 8.25, 8.45,
       8.66, 8.87, 9.09, 9.31, 9.53, 9.76]
# Vishay Dale "Standard resistance decade values" (document 30117): every two-digit value 10..99 per decade.
DECADE = [n / 10 for n in range(10, 100)]
E_SERIES = {"E24": E24, "E96": E96, "VISHAY-DECADE": DECADE}
CATALOG_COLUMNS = ["value", "dielectric", "capacitance", "tolerance", "rated_voltage", "thickness", "source"]


# ---------------------------------------------------------------- resistor series

def options(info):
    """[(code, tolerance row, range row)] of a series with tolerance options, [] for a plain series."""
    opts = info.get("series_tolerances", {})
    return [(c, o["tol"], o["range"]) for c, o in (opts.items() if isinstance(opts, dict) else [])
            if isinstance(o, dict) and "tol" in o and "range" in o]


def tcr_rows(info):
    """[(tcr row, range row)] of a series whose TCR depends on the value."""
    return [(o["tcr"], o["range"]) for o in info.get("series_tcr", []) if isinstance(o, dict) and {"tcr", "range"} <= set(o)]


def series_keys(info):
    """Param keys a series reads."""
    keys = {info[f] for f in ("value_param", "series_power", "series_vlimit", "series_tol") if f in info}
    for _, a, b in options(info):
        keys |= {a, b}
    for a, b in tcr_rows(info):
        keys |= {a, b}
    return keys


def allowed_values(e_series, low, high, eseries_min=None):
    """Sorted values (ohm) of the named E-series with low <= value <= high (1e-9 relative slack). eseries_min
    ({"E96": 100}) raises the lower end for that series only. Each value is the float nearest its printed decimal."""
    found, eseries_min = set(), eseries_min or {}
    for name in e_series:
        lo = max(low, eseries_min.get(name, low))
        for exponent in range(math.floor(math.log10(low)) - 1, math.ceil(math.log10(high)) + 2):
            for mantissa in E_SERIES[name]:
                value = float(f"{mantissa}e{exponent}")
                if lo * (1 - 1e-9) <= value <= high * (1 + 1e-9):
                    found.add(value)
    return sorted(found)


def pairs(info, bounds):
    """Sorted [(value, code)]: each value inside the series range and inside its code's range (code None for a
    plain series). bounds(key) -> (low, high) ohm of a range row."""
    low, high = bounds(info["value_param"])
    mins = info.get("series_eseries_min")
    if not info.get("series_tolerances"):
        return [(v, None) for v in allowed_values(info["e_series"], low, high, mins)]
    found = []
    for code, _, key in options(info):
        lo, hi = bounds(key)
        lo, hi = max(lo, low), min(hi, high)
        if lo <= hi:
            found += [(v, code) for v in allowed_values(info["e_series"], lo, hi, mins)]
    return sorted(found)


def mpn_table(calc, pair_list):
    """([(value, code, mpn)], [problems]) from calc.mpn over every pair: an exception or a repeated MPN is a problem."""
    rows, problems, seen = [], [], {}
    for value, code in pair_list:
        shown = f"{value:g}" + ("" if code is None else f", '{code}'")
        try:
            mpn = calc.mpn(value) if code is None else calc.mpn(value, code)
        except Exception as e:
            problems.append(f"calc.mpn({shown}) raised {type(e).__name__}: {e}")
            continue
        if mpn in seen:
            problems.append(f"calc.mpn gives '{mpn}' for both {seen[mpn]} and {shown} ohm")
        seen[mpn] = shown
        rows.append((value, code, mpn))
    return rows, problems


# ---------------------------------------------------------------- capacitor series

_FARAD = {"pF": Decimal("1e-12"), "nF": Decimal("1e-9"), "uF": Decimal("1e-6"), "μF": Decimal("1e-6"),
          "µF": Decimal("1e-6")}
_NUMBER = r"([0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)"


def _decimal(text, what):
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        raise ValueError(f"{what} '{text}' is not a number") from None


def parse_capacitance(text):
    """Capacitance in F from a printed value: '100pF', '0.1μF', '6,800pF'."""
    m = re.fullmatch(_NUMBER + r"\s*(pF|nF|uF|μF|µF)", str(text).strip())
    if not m:
        raise ValueError(f"capacitance '{text}' is not <number>pF|nF|uF")
    return float(_decimal(m[1], "capacitance") * _FARAD[m[2]])


def parse_voltage(text):
    """Rated DC voltage in V from '50Vdc', '1,000Vdc', '6.3V'."""
    m = re.fullmatch(_NUMBER + r"\s*V(?:dc|DC)?", str(text).strip())
    if not m:
        raise ValueError(f"rated voltage '{text}' is not <number>V or <number>Vdc")
    return float(_decimal(m[1], "rated voltage"))


def parse_tolerance(text):
    """('rel', fraction) for '+/-10%' or '±10%'; ('abs', farad) for '±0.25pF'."""
    m = re.fullmatch(r"(?:±|\+/-)\s*([0-9][0-9.]*)\s*(%|pF)", str(text).strip())
    if not m:
        raise ValueError(f"tolerance '{text}' is not +/-<number>% or +/-<number>pF")
    n = _decimal(m[1], "tolerance")
    return ("rel", float(n / 100)) if m[2] == "%" else ("abs", float(n * _FARAD["pF"]))


def tol_key(text):
    return str(text).replace("±", "+/-").replace(" ", "").lower()


@dataclass
class CatalogRow:
    """One catalog.csv row: printed text plus parsed numbers (SI)."""

    value: str
    dielectric: str
    capacitance: str
    tolerance: str
    rated_voltage: str
    thickness: str
    source: str
    c: float
    v: float
    tol_kind: str
    tol: float

    def tolerance_fraction(self):
        return self.tol if self.tol_kind == "rel" else self.tol / self.c


def read_catalog(path):
    """[CatalogRow] from a catalog.csv. ValueError listing every problem."""
    path = Path(path)
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != CATALOG_COLUMNS:
            raise ValueError(f"{path.name}: columns must be exactly {CATALOG_COLUMNS}, found {reader.fieldnames}")
        raw = list(reader)
    rows, problems, seen = [], [], set()
    for n, r in enumerate(raw, start=2):
        where = f"{path.name} line {n} ({r.get('value')})"
        empty = [c for c in CATALOG_COLUMNS if not (r.get(c) or "").strip()]
        if empty:
            problems.append(f"{where}: empty {', '.join(empty)}")
            continue
        try:
            kind, tol = parse_tolerance(r["tolerance"])
            row = CatalogRow(**r, c=parse_capacitance(r["capacitance"]), v=parse_voltage(r["rated_voltage"]),
                             tol_kind=kind, tol=tol)
        except ValueError as e:
            problems.append(f"{where}: {e}")
            continue
        if row.value in seen:
            problems.append(f"{where}: value appears more than once")
        seen.add(row.value)
        rows.append(row)
    if problems:
        raise ValueError("\n".join(problems))
    return rows


def choose(rows, capacitance, rated_voltage, dielectric, tolerance=None):
    """The one CatalogRow matching (capacitance F or text, rated voltage V or text, dielectric, optional tolerance
    text). ValueError for no match or an ambiguous match."""
    c = capacitance if isinstance(capacitance, (int, float)) else parse_capacitance(capacitance)
    v = rated_voltage if isinstance(rated_voltage, (int, float)) else parse_voltage(rated_voltage)
    request = f"{c:g} F, {v:g} V, {dielectric}" + (f", tolerance {tolerance}" if tolerance else "")
    found = [r for r in rows if r.dielectric == dielectric and math.isclose(r.c, c, rel_tol=1e-9)
             and math.isclose(r.v, v, rel_tol=1e-9) and (tolerance is None or tol_key(r.tolerance) == tol_key(tolerance))]
    if not found:
        raise ValueError(f"no catalog part for {request}")
    if len(found) > 1:
        raise ValueError(f"ambiguous: {len(found)} catalog parts match {request}: {', '.join(r.value for r in found)}; "
                         f"pass tolerance= one of {', '.join(sorted({r.tolerance for r in found}))}")
    return found[0]


def selection_params(row):
    """(capacitance, tolerance, rated_v) Params (SI) for one catalog row; the row's `source` is their cite."""
    frac, note = row.tolerance_fraction(), "From the manufacturer catalog (catalog.csv), not a datasheet table."
    delta = row.c * frac
    cap = Param(min=row.c - delta, typ=row.c, max=row.c + delta, unit="F", name="Capacitance", symbol="C",
                kind="electrical", scope="25C", conditions=f"Printed {row.capacitance}, {row.tolerance}",
                cite=row.source, note=note)
    tol = Param(min=-frac, max=frac, unit="1", name="Capacitance tolerance", kind="electrical", scope="25C",
                conditions=f"Printed {row.tolerance}" + (" (absolute, divided by C)" if row.tol_kind == "abs" else ""),
                cite=row.source, note=note)
    rated = Param(min=-row.v, max=row.v, unit="V", name="Rated voltage (DC)", kind="rec_op", scope="na",
                  conditions="Voltage between the two terminals (non-polarized; either polarity)", cite=row.source,
                  note=f"Printed {row.rated_voltage}; stored symmetric because the part is non-polarized.")
    return cap, tol, rated


# ---------------------------------------------------------------- part numbers

@dataclass
class Decoded:
    """A series PN decoded: the series directory, its Value, and the value/code (resistor) or catalog row."""

    pn: str
    folder: Path
    series: str  # the series Value (directory name)
    value: float = None  # ohm, resistor series
    code: str = None  # tolerance code, resistor series with options
    row: CatalogRow = None  # capacitor series


def decode(pn, root=None):
    """Decoded for an orderable PN of a series in the library; ValueError if no series makes it."""
    from .part import load, part_dirs, read_toml
    want = pn.strip().upper()
    for d in part_dirs(root):
        info = read_toml(d / "component.toml").get("part", {})
        kind = info.get("series")
        if kind == "resistor":
            part = load(d)
            if part.calc is None:
                continue
            for value, code, mpn in mpn_table(part.calc, part.pairs())[0]:
                if mpn.upper() == want:
                    return Decoded(want, d, d.name, value=value, code=code)
        elif kind == "capacitor":
            for row in read_catalog(d / info["catalog"]):
                if want in {(row.value + x).upper() for x in [info["package_default"], *info["package_alternates"]]}:
                    return Decoded(want, d, d.name, row=row)
    raise ValueError(f"{pn}: no series in parts/ makes this part number")
