"""Rating coverage of a block: every limiting row of every part it uses, and what checks it.

    python -m eda.coverage <Block>     one line per limiting row (or curve family), then PASS or FAIL
    python -m eda.coverage <folder>    the same for a draft block folder holding a topology.toml (requirements.toml
                                       and analysis.py optional): before a block is written, every row starts OPEN

A limiting row is a [param] row of kind abs_max or rec_op, or a curve row whose name or key says SOA (safe operating
area), that applies to the orderable a role names (a row's `parts` list); the curve rows of one family (the first two
words of the key, e.g. soa_tc125) count as one line. Each line is:
  - limit <ID>   the limit of those requirements: the analysis compares against it;
  - read         read by the block's analysis (an input, or a rating it checks: confirm which);
  - stress       not read by the block, but checked by eda.stress on a board netlist (check_pins, check_ambient, a
                 resistor's power and voltage rows its calc.py reads, a capacitor series' rated voltage);
  - excluded     named in topology.toml [coverage] ("<Value>:<key>" or "<Value>:<family>_*" = "why, who owns it");
  - OPEN         nothing checks it: a question for the engineer (a requirement, or an exclusion with its reason).
A row's `unchecked` note (why eda.stress does not check it, and who owns it) is printed after it. Exit 1 when any
line is OPEN or a [coverage] key names no line. The block's analysis is imported and every requirement function run,
as eda.report does, to record the rows it reads.
"""

import re
import sys
from pathlib import Path

from . import part
from .part import ROOT, read_toml
from .report import fn_name, load_analysis, requirements

LIMIT_KINDS = ("abs_max", "rec_op")
SOA = re.compile(r"\bsoa\b|safe operating", re.I)


def family(key):
    """The curve family a curve row belongs to: the key's first two words (soa_tc125_1ms_40v -> soa_tc125)."""
    return "_".join(key.split("_")[:2])


def applies(t, mpns):
    """A row with a `parts` list applies only to orderables starting with one of them."""
    return not t.get("parts") or any(m.startswith(p) for p in t["parts"] for m in mpns)


def limiting_rows(raw, mpns=()):
    """[(line key, [row keys], kind, name)] for one part's TOML: single rows, then curve families."""
    singles, families = [], {}
    for key, t in raw.get("param", {}).items():
        if mpns and not applies(t, mpns):
            continue
        if t.get("curve") and (SOA.search(t.get("name", "")) or SOA.search(key.replace("_", " "))):
            families.setdefault(family(key), []).append(key)
        elif t.get("kind") in LIMIT_KINDS:
            singles.append((key, [key], t["kind"], t.get("name", "")))
    params = raw.get("param", {})
    return singles + [(f"{f}_*", keys, "curve", f"{params[keys[0]].get('name', '').split(',')[0]} ({len(keys)} curve rows)")
                      for f, keys in families.items()]


def stress_rows(folder, raw):
    """Row keys eda.stress checks on a board: check_pins and check_ambient rows, a resistor's rated power and voltage
    rows (through its calc.py), a capacitor series' rated voltage (the catalog check)."""
    info, params = raw.get("part", {}), raw.get("param", {})
    keys = {k for k, t in params.items() if t.get("check_pins") or t.get("check_ambient")}
    if info.get("series") == "capacitor":
        keys |= {k for k, t in params.items() if t.get("name", "").lower().startswith("rated voltage")}
    if "resistor" in info.get("category", "") and (Path(folder) / "calc.py").exists():
        calc = part.load_calc(Path(folder) / "calc.py")
        keys |= {info.get("series_power") or "p70", info.get("series_vlimit") or "v_limit"}
        for fn in ("rated_power", "rated_voltage", "max_working_voltage"):
            keys |= {k.partition(".")[0] for k in getattr(calc, "INPUTS", {}).get(fn, {}).values()}
    return keys


def analysis_reads(block_dir, root=ROOT):
    """({"<dir>:<key>": [req ids whose limit it is]}, {refs the analysis read}): analysis.py imported and every
    requirement function run once. (Reads are per block, not per requirement: helpers may cache.)"""
    block_dir = Path(block_dir)
    if not (block_dir / "analysis.py").exists() or not (block_dir / "requirements.toml").exists():
        return {}, set()
    part.reset_used()
    mod = load_analysis(block_dir)
    limits = {}
    for r in requirements(block_dir, root):
        getattr(mod, fn_name(r["id"]))()
        if isinstance(r["limit"], str) and not r["limit"].startswith("design:"):
            value, key = r["limit"].split(":", 1)
            limits.setdefault(f"{part.find(value, root)[0].name}:{key.rsplit('.', 1)[0]}", []).append(r["id"])
    # a family variant's override row is recorded as "<dir>:variant.<V>.<key>": count it as "<dir>:<key>"
    reads = {re.sub(r":variant\.[^.]+\.", ":", ref) for ref in part.USED}
    part.reset_used()
    return limits, reads


def role_variant(value, mpn, root=ROOT):
    """The family variant a role uses: the one its part name says, else the one its MPN orders (None: not a family, or no match)."""
    folder, variant = part.find(value, root)
    return variant or next((v for v, own in part.variants_of(folder).items() if mpn in (own.get("mpn"), *own.get("alternates", []))), None)


def coverage(block_dir, root=ROOT):
    """(lines, unknown): one dict per limiting line of each part the block's topology names, in role order
    ({value, roles, key, rows, kind, name, status, why, unchecked, review}), and the [coverage] keys naming no line."""
    block_dir = Path(block_dir)
    topo = read_toml(block_dir / "topology.toml")
    exclusions = topo.get("coverage", {})
    limits, reads = analysis_reads(block_dir, root)
    roles = {}
    for role, spec in topo.get("role", {}).items():
        mpn = spec.get("mpn", "")
        roles.setdefault((spec["part"], role_variant(spec["part"], mpn, root)), []).append((role, mpn))
    out = []
    for (value, variant), rl in roles.items():
        p = part.load(value, root, variant=variant)
        folder, raw = p.path, p.raw
        states = part.review_rows(folder)
        stressed = stress_rows(folder, raw)
        for line_key, keys, kind, name in limiting_rows(raw, [m for _, m in rl if m]):
            refs = [f"{folder.name}:{k}" for k in keys]
            reqs = sorted({rid for ref in refs for rid in limits.get(ref, [])})
            why = exclusions.get(f"{folder.name}:{line_key}", "")
            if reqs:
                status = "limit " + ",".join(reqs)
            elif any(ref in reads for ref in refs):
                status = "read"
            elif any(k in stressed for k in keys):
                status = "stress"
            elif why:
                status = "excluded"
            else:
                status = "OPEN"
            st = [states.get(f"variant.{variant}.{k}", states.get(k, {})).get("state", "unreviewed") for k in keys]
            review = st[0] if len(keys) == 1 else f"{st.count('reviewed')}/{len(keys)} reviewed"
            out.append({"value": folder.name, "roles": [r for r, _ in rl], "key": line_key, "rows": keys,
                        "kind": kind, "name": name, "status": status, "why": why,
                        "unchecked": raw["param"][keys[0]].get("unchecked", ""), "review": review})
    unknown = sorted(set(exclusions) - {f"{r['value']}:{r['key']}" for r in out})
    return out, unknown


def render(block, lines, unknown):
    """(text lines, ok): one line per limiting line grouped by part, the unknown [coverage] keys, PASS or FAIL."""
    out, last = [], None
    for r in lines:
        if r["value"] != last:
            out.append(f"{r['value']} ({', '.join(r['roles'])})")
            last = r["value"]
        tail = f" | {r['why']}" if r["status"] == "excluded" else \
            f" | unchecked: {r['unchecked']}" if r["status"] == "OPEN" and r["unchecked"] else ""
        out.append(f"  {r['status']} | {r['key']} | {r['kind']} | {r['name']} | {r['review']}{tail}")
    out += [f"  UNKNOWN | [coverage] {k} names no limiting row of this block's parts" for k in unknown]
    n = {s: sum(r["status"].split(" ")[0] == s for r in lines) for s in ("limit", "read", "stress", "excluded", "OPEN")}
    ok = n["OPEN"] == 0 and not unknown
    out.append(f"{'PASS' if ok else 'FAIL'}: {block} {len(lines)} limiting rows: {n['limit']} a requirement limit, "
               f"{n['read']} read by the analysis, {n['stress']} left to the board stress check, {n['excluded']} "
               f"excluded, {n['OPEN']} OPEN")
    return out, ok


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    block_dir = ROOT / "blocks" / argv[0]
    if not (block_dir / "topology.toml").exists():
        block_dir = Path(argv[0])
    if not (block_dir / "topology.toml").exists():
        print(f"FAIL: no block {argv[0]} (blocks/{argv[0]}/topology.toml, or a folder holding a topology.toml)")
        return 1
    text, ok = render(block_dir.name, *coverage(block_dir))
    print("\n".join(text))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
