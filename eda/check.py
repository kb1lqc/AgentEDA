"""Structural checks of parts/<Mfr>/<Value>/: python -m eda.check [part dirs or Values...]

Prints one line per problem, then `PASS` or `FAIL` with counts; exit 1 on any error. A missing datasheet file is
not a problem (PDFs are not committed); an empty datasheet_url is counted as an open item, not an error. A block role
whose part has a [part] production_status (NRFND) gives a WARNING line, which is no error either.
"""

import ast
import inspect
import re
import sys
from pathlib import Path

from . import kicad, ratings, resistor, series, simsurfing
from .part import (MARK_RE, PRODUCTION_STATUS, ROOT, load_calc, merge_variant, part_dirs, read_toml, variants_of)
from .units import to_si

PART_FIELDS = ["value", "mpn", "manufacturer", "description", "category", "package", "datasheet_url",
               "datasheet_rev", "datasheet_date", "kicad_symbol", "kicad_footprint", "step"]
PIN_FIELDS = ["number", "name", "type", "function", "cite"]
PARAM_FIELDS = ["name", "kind", "scope", "unit", "conditions", "cite"]
PIN_TYPES = {"input", "output", "bidirectional", "tri_state", "passive", "free", "unspecified", "power_in",
             "power_out", "open_collector", "open_emitter", "no_connect"}
KINDS = {"abs_max", "rec_op", "electrical", "thermal", "mechanical"}
SCOPES = {"25C", "full", "partial", "na"}
KICAD_SYMBOL_MIN_VERSION = 20251024  # KiCad 10 symbol format
# DS p.<printed page>, ... | DS PDF p.<n>, ... ; a second source sheet may be named in parentheses after the page.
CITE_RE = re.compile(r"^DS (?:PDF )?p\.\d+(?:-\d+)?(?: \([^()]+\))?, \S")


def check_part(info, folder, family=False):
    """[part]: required fields, value == directory, files exist, datasheet URL form."""
    out = [f"[part] missing '{f}'" for f in PART_FIELDS
           if f not in info and f != "datasheet_url" and not (f == "mpn" and (family or info.get("series")))]
    if "category" in info:
        from .kicad import GROUPS, known_group
        if known_group(info["category"]) is None:
            out.append(f"[part] category '{info['category']}' names no library group; use a snake_case kind that "
                       f"contains a group word ({', '.join(GROUPS)}; e.g. mosfet, resistor_thin_film, "
                       "capacitor_mlcc, inductor_power, current_sense_amplifier, misc_<kind>)")
    if info.get("value", folder.name) != folder.name:
        out.append(f"[part] value '{info['value']}' differs from directory '{folder.name}'")
    for f in ("kicad_symbol", "kicad_footprint"):
        if f in info and not (folder / info[f]).exists():
            out.append(f"{f} file not found: {info[f]}")
    if info.get("step", "none") not in ("embedded", "none") and not (folder / info["step"]).exists():
        out.append(f"step file not found: {info['step']}")
    url = info.get("datasheet_url", "")
    if url and not str(url).startswith(("http://", "https://")):
        out.append(f"datasheet_url must start with http:// or https:// (got '{url}')")
    return out + check_production(info)


def check_production(info):
    """production_status: a known printed status, with its cite. Absent means the datasheet states none."""
    status, cite = info.get("production_status"), info.get("production_status_cite")
    if status is None and cite is None:
        return []
    out = []
    if status not in PRODUCTION_STATUS:
        out.append(f"[part] production_status '{status}' is not one of {', '.join(PRODUCTION_STATUS)}; leave the field out "
                   "when the datasheet states none")
    if not CITE_RE.match(str(cite or "")):
        out.append(f"[part] production_status_cite '{cite}' is not 'DS p.<n>, <table>, <row>'")
    return out


def check_pins(pins):
    numbers = [str(p.get("number")) for p in pins]
    out = [f"pin {n}: number appears more than once" for n in sorted({n for n in numbers if numbers.count(n) > 1})]
    for i, pin in enumerate(pins):
        label = f"pin {pin.get('number', f'#{i + 1}')}"
        out += [f"{label}: missing '{f}'" for f in PIN_FIELDS if not pin.get(f)]
        if pin.get("type") and pin["type"] not in PIN_TYPES:
            out.append(f"{label}: unknown type '{pin['type']}'")
        if pin.get("cite") and not CITE_RE.match(pin["cite"]):
            out.append(f"{label}: cite '{pin['cite']}' is not 'DS p.<n>, <table>, <row>'")
    return out


def check_param(key, t, pin_names=()):
    """One [param.key] table: fields, kind, scope, cite, numbers or text, refs, units and min <= typ <= max."""
    label = f"param {key}"
    out = [f"{label}: missing '{f}'" for f in PARAM_FIELDS if f not in t or (f == "cite" and not t[f])]
    if "kind" in t and t["kind"] not in KINDS:
        out.append(f"{label}: kind '{t['kind']}' not one of {sorted(KINDS)}")
    if "scope" in t and t["scope"] not in SCOPES:
        out.append(f"{label}: scope '{t['scope']}' not one of {sorted(SCOPES)}")
    if t.get("cite") and not CITE_RE.match(t["cite"]):
        out.append(f"{label}: cite '{t['cite']}' is not 'DS p.<n>, <table>, <row>'")
    if "reviewed" in t and not MARK_RE.match(str(t["reviewed"])):
        out.append(f"{label}: reviewed mark '{t['reviewed']}' is not '<who> <YYYY-MM-DD> <hash12>'")
    if any(f in t for f in ("min", "typ", "max")) == ("text" in t):
        out.append(f"{label}: needs either min/typ/max or text, not both and not neither")
    if t.get("sym") and ("max" not in t or "min" in t):
        out.append(f"{label}: sym = true needs max and no min")
    if "tol_pct" in t:
        tol = t["tol_pct"]
        if not (isinstance(tol, list) and len(tol) == 2 and all(isinstance(x, (int, float)) for x in tol)
                and tol[0] <= tol[1] and "typ" in t and "min" not in t and "max" not in t):
            out.append(f"{label}: tol_pct must be [lo, hi] with lo <= hi, with typ and no min/max")
    k, s = re.search(r"_(\d+)$", key), re.search(r"_(\d+)$", t.get("symbol", ""))
    if k and s and int(k[1]) != int(s[1]):
        out.append(f"{label}: key suffix {int(k[1])} != symbol suffix {int(s[1])}")
    for f in ("min_ref", "max_ref", "typ_ref"):
        if f in t and t[f] not in pin_names:
            out.append(f"{label}: {f} '{t[f]}' is not a [[pin]] name")
    try:
        v = {f: to_si(t[f], t.get("unit", ""))[0] for f in ("min", "typ", "max") if f in t}
        to_si(0, t.get("unit", ""))
    except ValueError as e:
        return out + [f"{label}: {e}"]
    if not ({"tol_pct", "min_ref", "max_ref", "typ_ref"} & set(t)):
        if t.get("sym") and "max" in v:
            v["min"] = -v["max"]
        if t.get("typ_pm") and "typ" in v:
            v["typ"] = 0.0
        vals = [v[f] for f in ("min", "typ", "max") if f in v]
        if vals != sorted(vals):
            out.append(f"{label}: min <= typ <= max violated ({vals} in SI)")
    return out


def check_kicad(pins, info, folder):
    """[[pin]] table == symbol pins (number, name, type); every pin number has a footprint pad."""
    out = []
    sym, fp = folder / info.get("kicad_symbol", "-"), folder / info.get("kicad_footprint", "-")
    if sym.is_file():
        version = kicad.symbol_version(sym)
        if version is None or version < KICAD_SYMBOL_MIN_VERSION:
            out.append(f"{sym.name}: symbol format {version} is older than KiCad 10 ({KICAD_SYMBOL_MIN_VERSION}); "
                       "run kicad-cli sym upgrade --force")
        symbol = {num: (name, typ) for num, name, typ in kicad.symbol_pins(sym)}
        toml = {str(p.get("number")): (p.get("name"), p.get("type")) for p in pins}
        out += [f"pin {n}: in [[pin]] but not in the symbol" for n in sorted(toml.keys() - symbol.keys())]
        out += [f"pin {n}: in the symbol ({symbol[n][0]}) but not in [[pin]]" for n in sorted(symbol.keys() - toml.keys())]
        for n in sorted(toml.keys() & symbol.keys()):
            if toml[n] != symbol[n]:
                out.append(f"pin {n}: [[pin]] {toml[n]} != symbol {symbol[n]}")
    if fp.is_file():
        out += [f"pin {n}: no footprint pad with that number"
                for n in sorted({str(p.get("number")) for p in pins} - kicad.footprint_pads(fp))]
    return out


def check_land(land, params):
    """[land] maps a measured quantity to the row that gives it (eda.kicad.land_check); tol is mm >= 0."""
    out = []
    for q, v in (land or {}).items():
        if q == "tol":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                out.append("[land] tol must be a number of mm >= 0")
            continue
        if q == "holes":
            if not isinstance(v, dict) or not v:
                out.append("[land.holes] must map land rows to what they measure")
                continue
            for k, spec in v.items():
                words = spec.split() if isinstance(spec, str) else []
                if not words or words[0] not in kicad.HOLE_FORMS:
                    out.append(f'[land.holes] {k} = {spec!r}: not "drill <sel>", "x|y <sel>", "x|y <sel> <sel>" or "x|y pitch <sel>"')
                elif not isinstance(params.get(k), dict):
                    out.append(f"[land.holes] {k}: no [param.{k}]")
                elif params[k].get("unit", "") != "mm" or not ("typ" in params[k] or {"min", "max"} <= set(params[k])):
                    out.append(f'[land.holes] {k}: the row needs unit "mm" and typ or min and max')
            continue
        if q not in kicad.QUANTITIES:
            out.append(f"[land] {q}: not one of {', '.join(kicad.QUANTITIES)}")
            continue
        keys = [v] if isinstance(v, str) else v
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
            out.append(f"[land] {q}: must name a row or a non-empty list of rows")
            continue
        for k in keys:
            if not isinstance(params.get(k), dict):
                out.append(f'[land] {q} = "{k}": no [param.{k}]')
            elif params[k].get("unit", "") != ("" if q in kicad.UNITLESS else "mm") or not (
                    "typ" in params[k] or {"min", "max"} <= set(params[k])):
                out.append(f'[land] {q} = "{k}": the row needs unit "{"" if q in kicad.UNITLESS else "mm"}" and typ or min and max')
    return out


def check_calc(folder, params, check_inputs=True):
    """calc.py: imports only math, EXAMPLES reproduce, INPUTS name real functions, arguments and rows, ROWS names real
    functions and rows."""
    path = folder / "calc.py"
    if not path.exists():
        return []
    out = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
            [node.module or "."] if isinstance(node, ast.ImportFrom) else []
        out += [f"calc.py imports '{n}'; only math is allowed" for n in names if n.split(".")[0] != "math"]
    try:
        calc = load_calc(path)
    except Exception as e:
        return out + [f"calc.py fails to import: {e}"]
    for fname, kwargs, expected, tol, cite in getattr(calc, "EXAMPLES", []):
        try:
            got = getattr(calc, fname)(**kwargs)
        except Exception as e:
            out.append(f"example {fname}{kwargs}: {type(e).__name__}: {e}")
            continue
        if abs(got - expected) > (tol if expected == 0 else tol * abs(expected)):
            out.append(f"example {fname}{kwargs}: got {got:.6g}, expected {expected:.6g} [{cite}]")
    for fname, args in (getattr(calc, "INPUTS", {}) if check_inputs else {}).items():
        fn = getattr(calc, fname, None)
        if not callable(fn):
            out.append(f"INPUTS: function '{fname}' does not exist")
            continue
        for arg, key in args.items():
            name, _, fld = key.partition(".")
            if arg not in inspect.signature(fn).parameters:
                out.append(f"INPUTS: {fname} has no argument '{arg}'")
            if name not in params:
                out.append(f"INPUTS: {fname}.{arg} -> unknown param '{name}'")
            elif fld and not (fld in params[name] or ("tol_pct" in params[name] and fld in ("min", "max"))):
                out.append(f"INPUTS: {fname}.{arg} -> '{key}': the row gives no {fld}")
    for fname, keys in (getattr(calc, "ROWS", {}) if check_inputs else {}).items():
        if not callable(getattr(calc, fname, None)):
            out.append(f"ROWS: function '{fname}' does not exist")
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
            out.append(f"ROWS: {fname} must name a non-empty list of rows")
            continue
        out += [f"ROWS: {fname} -> unknown param '{k}'" for k in keys if k not in params]
    return out


def check_series(info, pins, params, folder):
    """Resistor series: fields, named rows, calc.mpn over every allowed value, one TCR row per value.
    Capacitor series: catalog.csv parses, tc_param rows exist, row restrictions name catalog values."""
    kind = info.get("series")
    if kind == "capacitor":
        try:
            rows = series.read_catalog(folder / info.get("catalog", "catalog.csv"))
        except (OSError, ValueError) as e:
            return [f"catalog: {e}"]
        out = [f"[part] capacitor series needs '{f}'" for f in ("catalog", "tc_param", "package_default",
                                                               "package_alternates") if f not in info]
        out += [f"[part] tc_param.{d} = '{k}' is not a param key" for d, k in info.get("tc_param", {}).items()
                if k not in params]
        values = {r.value for r in rows}
        for key, t in params.items():
            out += [f"param {key}: parts names '{v}', not in the catalog" for v in t.get("parts", []) if v not in values]
        return out
    if kind != "resistor":
        return [f"[part] series = '{kind}': only resistor and capacitor are supported"]
    out = [f"[part] series needs '{f}'" for f in ("value_param", "e_series", "series_power") if f not in info]
    if ("series_tol" in info) == ("series_tolerances" in info):
        out.append("[part] needs exactly one of series_tol and series_tolerances")
    if any(n not in series.E_SERIES for n in info.get("e_series", [])):
        out.append(f"[part] e_series must list names from {sorted(series.E_SERIES)}")
    out += [f"[part] series names row '{k}', which does not exist" for k in sorted(series.series_keys(info))
            if k not in params]
    if out:
        return out
    calc = load_calc(folder / "calc.py") if (folder / "calc.py").exists() else None
    if not callable(getattr(calc, "mpn", None)):
        return ["a resistor series needs calc.py with mpn(value[, code])"]

    def bounds(key):
        return tuple(to_si(params[key][f], params[key]["unit"])[0] for f in ("min", "max"))

    pair_list = series.pairs(info, bounds)
    out = series.mpn_table(calc, pair_list)[1]
    spans = [bounds(r) for _, r in series.tcr_rows(info)]
    for v in sorted({v for v, _ in pair_list}) if spans else []:
        n = sum(lo * (1 - 1e-9) <= v <= hi * (1 + 1e-9) for lo, hi in spans)
        if n != 1:
            out.append(f"[part] series_tcr: {n} TCR rows cover {v:g} ohm (need exactly 1)")
    return out


def check_folder(folder):
    """All problems of one part directory, as strings."""
    folder = Path(folder)
    try:
        data, variants = read_toml(folder / "component.toml"), variants_of(folder)
    except (OSError, ValueError) as e:
        return [f"component.toml or variants.toml unreadable: {e}"]
    info, pins, params = data.get("part", {}), data.get("pin", []), data.get("param", {})
    names = {p.get("name") for p in pins}
    out = check_part(info, folder, family=bool(variants)) + check_pins(pins)
    for key, t in params.items():
        out += check_param(key, t, names)
    for table in ("pins", "footprint"):
        mark = data.get(table, {}).get("reviewed")
        if mark is not None and not MARK_RE.match(str(mark)):
            out.append(f"[{table}] reviewed mark '{mark}' is not '<who> <YYYY-MM-DD> <hash12>'")
    out += check_kicad(pins, info, folder) + check_land(data.get("land"), params) + ratings.check(folder)
    if info.get("series"):
        out += check_series(info, pins, params, folder)
        if simsurfing.applies(info) and not any(p.startswith("catalog: ") for p in out):
            out += simsurfing.check_folder(folder, info)
    if folder.name in resistor.SERIES:
        out += resistor.problems(folder)
    out += check_calc(folder, params, check_inputs=not variants)
    for key, t in params.items():
        out += [f"param {key}: variants names unknown variant '{v}'" for v in t.get("variants", []) if v not in variants]
    for name, own in sorted(variants.items()):
        merged = merge_variant(data, variants, name)
        found = [f"must set its own {f}" for f in ("mpn", "alternates", "temp_grade") if f not in own]
        found += check_production(own)
        for key, t in own.get("param", {}).items():
            found += check_param(key, t, names)
        found += check_calc(folder, merged["param"])
        out += [f"variant {name}: {m}" for m in found]
    return out


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    from .part import find
    folders = [find(a)[0] for a in args] if args else part_dirs()
    errors, open_items, warnings = 0, 0, 0
    for folder in folders:
        problems = check_folder(folder)
        info = read_toml(folder / "component.toml").get("part", {})
        open_items += not info.get("datasheet_url")
        for p in problems:
            print(f"{folder.relative_to(ROOT)}: {p}")
        errors += len(problems)
    from . import roles
    blocks = [] if args else roles.blocks()
    for b in blocks:
        for p in roles.check(b)[1]:
            print(f"{b.relative_to(ROOT)}: {p}")
            errors += 1
        for w in roles.production_warnings(b):
            print(f"WARNING: {b.name}: {w}")
            warnings += 1
    for name in [] if args else sorted(set(resistor.SERIES) - {f.name for f in folders}):
        print(f"eda.resistor: series {name} is not in parts/")
        errors += 1
    pdfs = sorted(p for p in (ROOT / "parts").rglob("*") if p.suffix.lower() == ".pdf")
    for p in pdfs:
        print(f"{p.relative_to(ROOT)}: datasheet PDFs are never committed; keep them in docs/datasheets/")
    errors += len(pdfs)
    verdict = "PASS" if errors == 0 and folders else "FAIL"
    print(f"{verdict}: {len(folders)} parts, {f'{len(blocks)} blocks, ' if blocks else ''}{errors} errors, {f'{warnings} warnings, ' if warnings else ''}{open_items} without datasheet_url (open items)")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
