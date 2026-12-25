"""A part's key ratings as KiCad symbol fields, each read from one cited row.

A part names its rating rows in a [ratings] table of component.toml: field name -> row key ("p70"), one column of a
row ("rds_on_10v.max"), or, in a capacitor series, a table by dielectric ({ X7R = "op_temp_x7r", C0G = "..." }).
Series orderables add their own fields: a resistor's tolerance (its tolerance code) and TCR (the row whose range holds
its value); a capacitor's capacitance, tolerance and rated voltage (its catalog.csv row: no mark covers catalog rows,
so they are unreviewed) and dielectric with its temperature characteristic (tc_param). In a family a field may name a row
that every variant carries in variants.toml: each variant's symbol shows its own, the family's symbol leaves it out.

A field's text is the row as printed ("0.1 W", "-55 to 155 °C", "±1 %", or the row's text), with no review state:
the symbol's Lifecycle field says how far the part is, and the review state of each row lives in the part
(eda.review). The "Ratings source" field gives each field's cite.
"""

from pathlib import Path

from .part import merge_variant, read_toml, review_rows, variants_of

UNITS = {"degC": "°C", "ohm": "Ω", "mohm": "mΩ", "kohm": "kΩ", "Mohm": "MΩ", "uF": "µF", "uA": "µA", "uV": "µV",
         "us": "µs", "ppm/degC": "ppm/°C", "degC/W": "°C/W", "uH": "µH"}
COLUMNS = ("min", "typ", "max")


def unit_text(unit):
    return UNITS.get(unit, unit or "")


def _num(x):
    return f"{x:g}" if isinstance(x, (int, float)) else str(x)


def row_text(t, column=None):
    """A row (TOML table) as printed: one column, 'a to b', '±a', a lone bound or typ, or its text. '' if empty."""
    unit = unit_text(t.get("unit", ""))
    tail = f" {unit}" if unit else ""
    if column:
        return f"{_num(t[column])}{tail}" if column in t else ""
    lo, typ, hi = (t.get(c) for c in COLUMNS)
    if "tol_pct" in t and typ is not None:
        a, b = t["tol_pct"]
        return f"{_num(typ)}{tail} {_num(a)}/+{_num(b)} %"
    if t.get("sym") and hi is not None:
        lo = -hi
    if lo is not None and hi is not None:
        return f"±{_num(hi)}{tail}" if lo == -hi else f"{_num(lo)} to {_num(hi)}{tail}"
    if hi is not None:
        return f"{_num(hi)}{tail}" if typ is None else f"{_num(typ)}{tail} typ, {_num(hi)}{tail} max"
    if lo is not None:
        return f"{_num(lo)}{tail}" if typ is None else f"{_num(lo)}{tail} min, {_num(typ)}{tail} typ"
    if typ is not None:
        return f"{_num(typ)}{tail} typ"
    return str(t.get("text", "")).strip()


def _state_key(name, key, variant, own):
    return f"variant.{variant}.{key}" if variant and key in own else key


def variant_rows(folder):
    """Row keys that every variant of a family carries in variants.toml (empty for a plain part)."""
    own = [set(v.get("param", {})) for v in variants_of(folder).values()]
    return set.intersection(*own) if own else set()


def fields(folder, decoded=None, variant=None):
    """[(field, text, state, cite)] of one symbol: a part, a family variant, or a series orderable (decoded =
    eda.series.Decoded). Raises KeyError naming a [ratings] key the part does not have."""
    folder = Path(folder)
    data = read_toml(folder / "component.toml")
    own = {}
    if variant:
        variants = variants_of(folder)
        own = variants[variant].get("param", {})
        data = merge_variant(data, variants, variant)
    rows, info, states = data.get("param", {}), data.get("part", {}), review_rows(folder)
    out = []
    per_variant = set() if variant else variant_rows(folder)

    def add(field, key, column=None):
        if key not in rows and key in per_variant:
            return  # the family's own symbol has no value for a row each variant prints
        if key not in rows:
            raise KeyError(f"{folder.name}: [ratings] {field} names row '{key}', which is not in [param]")
        text = row_text(rows[key], column)
        if text:
            state = states.get(_state_key(field, key, variant, own), {}).get("state", "unreviewed")
            out.append((field, text, state, rows[key].get("cite", "")))

    dielectric = decoded.row.dielectric if decoded is not None and decoded.row is not None else None
    if decoded is not None and decoded.row is not None:  # capacitor orderable: its catalog row
        r = decoded.row
        for field, text in (("Capacitance", r.capacitance), ("Tolerance", r.tolerance), ("Voltage", r.rated_voltage)):
            out.append((field, text.replace("+/-", "±"), "unreviewed", f"catalog.csv {r.value}: {r.source}"))
        out.append(("Dielectric", r.dielectric, "unreviewed", f"catalog.csv {r.value}: {r.source}"))
        tc = info.get("tc_param", {}).get(r.dielectric)
        if tc:
            add("TC", tc)
    elif decoded is not None and info.get("series") == "resistor":  # resistor orderable: tolerance code and TCR
        from . import series
        tol = {c: k for c, k, _ in series.options(info)}.get(decoded.code) or info.get("series_tol")
        if tol:
            add("Tolerance", tol)
        hits = [t for t, r in series.tcr_rows(info) if rows[r].get("min", 0) * (1 - 1e-9) <= decoded.value
                <= rows[r].get("max", 0) * (1 + 1e-9)]
        if len(hits) == 1:
            add("TCR", hits[0])
    for field, spec in data.get("ratings", {}).items():
        if isinstance(spec, dict):
            if dielectric in spec:
                add(field, spec[dielectric])
            continue
        key, _, column = spec.partition(".")
        add(field, key, column or None)
    return out


def field_values(found):
    """{field: text} as printed, plus 'Ratings source' (each field's cite)."""
    values = {f: text for f, text, _, _ in found}
    if found:
        values["Ratings source"] = "; ".join(f"{f}: {cite}" for f, _, _, cite in found)
    return values


def summary(found, limit=6):
    """A short 'Power 0.1 W, Voltage 75 V' line for a Description (review state left to the fields)."""
    return ", ".join(f"{f} {text}" for f, text, _, _ in found[:limit])


def keywords(si, unit):
    """Search aliases of a value in SI: (10000, 'ohm') -> '10k 10kohm 10kΩ'; (1e-7, 'F') -> '100n 100nF'."""
    import math
    if not si or si <= 0:
        return ""
    prefixes = {-12: "p", -9: "n", -6: "u", -3: "m", 0: "", 3: "k", 6: "M", 9: "G"}
    exp = max(-12, min(9, int(math.floor(math.log10(si) / 3)) * 3))
    num = f"{si / 10 ** exp:.4g}"
    p = prefixes[exp]
    words = [f"{num}{p or ('R' if unit == 'ohm' else '')}", f"{num}{p}{unit}", f"{num}{p}{unit_text(unit)}"]
    if p == "u":
        words.append(f"{num}µ{unit}")
    return " ".join(dict.fromkeys(words))


def check(folder):
    """Problems with a part's [ratings] table: unknown rows, columns the row does not print, bad specs."""
    folder = Path(folder)
    data = read_toml(folder / "component.toml")
    variants, out = variants_of(folder), []
    shared = data.get("param", {})
    tables = {k: [shared[k]] for k in shared}
    for k in variant_rows(folder) - shared.keys():
        tables[k] = [v["param"][k] for v in variants.values()]
    for field, spec in data.get("ratings", {}).items():
        for s in (spec.values() if isinstance(spec, dict) else [spec]):
            if not isinstance(s, str):
                out.append(f"[ratings] {field}: want a row key, 'key.column' or a table by dielectric")
                continue
            key, _, column = s.partition(".")
            if key not in tables:
                out.append(f"[ratings] {field}: no row '{key}'")
            elif column and column not in COLUMNS:
                out.append(f"[ratings] {field}: column '{column}' is not min, typ or max")
            elif column and any(column not in t for t in tables[key]):
                out.append(f"[ratings] {field}: row '{key}' prints no {column}")
            elif not all(row_text(t, column or None) for t in tables[key]):
                out.append(f"[ratings] {field}: row '{key}' has no value or text to show")
    return out

