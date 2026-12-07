"""KiCad files: S-expression reader and writer, symbol pins, footprint pads, and the library build.

    python -m eda.kicad build
        Writes out/kicad/: AgentEDA.kicad_sym (every symbol, plus one derived symbol per variant of a family and per
        series part number in parts/series_used.toml), AgentEDA.pretty/, AgentEDA.3dshapes/, and sym-lib-table /
        fp-lib-table snippets pointing at ${AGENTEDA_KICAD} (set it to the out/kicad directory).
        Fails, writing nothing, when a part's symbol pin numbers, footprint pad numbers and [[pin]] table disagree.
        Output is byte-identical between runs.
"""

import re
import shutil
import sys
from pathlib import Path

TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


class Q(str):
    """A quoted atom: the text without quotes, plus `raw`, the token as written (escapes kept), for the writer."""

    def __new__(cls, text, raw=None):
        q = super().__new__(cls, text)
        q.raw = raw if raw is not None else '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
        return q


def parse(text):
    """Parse S-expression text into nested lists of strings; quoted atoms are Q (quotes removed, raw kept)."""
    stack = [[]]
    for tok in TOKEN.findall(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif tok.startswith('"'):
            stack[-1].append(Q(tok[1:-1].replace('\\"', '"').replace("\\\\", "\\"), tok))
        else:
            stack[-1].append(tok)
    return stack[0][0]


def dump(node, depth=0):
    """S-expression text of a parsed node, tab-indented, children in their original order: leading atoms share the
    head's line, every list (and any atom after one) goes on its own line."""
    pad, head, rest = "\t" * depth, [], []
    for item in node:
        if isinstance(item, list):
            rest.append(dump(item, depth + 1))
        elif rest:
            rest.append("\t" * (depth + 1) + (item.raw if isinstance(item, Q) else item))
        else:
            head.append(item.raw if isinstance(item, Q) else item)
    if not rest:
        return f"{pad}({' '.join(head)})"
    return f"{pad}({' '.join(head)}\n" + "\n".join(rest) + f"\n{pad})"


def read(path):
    with open(path, encoding="utf-8") as f:
        return parse(f.read())


def find_all(node, head):
    """Every nested list whose first item is `head`, in file order."""
    found = []
    if isinstance(node, list):
        if node and node[0] == head:
            found.append(node)
        for child in node:
            found.extend(find_all(child, head))
    return found


def field(node, key):
    """Text of the first (key "value" ...) child of node, or ''."""
    return next((c[1] for c in node if isinstance(c, list) and len(c) > 1 and c[0] == key), "")


def symbol_pins(path):
    """[(number, name, electrical type)] of every pin in a .kicad_sym file."""
    return [(field(p, "number"), field(p, "name"), p[1]) for p in find_all(read(path), "pin")
            if len(p) > 2 and isinstance(p[1], str)]


def footprint_pads(path):
    """Set of pad numbers in a .kicad_mod file (unnumbered pads ignored)."""
    return {p[1] for p in find_all(read(path), "pad") if len(p) > 1 and p[1] != ""}


def symbol_version(path):
    """N of `(kicad_symbol_lib (version N) ...)`, or None."""
    root = read(path)
    v = field(root, "version") if root and root[0] == "kicad_symbol_lib" else ""
    return int(v) if v.isdigit() else None


# ---------------------------------------------------------------- library build

LIB = "AgentEDA"
FIELDS = ("MPN", "Manufacturer", "Datasheet", "PartRev", "Lifecycle", "Footprint", "Role")
DROP = ("Manufacturer_Part_Number", "Manufacturer_Name")  # vendor fields MPN and Manufacturer replace


def _prop(name, value, hide=True):
    """A KiCad 10 symbol property node."""
    node = ["property", Q(name), Q(value), ["at", "0", "0", "0"], ["show_name", "no"], ["do_not_autoplace", "no"]]
    return node + ([["hide", "yes"]] if hide else []) + [["effects", ["font", ["size", "1.27", "1.27"]]]]


def set_props(sym, values):
    """Set properties on a symbol node in place: existing ones keep their placement, new ones are hidden."""
    sym[:] = [c for c in sym if not (isinstance(c, list) and c[:1] == ["property"] and c[1] in DROP)]
    have = {c[1]: c for c in sym if isinstance(c, list) and c[:1] == ["property"]}
    last = max((i for i, c in enumerate(sym) if isinstance(c, list) and c[:1] == ["property"]), default=len(sym) - 1)
    for name, value in values.items():
        if name in have:
            have[name][2] = Q(value)
        else:
            last += 1
            sym.insert(last, _prop(name, value))


def _lifecycle(folder):
    """(PartRev, Lifecycle) of a part: the latest revision in its lifecycle.toml, ("", "") without one."""
    from .part import read_toml
    f = Path(folder) / "lifecycle.toml"
    revs = read_toml(f).get("rev", []) if f.exists() else []
    return (str(revs[-1]["n"]), revs[-1]["state"]) if revs else ("", "")


def pin_problems(folder, info, pins):
    """Symbol pin numbers, footprint pad numbers and [[pin]] numbers must be the same set."""
    want = {str(p["number"]) for p in pins}
    got = {"symbol": {n for n, _, _ in symbol_pins(folder / info["kicad_symbol"])},
           "footprint": footprint_pads(folder / info["kicad_footprint"])}
    return [f"{folder.name}: {k} numbers {sorted(v - want)} are not in [[pin]], [[pin]] numbers {sorted(want - v)} are "
            f"not in the {k}" for k, v in got.items() if v != want]


def _footprint_text(folder, info):
    """The .kicad_mod text with its 3D model pointed at AgentEDA.3dshapes (an embedded model is left alone)."""
    text = (folder / info["kicad_footprint"]).read_text(encoding="utf-8")
    step = info.get("step", "none")
    if step in ("none", "embedded"):
        return text
    path = f'"${{AGENTEDA_KICAD}}/{LIB}.3dshapes/{folder.name}.step"'
    if re.search(r'\(model "[^"]*"', text):
        return re.sub(r'\(model "[^"]*"', f"(model {path}", text, count=1)
    head = text.rstrip().rstrip(")").rstrip()
    return f"{head}\n  (model {path} (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))\n)\n"


def build(out=None, root=None):
    """Build the library into out (default out/kicad). Returns (problems, counts); writes nothing on a problem."""
    from . import series
    from .newpart import read_used
    from .part import ROOT, merge_variant, part_dirs, read_toml, variants_of
    from .units import eng
    root = Path(root) if root else ROOT
    out = Path(out) if out else root / "out" / "kicad"
    used, symbols, footprints, steps, problems = read_used(root / "parts" / "series_used.toml"), [], {}, {}, []
    by_series = {}
    for pn, s in used.items():
        by_series.setdefault(s.split("/")[-1], []).append(pn)
    for folder in part_dirs(root):
        data = read_toml(folder / "component.toml")
        info, value = data["part"], folder.name
        found = pin_problems(folder, info, data.get("pin", []))
        problems += found
        if problems:
            continue  # keep collecting problems; nothing is written
        rev, state = _lifecycle(folder)
        base = next(c for c in read(folder / info["kicad_symbol"]) if isinstance(c, list) and c[:1] == ["symbol"])
        base[1] = Q(value)
        common = {"Manufacturer": info.get("manufacturer", ""), "Datasheet": info.get("datasheet_url", ""),
                  "PartRev": rev, "Lifecycle": state, "Footprint": f"{LIB}:{value}", "Role": ""}
        set_props(base, {"MPN": info.get("mpn", ""), **common})
        symbols.append(base)
        derived = [(v, merge_variant(data, variants_of(folder), v)["part"].get("mpn", ""), v)
                   for v in sorted(variants_of(folder))]
        for pn in sorted(by_series.get(value, [])):
            d = series.decode(pn, root)
            derived.append((pn, pn, eng(d.value, "ohm") if d.row is None else f"{d.row.capacitance} {d.row.dielectric}"))
        for name, mpn, shown in derived:
            props = [c for c in base if isinstance(c, list) and c[:1] == ["property"]]
            sym = ["symbol", Q(name), ["extends", Q(value)], *[list(p) for p in props]]
            set_props(sym, {"Value": shown, "MPN": mpn, **common})
            symbols.append(sym)
        footprints[value] = _footprint_text(folder, info)
        if info.get("step", "none") not in ("none", "embedded"):
            steps[value] = folder / info["step"]
    if problems:
        return problems, {}
    if out.exists():
        shutil.rmtree(out)
    (out / f"{LIB}.pretty").mkdir(parents=True)
    (out / f"{LIB}.3dshapes").mkdir()
    lib = ["kicad_symbol_lib", ["version", "20251024"], ["generator", Q("agenteda")], ["generator_version", Q("10.0")],
           *symbols]
    (out / f"{LIB}.kicad_sym").write_text(dump(lib) + "\n", encoding="utf-8")
    for value, text in sorted(footprints.items()):
        (out / f"{LIB}.pretty" / f"{value}.kicad_mod").write_text(text, encoding="utf-8")
    for value, src in sorted(steps.items()):
        shutil.copyfile(src, out / f"{LIB}.3dshapes" / f"{value}.step")
    for kind, uri in (("sym", f"{LIB}.kicad_sym"), ("fp", f"{LIB}.pretty")):
        (out / f"{kind}-lib-table").write_text(
            f'({kind}_lib_table\n\t(version 7)\n\t(lib (name "{LIB}") (type "KiCad") (uri "${{AGENTEDA_KICAD}}/{uri}") '
            f'(options "") (descr "AgentEDA parts library"))\n)\n', encoding="utf-8")
    return [], {"symbols": len(symbols), "footprints": len(footprints), "3d models": len(steps)}


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args != ["build"]:
        print(__doc__)
        return 2
    problems, counts = build()
    for p in problems[:20]:
        print(p)
    if problems:
        print(f"FAIL: {len(problems)} parts whose symbol, footprint and [[pin]] numbers disagree; nothing written")
        return 1
    print("PASS: out/kicad/ " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
