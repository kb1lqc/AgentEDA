"""Worst-case factor of a Panasonic chip resistor, new, soldered and aged, from the rows of its series.

    python -m eda.resistor show <PN> <t_lo> <t_hi>
        The three windows of one part number in ohm and percent for a resistor at t_lo to t_hi (degC, the temperature of
        the resistor itself: add its self-heating), every term in them with its row, review state and cite, and the
        five other performance tests, which are not in any window.
    python -m eda.resistor check
        Offline: every series in scope has each row a window needs, once, in the expected unit, symmetric and with a cite.
        One line per series, then PASS or FAIL (exit 1). eda.check runs the same test.

    window("ERA-3AEB", 0, 70, "aged").factor      a Param: R / R_nominal, typ = 1, min and max the worst case

Stages, each holding the one before it:
    new        (1 +/- tol)(1 +/- TCR x (t - t_ref))
    soldered   + the soldering heat test limit
    aged       + the endurance test limit: the change allowed after a test of the hours, temperature and load its row
               states. It says nothing about a longer time or another load.
The performance tests are separate tests, so they are never all added: the other five are returned beside the window
(Window.others), not in it. The test limits are added; each is printed as a change (delta R) in its test, so multiplying
them would put the maximum slightly higher. t_ref is the temperature the tolerance row states for its resistance
measurement: from there on only the TCR moves the value.

In scope are the series of SERIES only. Another resistor is refused with a ValueError, WSK because its test limits add a
fixed resistance to the percentage, which no factor for every value can hold. So are a temperature outside the category
temperature row, a missing or doubled row and an unexpected unit. No datasheet number is written in this file.
"""

import re
import sys
from dataclasses import dataclass

from . import part as _part
from . import series
from .param import Param
from .part import ROOT
from .wca import wca

SERIES = ("ERA-2AEB", "ERA-3AEB", "ERA-6AEB", "ERJ-2RKF", "ERJ-3EKF", "ERJ-6ENF", "ERJ-8ENF")
STAGES = ("new", "soldered", "aged")
OTHER_TESTS = {"perf_overload": "overload test limit", "perf_rapid_change": "rapid change of temperature test limit",
               "perf_high_temp_exposure": "high temperature exposure test limit",
               "perf_damp_heat": "damp heat test limit", "perf_load_life_humidity": "load life in humidity test limit"}
T_REF = re.compile(r"Resistance measured at ([+-]?\d+(?:\.\d+)?) degC")
HOURS = re.compile(r"\b\d+ h\b")


@dataclass
class Term:
    """One datasheet row of a window, or beside it. param has the limits as fractions (TCR: per degC)."""

    name: str
    key: str
    stage: str  # the first stage that holds it; None: in no window
    param: Param

    @property
    def ref(self):
        return self.param.ref

    @property
    def cite(self):
        return self.param.cite

    @property
    def review(self):
        return self.param.review

    @property
    def conditions(self):
        return self.param.conditions


@dataclass
class Window:
    factor: Param  # R / R_nominal; keeps its function and inputs (eda.wca), so eda.report can rank the terms
    stage: str
    terms: list  # the Terms in the factor
    others: list  # the Terms of the other performance tests, not in the factor
    t_ref: float  # degC, where the tolerance holds and the TCR term is zero


def _in_scope(p):
    name = p.path.name
    fixed = [k for k, v in p.params.items() if k.startswith("perf_") and v.unit == "ohm"]
    if fixed:
        raise ValueError(f"{name}: its performance limits add a fixed resistance ({name}:{fixed[0]}) to the percentage, so "
                         "no factor holds for every value; eda.resistor covers " + ", ".join(SERIES))
    if name not in SERIES:
        raise ValueError(f"{name}: not a series eda.resistor covers ({', '.join(SERIES)})")


def _one(p, prefix):
    keys = [k for k in p.params if k.startswith(prefix)]
    if len(keys) != 1:
        raise ValueError(f"{p.path.name}: {len(keys)} rows {prefix}* ({', '.join(keys) or 'none'}), need exactly 1")
    return keys[0]


def _row(p, key, unit, symmetric=True):
    """The row's Param, read without recording it as used; ValueError when it cannot carry a window."""
    q, name = p.params.get(key), f"{p.path.name}:{key}"
    if q is None:
        raise ValueError(f"{name}: no such row")
    if q.unit != unit:
        raise ValueError(f"{name}: unit is '{q.unit}' in SI, need '{unit}'")
    if q.min is None or q.max is None:
        raise ValueError(f"{name}: needs min and max")
    if symmetric and not (q.max > 0 and q.min == -q.max):
        raise ValueError(f"{name}: not symmetric ({q.min:g} to {q.max:g})")
    if not q.cite:
        raise ValueError(f"{name}: no cite")
    return q


def _rows(p):
    """(terms, others, category temperature row, t_ref) of a series; ValueError names the first row that is not usable."""
    _in_scope(p)
    tcr, endurance = _one(p, "tcr_"), _one(p, "perf_endurance_")
    terms = [Term("tolerance", "tol", "new", _row(p, "tol", "1")),
             Term("temperature coefficient", tcr, "new", _row(p, tcr, "1/degC")),
             Term("soldering heat test limit", "perf_soldering_heat", "soldered", _row(p, "perf_soldering_heat", "1")),
             Term("endurance test limit", endurance, "aged", _row(p, endurance, "1"))]
    others = [Term(name, key, None, _row(p, key, "1")) for key, name in OTHER_TESTS.items()]
    ref = T_REF.search(str(terms[0].conditions))
    if not ref:
        raise ValueError(f"{p.path.name}:tol: conditions do not state 'Resistance measured at <t> degC'")
    if not HOURS.search(str(terms[3].conditions)):
        raise ValueError(f"{p.path.name}:{endurance}: conditions do not state the hours of the test")
    if not callable(getattr(p.calc, "resistance_worst", None)):
        raise ValueError(f"{p.path.name}: calc.py has no resistance_worst")
    return terms, others, _row(p, "category_temp", "degC", symmetric=False), float(ref[1])


def _load(name, root=None):
    try:
        return _part.load(name, root)
    except FileNotFoundError as e:
        raise ValueError(str(e)) from None


def window(part, t_lo, t_hi, stage):
    """Window of a series (its name, or a loaded Part) with the resistor at t_lo to t_hi, degC. Only the rows in the
    factor are recorded as read (eda.part.USED)."""
    p = part if isinstance(part, _part.Part) else _load(part)
    if stage not in STAGES:
        raise ValueError(f"stage '{stage}' is not one of {', '.join(STAGES)}")
    terms, others, cat, t_ref = _rows(p)
    if not cat.min <= t_lo <= t_hi <= cat.max:
        raise ValueError(f"{p.path.name}: {t_lo:g} to {t_hi:g} degC is not a range inside the category temperature "
                         f"range, {cat.min:g} to {cat.max:g} degC ({cat.ref})")
    terms = [t for t in terms if STAGES.index(t.stage) <= STAGES.index(stage)]
    rows = {t.key: p.param(t.key) for t in terms}
    tcr = terms[1].key

    def factor(t_c, **x):
        first = p.calc.resistance_worst(1.0, x.pop("tol"), x.pop(tcr), t_c, t_ref)
        return first + sum(x.values())

    f = wca(factor, unit="1", t_c=Param(min=t_lo, max=t_hi, unit="degC"), **rows)
    f.typ = 1.0
    return Window(f, stage, terms, others, t_ref)


def problems(folder):
    """Why no window can be computed for the series in this directory: [] or one text."""
    try:
        _rows(_load(folder))
    except (ValueError, KeyError) as e:
        return [f"eda.resistor: {e}"]
    return []


def check(root=ROOT):
    """(exit code, lines) for every series in scope."""
    dirs, lines, bad = {d.name: d for d in _part.part_dirs(root)}, [], 0
    for name in SERIES:
        found = problems(dirs[name]) if name in dirs else ["not in parts/"]
        lines += [f"{name} | FAIL | {f}" for f in found] or [f"{name} | OK | every row of the three windows"]
        bad += bool(found)
    return int(bool(bad)), lines + [f"{'FAIL' if bad else 'PASS'}: {len(SERIES)} series, {bad} FAIL"]


def _term_line(t):
    unit = "ppm/degC" if t.param.unit == "1/degC" else "%"
    size = t.param.max * (1e6 if unit == "ppm/degC" else 100)
    return f"  {t.name} | +/-{size:.6g} {unit} | {t.ref} | {t.review} | {t.conditions} | {t.cite}"


def show(pn, t_lo, t_hi, root=None):
    """The lines of `show`."""
    d = series.decode(pn, root)
    p = _load(d.folder)
    w = {s: window(p, t_lo, t_hi, s) for s in STAGES}
    lines = [f"{d.pn} | {d.series} | {d.value:g} ohm | resistor at {t_lo:g} to {t_hi:g} degC"]
    warn = _part.production_warning(p.info)
    lines += [f"{d.pn} | WARNING | {warn}"] if warn else []
    for s in STAGES:
        f = w[s].factor
        lines.append(f"{s} | {d.value * f.min:.7g} to {d.value * f.max:.7g} ohm | {(f.min - 1) * 100:+.4f} % to "
                     f"{(f.max - 1) * 100:+.4f} % | factor {f.min:.6f} to {f.max:.6f}")
    for s in STAGES:
        lines += [f"{s} adds:"] + [_term_line(t) for t in w["aged"].terms if t.stage == s]
    lines += ["not in any window (separate tests):"] + [_term_line(t) for t in w["aged"].others]
    return lines


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args == ["check"]:
        rc, lines = check()
    elif len(args) == 4 and args[0] == "show":
        try:
            rc, lines = 0, show(args[1], float(args[2]), float(args[3]))
        except ValueError as e:
            rc, lines = 1, [f"FAIL: {e}"]
    else:
        print(__doc__)
        return 2
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    sys.exit(main())
