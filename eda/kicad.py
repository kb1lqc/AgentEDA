"""KiCad files: a minimal S-expression reader, symbol pins and footprint pads."""

import re

TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def parse(text):
    """Parse S-expression text into nested lists of strings (quotes removed)."""
    stack = [[]]
    for tok in TOKEN.findall(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif tok.startswith('"'):
            stack[-1].append(tok[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
        else:
            stack[-1].append(tok)
    return stack[0][0]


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
