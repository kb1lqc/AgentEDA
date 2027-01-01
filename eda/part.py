"""Load a part: parts/<Mfr>/<Value>/component.toml as Params in SI, with each row's review state.

A row is reviewed when its `reviewed = "<who> <YYYY-MM-DD> <hash12>"` mark carries the row's current hash
(row_hash of the [param.<key>] table without the mark). The pin table's mark lives in [pins] (hash over the [[pin]]
rows), the footprint's in [footprint] (hash over the .kicad_mod bytes). Any edit makes a mark stale, silently.
A family directory (variants.toml) holds several orderable values; load one with variant=.
"""

import dataclasses
import functools
import hashlib
import importlib.util
import json
import pickle
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import series as _series
from .param import Param
from .units import to_si

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "parts"
META = ("name", "symbol", "kind", "scope", "conditions", "cite", "note", "min_ref", "max_ref", "typ_ref", "curve", "text")
MARK_RE = re.compile(r"^(\S+) (\d{4}-\d{2}-\d{2}) ([0-9a-f]{12})\Z")
NOT_HASHED = ("verified", "reviewed")
# [part] production_status as a datasheet prints it -> its meaning. No field means "not stated", never "active".
PRODUCTION_STATUS = {"NRFND": "not recommended for new designs"}
USED = {}  # "<Value>:<key>" -> review state, for every row an analysis read in this process
TYPICAL = {}  # "<Value>:<key>" -> Param, for every row read that prints a typical value and no limit (eda.breakpoints)
SCALE = {}  # "<Value>:<key>" -> factor eda.breakpoints puts on such a row to see what fails; empty in every other run


def row_hash(table):
    """SHA-256 of a [param] table without its mark, as compact sorted JSON (the stamp ledger's hash, unchanged)."""
    t = {k: v for k, v in table.items() if k not in NOT_HASHED}
    return hashlib.sha256(json.dumps(t, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def pins_hash(pins):
    """SHA-256 of the [[pin]] list as compact sorted JSON (the ledger's pinout hash, unchanged)."""
    return hashlib.sha256(json.dumps(list(pins or []), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_hash(path):
    """SHA-256 of a file's bytes ('' when it does not exist)."""
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def mark_state(mark, current):
    """'reviewed' (mark hash = current hash), 'stale' (a mark on other content) or 'unreviewed' (none, or malformed)."""
    m = MARK_RE.match(mark) if isinstance(mark, str) else None
    if not m:
        return "unreviewed"
    return "reviewed" if current and m[3] == current[:12] else "stale"


_PARSED = {}  # sha256 of a TOML file's bytes -> its parsed tables, pickled


def read_toml(path):
    """The parsed TOML file. Each content is parsed once per process: the key is the file's bytes, read every time, so
    an edit is always seen; every call returns its own copy, so a caller may change it."""
    data = Path(path).read_bytes()
    key = hashlib.sha256(data).digest()
    if key not in _PARSED:
        _PARSED[key] = pickle.dumps(tomllib.loads(data.decode("utf-8")), pickle.HIGHEST_PROTOCOL)
    return pickle.loads(_PARSED[key])


def review_rows(folder):
    """{key: {"state", "mark", "hash", "cite", "kind"}} for everything a mark can cover in a part directory:
    each [param] key, `pins`, `footprint`, and `variant.<V>.<key>` for a family's override rows."""
    folder = Path(folder)
    data = read_toml(folder / "component.toml")
    out = {}

    def add(key, mark, h, cite="", kind="row"):
        out[key] = {"state": mark_state(mark, h), "mark": mark, "hash": h, "cite": cite, "kind": kind}

    for key, t in data.get("param", {}).items():
        add(key, t.get("reviewed"), row_hash(t), t.get("cite", ""))
    for v, table in variants_of(folder).items():
        for key, t in table.get("param", {}).items():
            add(f"variant.{v}.{key}", t.get("reviewed"), row_hash(t), t.get("cite", ""))
    add("pins", data.get("pins", {}).get("reviewed"), pins_hash(data.get("pin")), "[[pin]] table", "pins")
    fp = data.get("part", {}).get("kicad_footprint")
    add("footprint", data.get("footprint", {}).get("reviewed"), file_hash(folder / fp) if fp else "", fp or "",
        "footprint")
    return out


def _record(ref, state):
    """Remember a row an analysis read. Unreviewed is sticky across reads of the same ref."""
    if USED.get(ref) in (None, "reviewed"):
        USED[ref] = state


def _typical(p):
    """A row that prints only a typical value: remembered in TYPICAL as printed, and returned with its SCALE factor on it."""
    if p.typ is None or p.min is not None or p.max is not None or p.text is not None:
        return p
    TYPICAL.setdefault(p.ref, p)
    k = SCALE.get(p.ref)
    return p if k is None else dataclasses.replace(p, typ=p.typ * k, typ_spread=None if p.typ_spread is None else p.typ_spread * k)


def reset_used():
    USED.clear()
    TYPICAL.clear()


@dataclass
class Part:
    """A loaded part."""

    path: Path  # part directory
    info: dict  # the [part] table
    pins: list  # [[pin]] dicts
    params: dict  # key -> Param (SI), ref and review set
    calc: object  # imported calc.py module, or None
    raw: dict  # the TOML as printed; for a variant, merged with its overrides
    variant: str = None
    hidden: dict = field(default_factory=dict)  # capacitor series: key -> restriction of rows not loaded here
    selection: str = None  # capacitor series: catalog value of a select() result

    @property
    def value(self):
        return self.variant or self.info.get("value")

    def param(self, key):
        """Param for one TOML key, in SI; the read is recorded for the report. KeyError names the unknown key."""
        if key not in self.params:
            why = f" (restricted to {self.hidden[key]}: use part.select(...).part)" if key in self.hidden else ""
            raise KeyError(f"{self.value}: no parameter '{key}'{why}")
        p = self.params[key]
        _record(p.ref, p.review)
        return _typical(p)

    def review_state(self, key):
        """Review state of a param key, 'pins' or 'footprint'."""
        return review_rows(self.path)[key]["state"]

    def inputs(self, function):
        """Datasheet arguments for calc.<function>, from its INPUTS map: {arg: Param or float}.
        "key" gives the whole Param; "key.max" gives that one number as a float."""
        out = {}
        for arg, key in getattr(self.calc, "INPUTS", {}).get(function, {}).items():
            name, _, fld = key.partition(".")
            out[arg] = getattr(self.param(name), fld) if fld else self.param(name)
        return out

    def series(self, prefix):
        """{n: Param} for keys '<prefix>_<n>' (n decimal), sorted by n."""
        found = {}
        for key in self.params:
            head, _, tail = key.rpartition("_")
            if head == prefix and tail.isdigit():
                found[int(tail)] = self.param(key)
        return dict(sorted(found.items()))

    # ------------------------------------------------------------ resistor series
    def _need_resistor(self):
        if self.info.get("series") != "resistor":
            raise ValueError(f"{self.value} is not a resistor series")

    def pairs(self):
        """Sorted [(value, tolerance code)] the series allows (code None for a series without tolerance options)."""
        self._need_resistor()
        return _series.pairs(self.info, lambda k: (self.params[k].min, self.params[k].max))

    def tolerances(self):
        self._need_resistor()
        return [code for code, _, _ in _series.options(self.info)]

    def values(self, tol=None):
        """Allowed values (ohm), sorted; tol = a code restricts to the values that code allows."""
        if tol is not None and tol not in self.tolerances():
            raise ValueError(f"{self.value}: tolerance code '{tol}' is not an option ({', '.join(self.tolerances())})")
        return sorted({v for v, code in self.pairs() if tol is None or code == tol})

    def _resolve(self, value, tol):
        """The tolerance code (None for a plain series) for an allowed value; ValueError for anything else."""
        if not any(abs(value - v) <= 1e-9 * v for v in self.values(tol)):
            raise ValueError(f"{self.value}: {value:g} ohm{f' with tolerance {tol}' if tol else ''} is not allowed")
        if not self.tolerances():
            return None
        codes = [c for v, c in self.pairs() if abs(value - v) <= 1e-9 * v]
        if tol is None and len(codes) > 1:
            raise ValueError(f"{self.value}: {value:g} ohm is allowed with codes {', '.join(codes)}; pass tol")
        return tol or codes[0]

    def mpn(self, value, tol=None):
        """Orderable MPN for one allowed value (ohm), from calc.mpn."""
        code = self._resolve(value, tol)
        return self.calc.mpn(value) if code is None else self.calc.mpn(value, code)

    def tolerance(self, tol):
        """Param of a tolerance option (fraction)."""
        keys = {code: key for code, key, _ in _series.options(self.info)}
        if tol not in keys:
            raise ValueError(f"{self.value}: tolerance code '{tol}' is not an option")
        return self.param(keys[tol])

    def series_value(self, value, tol=None):
        """Param for a chosen value (ohm): typ = value, min/max from the tolerance row."""
        code = self._resolve(value, tol)
        row = self.param(self.info["series_tol"]) if code is None else self.tolerance(code)
        return Param(min=value * (1 + row.min), typ=value, max=value * (1 + row.max), unit="ohm")

    def tcr(self, value):
        """Param of the one TCR row (1/degC) whose range holds value (ohm), from [part] series_tcr."""
        self._need_resistor()
        found = [self.param(t) for t, r in _series.tcr_rows(self.info)
                 if self.params[r].min * (1 - 1e-9) <= value <= self.params[r].max * (1 + 1e-9)]
        if len(found) != 1:
            raise ValueError(f"{self.value}: {len(found)} TCR rows cover {value:g} ohm (need exactly 1)")
        return found[0]

    # ------------------------------------------------------------ capacitor series
    def catalog(self):
        if self.info.get("series") != "capacitor":
            raise ValueError(f"{self.value} is not a capacitor series")
        return _series.read_catalog(self.path / self.info["catalog"])

    def select(self, capacitance, rated_voltage, dielectric, tolerance=None):
        """One catalog part (Selection). Its .part holds the rows that apply plus capacitance, tolerance, rated_v
        (from catalog.csv, ref '<Series>[<catalog value>]:<key>', unreviewed: no mark covers catalog rows) and tc."""
        row = _series.choose(self.catalog(), capacitance, rated_voltage, dielectric, tolerance)
        params, _ = _applicable(self.raw.get("param", {}), self.path.name, dielectric, row.value)
        cap, tol, rated = _series.selection_params(row)
        for key, p in (("capacitance", cap), ("tolerance", tol), ("rated_v", rated)):
            p.ref, p.review = f"{self.value}[{row.value}]:{key}", "unreviewed"
            params[key] = p
        params["tc"] = params[self.info["tc_param"][dielectric]]
        _record(cap.ref, cap.review)
        _record(rated.ref, rated.review)
        letter, alts = self.info["package_default"], self.info["package_alternates"]
        return Selection(row=row, value=row.value, mpn=row.value + letter, alternates=[row.value + a for a in alts],
                         dielectric=dielectric, tolerance=row.tolerance, capacitance=cap, rated_voltage=rated,
                         part=dataclasses.replace(self, params=params, hidden={}, selection=row.value))

    def resolve(self, key, rails):
        """Param with absolute min/max for a row stated relative to pins (min_ref / max_ref).

        rails = {pin_name: float or Param}. Conservative: abs_min = offset_min + rail.max, abs_max = offset_max +
        rail.min. typ is dropped unless typ_ref names a rail (typ = offset + rail.typ).
        """
        p = self.param(key)
        if not (p.min_ref or p.max_ref or p.typ_ref):
            return p
        lo, hi, typ = p.min, p.max, p.typ
        if p.min_ref:
            lo = p.min + _rail(key, rails, p.min_ref).max
        if p.max_ref:
            hi = p.max + _rail(key, rails, p.max_ref).min
        if p.typ_ref:
            rail_typ = _rail(key, rails, p.typ_ref, bounds=False).typ
            typ = None if rail_typ is None or p.typ is None else p.typ + rail_typ
        elif p.min_ref or p.max_ref:
            typ = None
        return dataclasses.replace(p, min=lo, max=hi, typ=typ, min_ref=None, max_ref=None, typ_ref=None)


@dataclass
class Selection:
    """One catalog part of a capacitor series (Part.select)."""

    row: object
    value: str  # MPN without the package letter
    mpn: str
    alternates: list
    dielectric: str
    tolerance: str  # as printed
    capacitance: Param
    rated_voltage: Param
    part: Part

    def capacitance_at(self, volts, ac=None):
        """TYPICAL capacitance at `volts` DC, 25 degC, from the series' simsurfing.csv (eda.simsurfing), as a Param with typ
        only. ac: Vrms level, default the lowest held. Tolerance and temperature are not in it. ValueError when the part
        has no curve or `volts` is outside it."""
        from . import simsurfing
        p = simsurfing.capacitance_at(self.part.path, self.value, volts, ac)
        _record(p.ref, p.review)
        return _typical(p)

    def nominal_at(self, volts, ac=None):
        """capacitance_at, scaled to a part of exactly the nominal value: the one to put the tolerance on. Murata's typical curve need not start
        at the nominal value, and the tolerance is stated around the nominal, at the maker's measuring level and no bias (the curve's highest AC level)."""
        from . import simsurfing
        p, curves = self.capacitance_at(volts, ac), simsurfing.dc_curves(self.part.path, self.value)
        start = simsurfing.capacitance_at(self.part.path, self.value, 0, max(curves)).typ
        return dataclasses.replace(p, typ=p.typ * self.capacitance.typ / start,
                                   conditions=f"{p.conditions}, scaled to a part of nominal value (the curve starts at {start:.4g} F)")

    def temperature_ratio(self, temp_c, volts=0.0):
        """TYPICAL capacitance at `temp_c` degC over that at 25 degC, at `volts` DC, lowest AC level, as a Param with typ only:
        a factor for capacitance_at the same voltage. volts: 0, or a voltage the part has a curve at. ValueError outside
        the curve or when there is none."""
        from . import simsurfing
        p = simsurfing.temperature_ratio(self.part.path, self.value, temp_c, volts)
        _record(p.ref, p.review)
        return _typical(p)

    def temperature_rise(self, amps, hz):
        """TYPICAL self-heating (degC) at `amps` rms and `hz`, one of the frequencies the part has a curve at, as a Param with
        typ only. Below the first point a straight line to zero, which reads high. ValueError above the curve or without one."""
        from . import simsurfing
        p = simsurfing.temperature_rise(self.part.path, self.value, amps, hz)
        _record(p.ref, p.review)
        return _typical(p)


def _rail(key, rails, pin, bounds=True):
    if pin not in rails:
        raise ValueError(f"resolve {key}: rails has no value for '{pin}'")
    rail = rails[pin] if isinstance(rails[pin], Param) else Param(min=rails[pin], typ=rails[pin], max=rails[pin])
    if bounds and (rail.min is None or rail.max is None):
        raise ValueError(f"resolve {key}: rail '{pin}' needs both min and max")
    return rail


def _applicable(tables, value, dielectric=None, catalog_value=None):
    """({key: Param}, {key: restriction}) of a capacitor series: a row with `dielectric` or `parts` applies only to
    those; with dielectric=None and catalog_value=None only the unrestricted rows."""
    params, hidden = {}, {}
    for key, t in tables.items():
        if "dielectric" in t:
            ok, why = t["dielectric"] == dielectric, f"dielectric {t['dielectric']}"
        elif "parts" in t:
            ok, why = catalog_value in t["parts"], "parts " + ", ".join(t["parts"])
        else:
            ok, why = True, None
        if ok:
            params[key] = to_param(t, f"{value}:{key}")
        else:
            hidden[key] = why
    return params, hidden


def to_param(table, ref=None, review=None):
    """Build a Param (SI) from one [param.x] TOML table."""
    unit = table.get("unit", "")
    values = {f: to_si(table[f], unit)[0] for f in ("min", "typ", "max") if f in table}
    base = to_si(0, unit)[1]
    if "tol_pct" in table:  # DS prints "typ, -10 % / +10 %": min and max follow from typ
        if "typ" not in values or "min" in values or "max" in values:
            raise ValueError("tol_pct needs typ and no min/max")
        lo, hi = table["tol_pct"]
        values["min"], values["max"] = sorted([values["typ"] * (1 + lo / 100), values["typ"] * (1 + hi / 100)])
    if table.get("sym"):  # DS printed an unsigned bound for a +/- quantity
        if "max" not in values or "min" in values:
            raise ValueError("sym = true needs max and no min")
        values["min"] = -values["max"]
    if table.get("typ_pm") or (table.get("sym") and "typ" in values):  # "+/-X" in the TYP column
        values["typ_spread"], values["typ"] = abs(values["typ"]), 0.0
    meta = {k: table[k] for k in META if k in table}
    if review is None:
        review = mark_state(table.get("reviewed"), row_hash(table))
    return Param(unit=base, **values, **meta, ref=ref, review=review)


def load_calc(path):
    """Import calc.py from a file path. Returns the module."""
    spec = importlib.util.spec_from_file_location("calc_" + path.parent.name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _record_rows(part):
    """Wrap each function calc.ROWS names, so that calling it records the component.toml rows whose numbers it holds
    in its code (a printed formula, a table value as a constant) like Part.param does."""
    for name, keys in getattr(part.calc, "ROWS", {}).items():
        def wrap(fn, keys):
            @functools.wraps(fn)
            def call(*args, **kwargs):
                for key in keys:
                    part.param(key)
                return fn(*args, **kwargs)
            return call
        setattr(part.calc, name, wrap(getattr(part.calc, name), keys))


def variants_of(folder):
    """The [variant.<Value>] tables of a family directory's variants.toml ({} for a plain part)."""
    f = Path(folder) / "variants.toml"
    return read_toml(f).get("variant", {}) if f.exists() else {}


def merge_variant(raw, variants, name):
    """component.toml data for one variant: shared rows that apply (no `variants` list, or it names this one), then
    the variant's own [variant.<name>.param.<key>] rows replace or extend them; [part] overridden, value = name."""
    if name not in variants:
        raise ValueError(f"unknown variant '{name}'; variants: {', '.join(sorted(variants))}")
    own = variants[name]
    part = {**raw.get("part", {}), **{k: v for k, v in own.items() if k != "param"}, "value": name}
    params = {k: {x: y for x, y in t.items() if x != "variants"} for k, t in raw.get("param", {}).items()
              if name in t.get("variants", [name])}
    params.update(own.get("param", {}))
    return {**raw, "part": part, "param": params}


def production_warning(info):
    """'NRFND: not recommended for new designs (<cite>)' for a [part] table with a production_status, else None."""
    status = info.get("production_status")
    return status and f"{status}: {PRODUCTION_STATUS.get(status, 'unknown status')} ({info.get('production_status_cite')})"


def part_dirs(root=None):
    """Every part directory (holding component.toml), sorted."""
    return sorted(p.parent for p in ((Path(root) if root else ROOT) / "parts").glob("*/*/component.toml"))


def block_parts(topo):
    """Names of the library parts a block's topology.toml relies on: its roles' parts, and the [external] parts whose rows its
    analysis reads across the ports (eda.roles)."""
    return {r["part"] for r in topo.get("role", {}).values() if r.get("part")} | set(topo.get("external", {}))


def find(name, root=None):
    """(directory, variant or None) for 'Mfr/Value', 'Value', a variant Value or a directory path."""
    path = Path(name)
    if (path / "component.toml").is_file():
        return path, None
    for d in part_dirs(root):
        if name in (d.name, f"{d.parent.name}/{d.name}"):
            return d, None
        if path.name in variants_of(d):
            return d, path.name
    raise FileNotFoundError(f"no part or variant '{name}' under parts/")


def load(name, root=None, variant=None):
    """Load a part by 'Mfr/Value', 'Value', variant Value or directory. A family needs a variant."""
    path, found = find(name, root)
    variant = variant or found
    raw = read_toml(path / "component.toml")
    variants = variants_of(path)
    if variants and variant is None:
        raise ValueError(f"{path.name} is a family; load it with variant= one of: {', '.join(sorted(variants))}")
    if variants:
        raw = merge_variant(raw, variants, variant)
    own = variants.get(variant, {}).get("param", {}) if variant else {}

    def ref(key):  # "<directory>:<review key>", the name review_rows and eda.review mark use
        return f"{path.name}:variant.{variant}.{key}" if key in own else f"{path.name}:{key}"

    if raw.get("part", {}).get("series") == "capacitor":
        params, hidden = _applicable(raw.get("param", {}), path.name)
    else:
        params, hidden = {k: to_param(t, ref(k)) for k, t in raw.get("param", {}).items()}, {}
    calc = load_calc(path / "calc.py") if (path / "calc.py").exists() else None
    part = Part(path, raw.get("part", {}), raw.get("pin", []), params, calc, raw, variant=variant, hidden=hidden)
    _record_rows(part)
    return part


def set_mark(folder, key, mark):
    """Write `reviewed = "<mark>"` into the table `key` covers ([param.<key>], [pins], [footprint], or a family's
    [variant.<V>.param.<key>] in variants.toml), replacing an earlier mark. The file is edited as text, so comments
    and layout stay; the result is re-read and must differ only in that one mark."""
    return set_marks(folder, {key: mark})


def _mark_target(folder, key):
    """(file, header line, path of keys in the parsed TOML) of the table a mark for `key` goes into."""
    if key.startswith("variant."):
        _, v, k = key.split(".", 2)
        file = folder / "variants.toml"
        quoted = f'[variant."{v}".param.{k}]'               # TOML quotes a variant name with a dash or a dot
        plain = file.is_file() and quoted not in file.read_text(encoding="utf-8").split("\n")
        return file, f"[variant.{v}.param.{k}]" if plain else quoted, ("variant", v, "param", k)
    if key in ("pins", "footprint"):
        return folder / "component.toml", f"[{key}]", (key,)
    return folder / "component.toml", f"[param.{key}]", ("param", key)


def set_marks(folder, marks):
    """set_mark for several keys at once ({key: mark}): each file is edited once in memory, re-read, checked to
    differ only in those marks, then written. Any problem raises before a file is written (component.toml is checked
    before variants.toml is written, so a failure leaves both files as they were). Returns the parsed
    component.toml."""
    folder = Path(folder)
    by_file = {}
    for key, mark in marks.items():
        file, header, path = _mark_target(folder, key)
        by_file.setdefault(file, []).append((key, header, path, mark))
    texts = {}
    for file, items in by_file.items():
        before = read_toml(file)
        lines = file.read_text(encoding="utf-8").split("\n")
        heads = {}
        for i, ln in enumerate(lines):
            if ln.lstrip().startswith("["):
                heads.setdefault(ln.strip(), []).append(i)
        inserts, appends = {}, []
        for key, header, path, mark in items:
            line = f'reviewed = "{mark}"'
            at = heads.get(header, [])
            if len(at) > 1:
                raise ValueError(f"{file}: {header} appears {len(at)} times")
            if not at:
                if key not in ("pins", "footprint"):
                    raise KeyError(f"{file}: no {header} table")
                appends += ["", header, line]
                continue
            end = next((j for j in range(at[0] + 1, len(lines)) if lines[j].startswith("[")), len(lines))
            old = [j for j in range(at[0] + 1, end) if re.match(r"\s*reviewed\s*=", lines[j])]
            if old:
                lines[old[0]] = line
            else:
                inserts[at[0]] = line
        out = []
        for i, ln in enumerate(lines):
            out.append(ln)
            if i in inserts:
                out.append(inserts[i])
        if appends:
            while out and out[-1] == "":
                out.pop()
            out += appends + [""]
        text = "\n".join(out)

        def strip(d, p):
            for k in p[:-1]:
                d = d[k]
            d[p[-1]].pop("reviewed", None)

        expect, got = before, tomllib.loads(text)
        for key, header, path, mark in items:
            if key in ("pins", "footprint") and key not in expect:
                expect[key] = {}
            strip(expect, path)
            strip(got, path)
        if got != expect:
            raise ValueError(f"{file}: writing the marks for {', '.join(k for k, *_ in items)} would change more "
                             "than the marks")
        texts[file] = text
    for file in sorted(texts, key=lambda f: f.name != "component.toml"):
        file.write_text(texts[file], encoding="utf-8")
    return read_toml(folder / "component.toml")
