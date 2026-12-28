"""What a block requirement's margin is made of, read from the code of its analysis.py: every library row and [design] value that
`req_<id>()` reaches through the block's own functions and constants, and the requirement's section of ANALYSIS.md.

Used by `python -m eda.review reqs`. The code is followed by name (no guessing): a read whose key is only known while the code runs
(a loop or an f-string) is listed as written, never left out.
"""

import ast
import re
from pathlib import Path

from .param import Param, eng
from .part import Selection


def _targets(node):
    """Names a statement binds at module level."""
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [n.id for t in node.targets for n in ast.walk(t) if isinstance(n, ast.Name)]
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(node.target, ast.Name):
        return [node.target.id]
    return []


def _locals(node):
    """Names bound inside a function (arguments and assignments): they hide a module name."""
    out = {a.arg for a in ast.walk(node) if isinstance(a, ast.arg)}
    return out | {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def reached(source, fn):
    """(AST nodes that define `fn` and everything of the module it reaches, in the order they are met; the names it reaches)."""
    defs = {}
    for node in ast.parse(source).body:
        for name in _targets(node):
            defs.setdefault(name, []).append(node)
    seen, todo, out = {fn}, [fn], []
    while todo:
        for node in defs.get(todo.pop(0), []):
            if node in out:
                continue
            out.append(node)
            hidden = _locals(node) if isinstance(node, ast.FunctionDef) else set()
            for n in ast.walk(node):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in defs and n.id not in seen | hidden:
                    seen.add(n.id)
                    todo.append(n.id)
    return out, seen


def _is_library(node):
    """`x = load(...)` or a catalog selection from it: the part itself, not a number."""
    return isinstance(node, ast.Assign) and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "load"
                                                for c in ast.walk(node.value))


def catalog_rows(sel):
    """Rows of a catalog capacitor: capacitance, rated voltage, tolerance and, where the series has the row, temperature change."""
    out = [sel.capacitance, sel.rated_voltage]
    for key in ("tolerance", "tc"):
        try:
            out.append(sel.part.param(key))
        except KeyError:
            pass
    return out


def inputs(module, source, fn):
    """(rows, design keys, parts, as_written) that `fn` reaches: {ref: Param}, [key], [part no row above names, so a helper reads it], [code]."""
    space, rows, design, parts, written = vars(module), {}, [], [], []
    nodes, names_reached = reached(source, fn)
    for node in nodes:
        if _is_library(node) and not any(isinstance(c, ast.Attribute) and c.attr == "param" for c in ast.walk(node)):
            for x in (space.get(name) for name in _targets(node) if name in names_reached):
                if isinstance(x, Selection):                   # a catalog capacitor: its value and what moves it
                    rows |= {p.ref: p for p in catalog_rows(x)}
                elif hasattr(x, "value"):
                    parts.append((x.value, Path(getattr(x, "path", x.value)).name))  # a family variant's rows name its folder
            continue
        hidden = _locals(node) if isinstance(node, ast.FunctionDef) else set()
        for c in ast.walk(node):
            if isinstance(c, ast.Subscript) and isinstance(c.value, ast.Name) and c.value.id == "D":
                key = c.slice.value if isinstance(c.slice, ast.Constant) else None
                if key is None:
                    written.append(ast.unparse(c))
                elif key not in design:
                    design.append(key)
            if not (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "param" and c.args):
                continue
            names = {n.id for n in ast.walk(c) if isinstance(n, ast.Name)}
            try:
                if names & hidden:
                    raise NameError
                p = eval(compile(ast.Expression(c), "analysis.py", "eval"), dict(space))
            except Exception:  # the key or the part is a local: only known while the code runs
                p = None
            if isinstance(p, Param):
                rows.setdefault(p.ref, p)
            else:
                written.append(ast.unparse(c))
    named = {ref.partition(":")[0] for ref in rows}
    return rows, design, [v for v, folder in dict.fromkeys(parts) if folder not in named], list(dict.fromkeys(written))


def values(p):
    """'min 1 V, max 2 V' of a library row, in the row's SI unit."""
    if p.text is not None:
        return p.text
    return ", ".join(f"{f} {eng(getattr(p, f), p.unit)}" for f in ("min", "typ", "max") if getattr(p, f) is not None)


def math(block_dir, rid):
    """(title, text) of the ANALYSIS.md section that names the requirement, or None."""
    f = Path(block_dir) / "ANALYSIS.md"
    for part in re.split(r"^## ", f.read_text() if f.is_file() else "", flags=re.M)[1:]:
        title, _, text = part.partition("\n")
        line = re.search(r"^\*\*Requirements:\*\*(.*)$", text, re.M)
        if line and f"`{rid}`" in line[1]:
            return title, text.replace(line[0], "").strip()
    return None
