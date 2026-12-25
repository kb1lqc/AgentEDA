"""Check a KiCad netlist (kicad-cli sch export netlist --format kicadsexpr) against the library and the blocks.

    python -m eda.netcheck <netlist> [--lock <parts.lock>]

Checks:
  - every component on a block sheet has an MPN that is in the library (eda.lc.part_for_mpn), and the PartRev field of every
    library part is the part's latest lifecycle revision. A part the engineer put on a board sheet that the library does not
    have (a mounting hole, a test point) is a NOTE, not a problem, and is not in the lock;
  - a component drawn on a block sheet (its Sheetfile stem names blocks/<Block>) belongs to one instance of that
    block, keyed by sheet path; each instance has exactly one component per topology.toml role, with the role's MPN,
    and no component without a role or with an unknown one;
  - each [[connect]] of the block holds in each instance: its role.pin terms share one net, and for `exact` nothing
    else on the block's sheet is on it. A term's pin matches a pad by number or by pin function (KiCad writes '<name>_<number>' when
    several pads share a name);
  - the block's MPNs agree with the [design] numbers its analysis uses (eda.roles);
  - repeated instances of one block are identical: the same roles, MPNs and connections.

--lock writes '<MPN>@<rev> <sheet> <ref>' lines (eda.lc reads them for the board rollup), sorted. Exit 1 on any
problem, and then nothing is written.
"""

import sys
from collections import defaultdict
from pathlib import Path

from . import kicad
from .lc import Item, mpn_index, part_for_mpn
from .part import ROOT, read_toml
from .roles import check as roles_check


def _get(node, key):
    return next((c for c in node if isinstance(c, list) and c[:1] == [key]), None)


def read_netlist(path):
    """(comps, nets): comps {ref: {ref, sheet, block, fields}}, nets {name: [(ref, pin, function)]}."""
    tree = kicad.read(path)
    comps, nets = {}, {}
    for c in kicad.find_all(_get(tree, "components") or [], "comp"):
        fields = {f[1][1]: (f[2] if len(f) > 2 else "") for f in kicad.find_all(_get(c, "fields") or [], "field")}
        props = {p[1][1]: p[2][1] for p in c if isinstance(p, list) and p[:1] == ["property"]}
        ref = kicad.field(c, "ref")
        comps[ref] = {"ref": ref, "sheet": kicad.field(_get(c, "sheetpath"), "names"),
                      "block": Path(props.get("Sheetfile", "")).stem, "fields": fields}
    for n in kicad.find_all(_get(tree, "nets") or [], "net"):
        nets[kicad.field(n, "name")] = [(kicad.field(x, "ref"), kicad.field(x, "pin"), kicad.field(x, "pinfunction"))
                                        for x in kicad.find_all(n, "node")]
    return comps, nets


def _matches(term_pin, pin, function):
    return term_pin in (pin, function) or function == f"{term_pin}_{pin}"


def _instances(comps, root):
    """{(block, sheet): {role: [ref]}} for components on block sheets, plus problems."""
    out, problems = defaultdict(lambda: defaultdict(list)), []
    for c in comps.values():
        if (Path(root) / "blocks" / c["block"] / "topology.toml").exists():
            role = c["fields"].get("Role", "")
            if not role:
                problems.append(f"{c['sheet']} {c['ref']}: no Role on a {c['block']} sheet")
            out[(c["block"], c["sheet"])][role].append(c["ref"])
    return out, problems


def check_instance(block, sheet, roles, comps, nets, root=ROOT):
    """Problems of one block instance, and its signature (roles with MPNs, connections) for the identity check."""
    topo = read_toml(Path(root) / "blocks" / block / "topology.toml")
    want, problems, at = topo.get("role", {}), [], f"{sheet} ({block})"
    for role, refs in roles.items():
        if role and role not in want:
            problems.append(f"{at}: {', '.join(refs)} has Role {role}, not in topology.toml")
    ref_of = {}
    for role, spec in want.items():
        refs = roles.get(role, [])
        if len(refs) != 1:
            problems.append(f"{at}: role {role} has {len(refs)} components {refs}, want 1")
            continue
        ref_of[role] = refs[0]
        mpn = comps[refs[0]]["fields"].get("MPN", "")
        if spec.get("mpn") and mpn != spec["mpn"]:
            problems.append(f"{at}: {refs[0]} ({role}) MPN {mpn}, topology wants {spec['mpn']}")
    role_of = {ref: role for role, ref in ref_of.items()}
    for con in topo.get("connect", []):
        terms = con.get("exact") or con.get("contains") or []
        if any(t.rsplit(".", 1)[0] not in ref_of for t in terms):
            continue  # a missing role is reported above
        on = {}
        for t in terms:
            role, pin = t.rsplit(".", 1)
            on[t] = {name for name, nodes in nets.items()
                     if any(r == ref_of[role] and _matches(pin, p, f) for r, p, f in nodes)}
        common = set.intersection(*on.values()) if on else set()
        if not common or any(len(v) != 1 for v in on.values()):
            where = "; ".join(f"{t} on {sorted(v) or 'no net'}" for t, v in on.items())
            problems.append(f"{at}: connect {con['id']} ({con.get('what', '')}) broken: {where}")
        elif con.get("exact"):
            net = common.pop()
            extra = [f"{r}.{f or p}" for r, p, f in nets[net]
                     if comps[r]["sheet"] == sheet and not any(r == ref_of[t.rsplit('.', 1)[0]] and _matches(t.rsplit('.', 1)[1], p, f) for t in terms)]
            if extra:
                problems.append(f"{at}: connect {con['id']} is exact but {net} also has {', '.join(extra)}")
    signature = (sorted((role, comps[ref]["fields"].get("MPN", "")) for role, ref in ref_of.items()),
                 sorted(sorted(f"{role_of[r]}.{p}" for r, p, _ in nodes if r in role_of)
                        for nodes in nets.values() if any(r in role_of for r, _, _ in nodes)))
    return problems, signature


def check(path, root=ROOT):
    """(problems, lock lines, summary, notes) of a netlist."""
    comps, nets = read_netlist(path)
    index, problems, lock, notes = mpn_index(root), [], [], []
    for c in sorted(comps.values(), key=lambda c: (c["sheet"], c["ref"])):
        mpn, rev = c["fields"].get("MPN", ""), c["fields"].get("PartRev", "")
        d = part_for_mpn(mpn, root, index) if mpn else None
        if d is None:
            on_block = (Path(root) / "blocks" / c["block"] / "topology.toml").exists()
            (problems if on_block else notes).append(f"{c['sheet']} {c['ref']}: MPN '{mpn}' is not in the library")
            continue
        latest = Item(d).latest()
        current = str(latest["n"]) if latest else ""
        if rev != current:
            problems.append(f"{c['sheet']} {c['ref']}: {mpn} PartRev '{rev}', library is at '{current}' ({d.name})")
        lock.append(f"{mpn}@{current or '0'} {c['sheet']} {c['ref']}")
    insts, more = _instances(comps, root)
    problems += more
    seen = {}
    for block in sorted({b for b, _ in insts}):
        problems += [f"blocks/{block}: {p}" for p in roles_check(Path(root) / "blocks" / block, root)[1]]
    for (block, sheet), roles in sorted(insts.items()):
        p, sig = check_instance(block, sheet, roles, comps, nets, root)
        problems += p
        if block in seen and sig != seen[block][1]:
            problems.append(f"{sheet} ({block}) differs from {seen[block][0]}: repeated instances must be identical")
        seen.setdefault(block, (sheet, sig))
    summary = f"{len(comps)} components, {len(insts)} block instances"
    return problems, sorted(lock, key=lambda s: (s.split()[1], s.split()[2])), summary, notes


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    lock = None
    if "--lock" in args:
        i = args.index("--lock")
        lock = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    problems, lines, summary, notes = check(args[0])
    for n in notes:
        print("  NOTE " + n)
    for p in problems:
        print("  " + p)
    if problems:
        print(f"FAIL: {args[0]}: {summary}, {len(problems)} problems")
        return 1
    if lock:
        Path(lock).write_text("# <MPN>@<PartRev> <sheet path> <reference>, written by python -m eda.netcheck\n"
                              + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"PASS: {args[0]}: {summary}, 0 problems" + (f"; wrote {lock}" if lock else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
