"""Check that every fitted resistor and capacitor is counted: the engineer's rule is that a fitted part that affects a
result is counted in the minimum as in the maximum, and is never left out "on the safe side".

    python -m eda.counted [<Block>]
        Per block (every block with an analysis.py without a name): for each resistor and capacitor role of
        topology.toml the requirements whose code reads it (COUNTED) or NOT READ, then one line per finding, then PASS
        or FAIL (exit 1).

Reading is found in the source of analysis.py (nothing is run): everything a requirement's function reaches through
module values and helper functions. A role is read through the [design] key of its value (design = {value = ...}); a
role with design = {} through its library part (a part with rows of its own) or through a select() with only literal
arguments that orders its MPN. NOT READ alone is no finding (a decoupling capacitor). The findings are:

    PARALLEL NOT COUNTED <role> beside <role> in <req>
        two resistors, or two capacitors, on the same two nets ([[connect]]), and the requirement reads only one
    LOAD NOT COUNTED <capacitor> beside <crystal role> in <req>
        the requirement reads a crystal, and not the capacitor from one of its pins to GND

An exception is the engineer's word, written in topology.toml with its reason, for one requirement or for all:

    [counted]
    exclude = {"C_HF:CIN-RMS" = "why", "C_X" = "why"}

The check does not see a count that is wrong (n_cin = 2 with three capacitors), a role whose design value the code
reads and then does not use, or a part that is in no role.
"""

import ast
import sys
from pathlib import Path

from .part import ROOT, find, load, read_toml
from .report import fn_name

KINDS = ("resistor", "capacitor")


def names_in(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def load_name(node):
    """"X" of a call load("X", ...), else None."""
    if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "load" \
            and node.args and isinstance(node.args[0], ast.Constant):
        return node.args[0].value
    return None


def definitions(tree):
    """{module name: [the nodes that give it its value]}: assignments, loops, functions and classes."""
    defs = {}

    def add(target, *nodes):
        for n in ast.walk(target):
            if isinstance(n, ast.Name):
                defs.setdefault(n.id, []).extend(nodes)

    def visit(body):
        for s in body:
            if isinstance(s, (ast.FunctionDef, ast.ClassDef)):
                defs.setdefault(s.name, []).append(s)
                continue
            if isinstance(s, ast.Assign):
                for t in s.targets:
                    add(t, s.value)
            elif isinstance(s, (ast.AnnAssign, ast.AugAssign)) and s.value:
                add(s.target, s.value)
            elif isinstance(s, ast.For):
                add(s.target, s.iter)
            for field in ("body", "orelse", "finalbody", "handlers"):
                visit(getattr(s, field, []))

    visit(tree.body)
    return defs


def reach(start, defs):
    """Every node the name `start` reaches: its own and, transitively, those of the module names they mention."""
    todo, seen, nodes = [start], set(), []
    while todo:
        name = todo.pop()
        if name in seen or name not in defs:
            continue
        seen.add(name)
        for node in defs[name]:
            nodes.append(node)
            todo += names_in(node)
    return nodes


class Analysis:
    """What each requirement function of one analysis.py reads: [design] keys, library parts and selections."""

    def __init__(self, path, design, root=ROOT):
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        self.design, self.root, self.defs = design, root, definitions(tree)
        self.loads = {name: load_name(v) for name, vs in self.defs.items() for v in vs if load_name(v)}
        # the [design] table itself, so that naming it does not read every key
        for name, vs in list(self.defs.items()):
            if any(isinstance(v, ast.Subscript) and isinstance(v.slice, ast.Constant) and v.slice.value == "design" for v in vs):
                del self.defs[name]

    def select_args(self, call):
        """The arguments of a select() call, and whether all are literals. None when one cannot be worked out."""
        values, literal = [], True
        for a in [*call.args, *(k.value for k in call.keywords)]:
            if isinstance(a, ast.Constant):
                values.append(a.value)
            elif isinstance(a, ast.Subscript) and isinstance(a.slice, ast.Constant) and a.slice.value in self.design:
                values.append(self.design[a.slice.value])
                literal = False
            else:
                return None
        return values, literal

    def reads(self, fn):
        """(design keys, parts read by load(), MPNs ordered by a literal select) of the function `fn`."""
        keys, parts, mpns, selected = set(), set(), set(), set()
        for node in reach(fn, self.defs):
            for n in ast.walk(node):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in self.design:
                    keys.add(n.value)
                if load_name(n):
                    parts.add(load_name(n))
                if isinstance(n, ast.Name) and n.id in self.loads:
                    parts.add(self.loads[n.id])
                if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "select":
                    value = n.func.value
                    name = load_name(value) or self.loads.get(getattr(value, "id", None))
                    args = self.select_args(n)
                    if name:
                        selected.add(name)
                        if args and args[1]:
                            sel = load(name, self.root).select(*args[0])
                            mpns |= {sel.mpn, *sel.alternates}
        return keys, parts, mpns


def nets(topo):
    """({"ROLE.pin": net number}, the number of the net GND): [[connect]] groups that share a member are one net."""
    groups = []  # (members, ids)
    for c in topo.get("connect", []):
        members = {str(m) for k in ("contains", "exact") for m in c.get(k, [])}
        ids = {c.get("id")}
        for g in [g for g in groups if g[0] & members]:
            members |= g[0]
            ids |= g[1]
            groups.remove(g)
        groups.append((members, ids))
    of = {m: i for i, (members, _) in enumerate(groups) for m in members}
    return of, next((i for i, (_, ids) in enumerate(groups) if "GND" in ids), None)


def category(part, root=ROOT):
    try:
        return read_toml(find(part, root)[0] / "component.toml").get("part", {}).get("category", "")
    except FileNotFoundError:
        return ""  # eda.check reports it


def check(block_dir, root=ROOT):
    """({role: [req ids that read it]} for resistor and capacitor roles, [findings]) of one block."""
    block_dir = Path(block_dir)
    topo = read_toml(block_dir / "topology.toml")
    ids = [r["id"] for r in read_toml(block_dir / "requirements.toml").get("req", [])]
    analysis = Analysis(block_dir / "analysis.py", topo.get("design", {}), root)
    reads = {rid: analysis.reads(fn_name(rid)) for rid in ids}
    roles = topo.get("role", {})
    cats = {name: category(r.get("part", ""), root) for name, r in roles.items()}
    kind = {name: k for name, c in cats.items() for k in KINDS if k in c}

    def counted(name, rid):
        r, (keys, parts, mpns) = roles[name], reads[rid]
        value = (r.get("design") or {}).get("value")
        if value:
            return value in keys
        part = r.get("part")
        if r.get("mpn") in mpns:
            return True
        return part in parts and not read_toml(find(part, root)[0] / "component.toml").get("part", {}).get("series")

    status = {name: [rid for rid in ids if counted(name, rid)] for name in kind}
    net, gnd = nets(topo)
    ends = {name: frozenset(net[p] for p in (f"{name}.1", f"{name}.2") if p in net) for name in kind}
    exclude = topo.get("counted", {}).get("exclude", {})
    used, findings = set(), []

    def excluded(name, rid):
        hit = [k for k in (f"{name}:{rid}", name) if str(exclude.get(k, "")).strip()]
        used.update(hit)
        return bool(hit)

    for name in kind:
        for rid in ids:
            if rid in status[name] or len(ends[name]) != 2:
                continue
            beside = next((o for o in kind if o != name and kind[o] == kind[name] and ends[o] == ends[name]
                           and rid in status[o]), None)
            if beside and not excluded(name, rid):
                findings.append(f"PARALLEL NOT COUNTED {name} beside {beside} in {rid}")
    for y, r in roles.items():
        if "crystal" not in cats[y]:
            continue
        pins = {i for m, i in net.items() if m.split(".")[0] == y and i != gnd}
        for name in kind:
            if kind[name] != "capacitor" or len(ends[name]) != 2 or gnd not in ends[name] or not ends[name] & pins:
                continue
            for rid in ids:
                if r.get("part") in reads[rid][1] and rid not in status[name] and not excluded(name, rid):
                    findings.append(f"LOAD NOT COUNTED {name} beside {y} in {rid}")
    findings += [f"[counted] exclude {k} excludes nothing, or gives no reason" for k in sorted(set(exclude) - used)]
    return status, findings


def render(status, findings):
    """Text lines: roles with the same requirements on one line, then the findings."""
    same = {}
    for name, ids in status.items():
        same.setdefault(tuple(ids), []).append(name)
    lines = [f"{', '.join(names)}: " + (f"COUNTED ({', '.join(ids)})" if ids else "NOT READ") for ids, names in same.items()]
    return lines + findings


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    todo = sorted(p.parent for p in (ROOT / "blocks").glob("*/analysis.py") if not args or p.parent.name in args)
    if len(args) > 1 or not todo:
        print(__doc__)
        return 2
    bad = 0
    for b in todo:
        status, findings = check(b)
        print("\n".join([f"{b.name}:"] + ["  " + x for x in render(status, findings)]))
        bad += len(findings)
    print(f"{'FAIL' if bad else 'PASS'}: {len(todo)} blocks, {bad} findings")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
