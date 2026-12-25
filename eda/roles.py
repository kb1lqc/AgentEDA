"""Check that the part numbers of a block and the numbers its analysis uses describe the same parts.

    python -m eda.roles [<Block>]
        One line per role of a resistor or capacitor: what its MPN decodes to and the [design] numbers compared with
        it. Then one line per problem, then PASS or FAIL (exit 1). Every block without a name.

An analysis reads its resistances and capacitances from topology.toml [design]; the board gets the MPN of [role.<name>].
Each role of a series part (eda.series) says which [design] key holds which property of its MPN:

    [role.SHUNT]
    part = "WSK2512"
    mpn = "WSK2512R0100DEA"
    design = {value = "rshunt_ohm", tolerance = "rshunt_tol"}

Properties: value (ohm or F); tolerance (a resistor's code, a capacitor's printed text); and for capacitors voltage and
dielectric. `value` is required, and so is `tolerance` where the MPN carries a tolerance code. `design = {}` states that
the analysis uses no number of that part. A list in [design] is a range (numbers) or a choice (texts) the MPN must lie in.
Also checked: `mpn` belongs to the library part `part`; a compared part is loaded by analysis.py, and analysis.py loads
no part without a role. A part on the other side of the block's ports, whose rows the analysis reads (the MCU of an
interface), is named in [external]: <part> = "why"; it must be in the library and loaded. eda.check, eda.report, eda.netcheck and the promotion of a block run this check.
"""

import ast
import math
import sys
from pathlib import Path

from . import series
from .part import ROOT, find, merge_variant, production_warning, read_toml, variants_of

PROPERTIES = ("value", "tolerance", "voltage", "dielectric")


def properties(dec):
    """{property: value} an MPN states, from eda.series.decode."""
    if dec.row:
        return {"value": dec.row.c, "tolerance": dec.row.tolerance, "voltage": dec.row.v, "dielectric": dec.row.dielectric}
    return {"value": dec.value, **({"tolerance": dec.code} if dec.code is not None else {})}


def agrees(prop, mpn, design):
    if isinstance(design, list):
        if prop in ("value", "voltage") and design and all(_number(d) for d in design):
            return min(design) * (1 - 1e-9) <= mpn <= max(design) * (1 + 1e-9)
        return any(agrees(prop, mpn, d) for d in design)
    if prop in ("value", "voltage"):
        return _number(design) and math.isclose(mpn, design, rel_tol=1e-9)
    if prop == "tolerance":
        return series.tol_key(mpn) == series.tol_key(design)
    return mpn == design


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def show(x):
    return f"{x:g}" if _number(x) else str(x)


def loaded_parts(block_dir):
    """The part names analysis.py loads with a literal: load("WSK2512")."""
    f = Path(block_dir) / "analysis.py"
    if not f.is_file():
        return None
    return {n.args[0].value for n in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "load"
            and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)}


def check(block_dir, root=ROOT, changes=None):
    """(lines, problems) of one block. changes: {design key: value} of a what-if, laid over [design]."""
    from .lc import mpn_index, part_for_mpn
    topo = read_toml(Path(block_dir) / "topology.toml")
    design, loaded = {**topo.get("design", {}), **(changes or {})}, loaded_parts(block_dir)
    roles, index, lines, problems = topo.get("role", {}), mpn_index(root), [], []
    for name, r in roles.items():
        part, mpn, keys = r.get("part"), r.get("mpn"), r.get("design")
        if not mpn:
            continue
        folder = part_for_mpn(mpn, root, index)
        if folder is None:
            problems.append(f"role {name}: MPN {mpn} is not in the library")
            continue
        if folder.name != part:
            problems.append(f"role {name}: MPN {mpn} is a {folder.name}, the role's part is {part}")
        try:
            states = properties(series.decode(mpn, root))
        except ValueError:  # an MPN of its own (an IC, a FET): it carries no value to compare
            if keys:
                problems.append(f"role {name}: MPN {mpn} decodes to no value, so design = {{...}} cannot be checked")
            continue
        text = ", ".join(f"{k} {show(v)}" for k, v in states.items())
        if keys is None:
            if "design" in topo:
                problems.append(f"role {name}: no design = {{...}}, so nothing compares MPN {mpn} ({text}) with [design]")
            continue
        lines.append(f"{name} | {mpn} | {text} | " + (", ".join(f"{p} = {k}" for p, k in keys.items()) or
                                                      "the analysis uses no number of it"))
        if keys:
            need = {"value"} | ({"tolerance"} if "tolerance" in states and "dielectric" not in states else set())
            problems += [f"role {name}: design names no key for the {p} of MPN {mpn}" for p in sorted(need - set(keys))]
            if loaded is not None and part not in loaded:
                problems.append(f"role {name}: analysis.py does not load its part {part}")
        for prop, key in keys.items():
            if prop not in PROPERTIES or prop not in states:
                problems.append(f"role {name}: MPN {mpn} states no '{prop}'")
            elif key not in design:
                problems.append(f"role {name}: {key} is not in [design]")
            elif not agrees(prop, states[prop], design[key]):
                problems.append(f"role {name}: MPN {mpn} has {prop} {show(states[prop])}, [design] {key} is {show(design[key])}")
    named = {(str(m).split(".")[0], c.get("net") or c.get("name") or "a [[connect]] group")
             for c in topo.get("connect", []) for k in ("contains", "exact") for m in c.get(k, []) if "." in str(m)}
    problems += [f"[[connect]] names {r}, which is no role ({where})" for r, where in sorted(named) if r not in roles]
    external = topo.get("external", {})
    for name, why in external.items():
        try:
            find(name, root)
        except FileNotFoundError:
            problems.append(f"external {name} is not in the library")
        if not str(why).strip():
            problems.append(f"external {name} gives no reason")
        if loaded is not None and name not in loaded:
            problems.append(f"external {name}: analysis.py does not load it")
    for extra in sorted((loaded or set()) - {r.get("part") for r in roles.values()} - set(external)):
        problems.append(f"analysis.py loads {extra}, which no role uses")
    return lines, problems


def production_warnings(block_dir, root=ROOT):
    """One text per role whose part has a [part] production_status (eda.part.PRODUCTION_STATUS)."""
    out = []
    for name, r in read_toml(Path(block_dir) / "topology.toml").get("role", {}).items():
        try:
            folder, variant = find(r.get("part", ""), root)
        except FileNotFoundError:
            continue  # check() reports it
        raw, variants = read_toml(folder / "component.toml"), variants_of(folder)
        infos = [raw.get("part", {})]
        if variants:
            infos = [merge_variant(raw, variants, v)["part"] for v, own in variants.items()
                     if v == variant or (variant is None and r.get("mpn") in (own.get("mpn"), *own.get("alternates", [])))] or infos
        out += [f"role {name}: {r.get('mpn') or r['part']} is {w}" for w in map(production_warning, infos) if w]
    return out


def blocks(root=ROOT):
    return sorted(p.parent for p in (Path(root) / "blocks").glob("*/topology.toml"))


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    todo = [b for b in blocks() if not args or b.name in args]
    if len(args) > 1 or not todo:
        print(__doc__)
        return 2
    bad = 0
    for b in todo:
        lines, problems = check(b)
        print("\n".join([f"{b.name}:"] + ["  " + x for x in lines + problems]))
        bad += len(problems)
    print(f"{'FAIL' if bad else 'PASS'}: {len(todo)} blocks, {bad} problems")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
