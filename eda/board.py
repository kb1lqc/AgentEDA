"""Draw a hierarchical KiCad board schematic from blocks, repeated sheets included, and keep its block sheets locked.

    python -m eda.board draw <folder>      <folder>/board.toml -> the KiCad project in that folder
    python -m eda.board check <folder>     compare locked/ with what was drawn; restore a sheet that was edited
    python -m eda.board docs <folder>      the schematic PDF, the figures and README.md (needs kicad-cli; eda.board_docs)
    python -m eda.board updates <folder>   what changed in AgentEDA for the board since its sheets were drawn (changes nothing; eda.board_updates)
    python -m eda.board repo <folder>      set up the board's own repository to use AgentEDA, and check it on GitHub (eda.board_repo)
    python -m eda.board pins <folder>      propose processor pins for the repeated signals (prints, writes nothing)

The folder is the board's own repository, or any folder; `name` in board.toml is the project's name (default: the folder's). `draw` writes <name>.kicad_sch (the top sheet)
ONCE: from then on it is the engineer's, and no command writes to it. locked/ is always the script's: a read-only copy of each block's
sheet, numbered for this board, one sheet per `repeat`, and blocks.lock (the AgentEDA commit, each block's version and the sha256 of each sheet). So the board
opens in KiCad without this repository. A repeated block works like Altium's Repeat(CH, 0, 3): `as = "CH"`, `repeat = [0, 3]`,
`sheet = "Channels"` draws the sheets CH0 to CH3 of one block file on Channels.kicad_sch. A port named in `each` becomes a net per copy
(EN0 to EN3) and leaves the sheet as the bus EN[0..3]; every other port is shared. Change the range and draw again: the script lists
the pins the top sheet has to follow.

Ports connect by name; `nets` of a block or part renames them. A port or pin alone on its net gets a no-connect mark.
References: a block's own number plus `ref`, plus `ref_step` per copy (R1 of CH2 with ref = 1000, ref_step = 100 is R1201).
`check` compares everything but reference numbers. An edited sheet is kept in edited/ and restored; a block that has changed in this
repository since the board was drawn is a NOTE, taken over only by `draw`. Exit 1 on an edited sheet or a top sheet that does not fit.
"""

import hashlib
import json
import re
import subprocess
import sys
import uuid
from collections import Counter
from pathlib import Path

from . import board_repo, contract, kicad, lc
from .part import ROOT, read_toml

G = 2.54
FONT = "(effects (font (size 1.27 1.27)){})"
STUB = 7 * G
PAGE = (431.8, 279.4)  # USLedger

# Parts without a library entry: drawn here with the pins of KiCad's own symbols, so KiCad can update them from its libraries.
PLAIN = {
    "hole": ("Mechanical:MountingHole_Pad", "MountingHole_Pad", "H", "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
             '(circle (center 0 1.27) (radius 1.27) (stroke (width 1.27) (type default)) (fill (type none)))', [("1", 0, -2.54, 90, 1.27)]),
    "resistor": ("Device:R", "R", "R", "Resistor_SMD:R_0603_1608Metric",
                 '(rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none)))',
                 [("1", 0, 3.81, 270, 1.27), ("2", 0, -3.81, 90, 1.27)]),
    "flag": ("power:PWR_FLAG", "PWR_FLAG", "#FLG", "",
             '(polyline (pts (xy 0 0) (xy 0 1.27) (xy -1.016 1.905) (xy 0 2.54) (xy 1.016 1.905) (xy 0 1.27)) (stroke (width 0) (type default)) (fill (type none)))',
             [("1", 0, 0, 90, 0)]),
    "ground": ("power:GND", "GND", "#PWR", "",
               '(polyline (pts (xy 0 0) (xy 0 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27) (xy 0 -1.27)) '
               '(stroke (width 0) (type default)) (fill (type none)))', [("1", 0, 0, 270, 0)]),
}


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def span(text, i):
    """End index of the bracket that opens at i, quoted text skipped."""
    depth, quoted = 0, False
    while True:
        c = text[i]
        if quoted:
            i += c == "\\"
            quoted = c != '"'
        elif c == '"':
            quoted = True
        else:
            depth += (c == "(") - (c == ")")
            if not depth:
                return i + 1
        i += 1


def ports(text):
    """{port: shape} of a sheet's hierarchical labels, in file order."""
    return dict(re.findall(r'\(hierarchical_label "([^"]+)"\s*\(shape (\w+)\)', text))


def number(ref, base):
    letters, n = re.fullmatch(r"(\D+)(\d+)", ref).groups()
    return f"{letters}{base + int(n)}"


def _room(text, extra):
    """Shift each Reference left by `extra` characters where its value stands to the right on the same line."""
    at = r'\(property "{}" "[^"]*"\s*\(at (\S+) (\S+) '
    out, end = [], 0
    for m in re.finditer(at.format("Reference"), text):
        v = re.compile(at.format("Value")).search(text, m.end())
        if v and v[2] == m[2] and float(v[1]) > float(m[1]) and "(lib_id" in text[text.rfind("\n\t(", 0, m.start()):m.start()]:
            out += [text[end:m.start(1)], f"{float(m[1]) - 1.1 * extra:.2f}"]
            end = m.end(1)
    return "".join(out) + text[end:]


def renumber(text, project, paths):
    """A block sheet with one reference per instance: `paths` is {sheet path: base number}."""
    text = _room(text, max(len(str(b)) for b in paths.values()) - 1)
    out, end = [], 0
    for m in re.finditer(r"\(instances\b", text):
        if m.start() < end:
            continue
        stop = span(text, m.start())
        old = text[m.start():stop]
        ref, unit = re.search(r'\(reference "([^"]+)"\)', old)[1], re.search(r"\(unit (\d+)\)", old)[1]
        new = "".join(f'\n\t\t\t\t(path "{p}"\n\t\t\t\t\t(reference "{number(ref, base)}")\n\t\t\t\t\t(unit {unit})\n\t\t\t\t)' for p, base in paths.items())
        out += [text[end:m.start()], f"(instances\n\t\t\t(project {q(project)}{new}\n\t\t\t)\n\t\t)"]
        end = stop
    return "".join(out) + text[end:]


def _strip(node):
    """A sheet without what differs per board or per KiCad save: references, instances, file header."""
    if not isinstance(node, list):
        return node
    if node[:2] == ["property", "Reference"]:
        return node[:2]
    return [_strip(c) for c in node if not (isinstance(c, list) and c and c[0] in ("instances", "generator", "generator_version", "sheet_instances"))]


def _items(text):
    return Counter(repr(_strip(c)) for c in kicad.parse(text) if isinstance(c, list) and c[0] not in ("instances", "generator", "generator_version", "sheet_instances"))


def differences(want, got):
    """What changed between two sheets, as short lines ('' lines never); [] when only references differ."""
    if want == got:
        return []
    try:
        a, b = _items(want), _items(got)
    except (IndexError, ValueError) as e:
        return [f"cannot be read ({e})"]
    kinds = lambda c: Counter(k.split("'")[1] for k in c.elements())  # noqa: E731
    gone, new = kinds(a - b), kinds(b - a)
    return [f"{k}: {gone[k]} removed or changed, {new[k]} added or changed" for k in sorted(gone | new)]


class Sheet:
    """KiCad items of one sheet; `path` is its instance path."""

    def __init__(self, project, name, path):
        self.project, self.name, self.path = project, name, path
        self.items, self.symbols, self.nets, self.ends, self.n = [], {}, Counter(), [], 0

    def uid(self, *key):
        self.n += not key
        return uuid.uuid5(uuid.NAMESPACE_URL, f"agenteda/{self.project}/{self.name}/{key or self.n}")

    def line(self, kind, *pts):
        self.items.append(f'({kind} (pts {" ".join(f"(xy {x:.2f} {y:.2f})" for x, y in pts)}) (stroke (width 0) (type default)) (uuid "{self.uid()}"))')

    def text(self, s, x, y, size=1.27, bold=False):
        self.items.append(f'(text {q(s)} (exclude_from_sim no) (at {x:.2f} {y:.2f} 0) (effects (font (size {size} {size}){" (bold yes)" if bold else ""}) '
                          f'(justify left top)) (uuid "{self.uid()}"))')

    def label(self, net, x, y, justify="left bottom"):
        self.items.append(f'(label {q(net)} (at {x:.2f} {y:.2f} 0) {FONT.format(f" (justify {justify})")} (uuid "{self.uid()}"))')

    def end(self, net, x, y, dx, dy=0):
        """A pin at x, y whose stub leaves in direction dx, dy: drawn by finish(), when it is known who else is on the net."""
        self.ends.append((net, x, y, dx, dy))
        if net:
            for n in expand(net):
                self.nets[n] += 1

    def finish(self):
        """Draw every stub; return the nets (and pins) that stand alone."""
        alone = []
        for net, x, y, dx, dy in self.ends:
            if not net or all(self.nets[n] < 2 for n in expand(net)):
                self.items.append(f'(no_connect (at {x:.2f} {y:.2f}) (uuid "{self.uid()}"))')
                alone += [net] if net else []
                continue
            x2, y2 = x + dx * STUB, y + dy * G
            self.line("bus" if "[" in net else "wire", (x, y), (x2, y2))
            self.label(net, x2, y2, "right bottom" if dx > 0 else "left bottom")
        return alone

    def block(self, name, file, shapes, at, left, right, nets, page, notes=(), width=18 * G):
        """A sheet symbol; ports on neither side fill the shorter one. Returns its uuid and bottom edge."""
        left, right, (x, y) = list(left), list(right), at
        for p in sorted(shapes, key=lambda p: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", p)]):
            if p not in left and p not in right:
                (left if len(left) <= len(right) else right).append(p)
        uid, h = self.uid("sheet", name), G * (max(len(left), len(right)) + 1)
        pins = []
        for side, names in ((-1, left), (1, right)):
            for i, p in enumerate(names):
                if not p:
                    continue
                px, py = x + (width if side > 0 else 0), y + G * (i + 1)
                pins.append(f'(pin {q(p)} {shapes[p]} (at {px:.2f} {py:.2f} {0 if side > 0 else 180}) '
                            f'{FONT.format(" (justify right)" if side > 0 else " (justify left)")} (uuid "{self.uid("pin", name, p)}"))')
                self.end(nets.get(p, p), px, py, side)
        self.items.append(
            f'(sheet (at {x:.2f} {y:.2f}) (size {width:.2f} {h:.2f}) (stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0)) (uuid "{uid}") '
            f'(property "Sheetname" {q(name)} (at {x:.2f} {y - 0.8:.2f} 0) {FONT.format(" (justify left bottom)")}) '
            f'(property "Sheetfile" {q(file)} (at {x:.2f} {y + h + 0.8:.2f} 0) {FONT.format(" (justify left top)")}) '
            f'{" ".join(pins)} (instances (project {q(self.project)} (path "{self.path}" (page "{page}")))))')
        for i, note in enumerate(notes):
            self.text(note, x, y + h + G * (i + 1.5))
        return uid, y + h

    def part(self, ref, lib_id, symbol, at, nets, value=None, footprint=None):
        """A library symbol, each pin on a labelled stub."""
        x, y = at
        self.symbols[lib_id] = re.sub(r'\(symbol "[^"]*"', lambda m: f"(symbol {q(lib_id)}", kicad.dump(symbol), count=1)
        props = []
        for p in (c for c in symbol if isinstance(c, list) and c[0] == "property"):
            text = {"Reference": ref, "Value": value or p[2], "Footprint": footprint if footprint is not None else p[2]}.get(p[1], p[2])
            px, py = (float(v) for v in next(c for c in p if isinstance(c, list) and c[0] == "at")[1:3])
            hide = any(isinstance(c, list) and c[:2] == ["hide", "yes"] for c in p)
            props.append(f'(property {q(p[1])} {q(text)} (at {x + px:.2f} {y - py:.2f} 0) {"(hide yes) " if hide else ""}{FONT.format("")})')
        pins = {}
        for p in kicad.find_all(symbol, "pin"):
            if len(p) > 2 and isinstance(p[1], str) and kicad.field(p, "number") not in pins:
                pins[kicad.field(p, "number")] = [float(v) for v in next(c for c in p if isinstance(c, list) and c[0] == "at")[1:4]]
        missing = [n for n in nets if n not in pins]
        if missing:
            raise ValueError(f"{ref} ({lib_id}) has no pin {', '.join(missing)}")
        for n, (px, py, angle) in pins.items():
            dx, dy = {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}[int(angle)]
            if not ref.startswith("#"):
                self.end(nets.get(n), x + px, y - py, dx, dy)
        self.items.append(
            f'(symbol (lib_id {q(lib_id)}) (at {x:.2f} {y:.2f} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{self.uid("part", ref)}") '
            f'{" ".join(props)} {" ".join(f"(pin {q(n)} (uuid {q(self.uid("pin", ref, n))}))" for n in pins)} '
            f'(instances (project {q(self.project)} (path "{self.path}" (reference {q(ref)}) (unit 1)))))')

    def dump(self, uid, title, root=False):
        head = (f'(kicad_sch (version 20260306) (generator "agenteda") (generator_version "1.0") (uuid "{uid}") (paper "USLedger") '
                f'(title_block {title}) (lib_symbols {" ".join(self.symbols.values())}) ')
        return kicad.dump(kicad.parse(head + " ".join(self.items) + (' (sheet_instances (path "/" (page "1")))' if root else "") + ")")) + "\n"


def expand(net):
    """EN[0..3] -> EN0 to EN3."""
    m = re.fullmatch(r"(.+)\[(\d+)\.\.(\d+)\]", net)
    return [f"{m[1]}{i}" for i in range(int(m[2]), int(m[3]) + 1)] if m else [net]


def plain(kind):
    lib_id, value, letter, footprint, body, pins = PLAIN[kind]
    electric = {"ground": "power_in", "flag": "power_out"}.get(kind, "passive")
    drawn = " ".join(f'(pin {electric} line (at {x} {y} {a}) (length {ln}) (name "~" {FONT.format("")}) (number "{n}" {FONT.format("")}))'
                     for n, x, y, a, ln in pins)
    dy = {"hole": 5.08, "resistor": 1.27, "ground": -5.08, "flag": 5.08}[kind]
    dx = 5.08 if kind == "resistor" else 0
    text = (f'(symbol "{value}" {"(power global) " if kind in ("ground", "flag") else ""}(pin_numbers (hide yes)) (pin_names (offset 0) (hide yes)) (exclude_from_sim no) (in_bom yes) (on_board yes) '
            f'(property "Reference" "{letter}" (at {dx} {dy} 0) {"(hide yes) " if kind in ("ground", "flag") else ""}{FONT.format("")}) '
            f'(property "Value" "{value}" (at {dx} {dy - 2.54 if kind == "resistor" else dy + (2.54 if kind == "hole" else 0)} 0) {FONT.format("")}) '
            f'(property "Footprint" "{footprint}" (at 0 0 0) (hide yes) {FONT.format("")}) (property "Datasheet" "" (at 0 0 0) (hide yes) {FONT.format("")}) '
            f'(symbol "{value}_0_1" {body}) (symbol "{value}_1_1" {drawn}))')
    return lib_id, kicad.parse(text)


def library_symbol(value, root=ROOT):
    """(lib_id, symbol) from the built library (python -m eda.kicad build)."""
    for f in sorted((Path(root) / "out" / "kicad").glob("AgentEDA_*.kicad_sym")):
        for s in kicad.read(f):
            if isinstance(s, list) and s[0] == "symbol" and s[1] == value:
                if any(isinstance(c, list) and c[0] == "extends" for c in s):
                    raise ValueError(f"{value} is a derived symbol: name its base part")
                return f"{f.stem}:{value}", s
    raise ValueError(f"no symbol {value} in out/kicad (python -m eda.kicad build)")


def fill_in(note, design):
    """A note with {key} or {key*1e6} from the block's [design]."""
    def value(m):
        return f"{design[m[1]] * float(m[2] or 1):g}"
    return re.sub(r"\{(\w+)(?:\*([\d.e+-]+))?\}", value, note)


class Board:
    def __init__(self, folder, root=ROOT):
        self.dir, self.root = Path(folder).resolve(), Path(root)
        self.cfg = read_toml(self.dir / "board.toml")
        self.name = name = self.cfg.get("name", self.dir.name)  # a repository may be cloned under any folder name
        self.top = self.dir / f"{name}.kicad_sch"
        self.uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"agenteda/{name}/root"))
        self.sheets = {}  # top sheet name -> uuid; the engineer may have drawn a sheet anew
        if self.top.exists():
            tree = kicad.read(self.top)
            self.uuid = kicad.field(tree, "uuid")
            for s in (c for c in tree if isinstance(c, list) and c[0] == "sheet"):
                self.sheets[next(p[2] for p in s if isinstance(p, list) and p[:2] == ["property", "Sheetname"])] = \
                    (kicad.field(s, "uuid"), {p[1] for p in s if isinstance(p, list) and p[0] == "pin"})
        for b in self.cfg["block"]:
            unknown = {*b.get("nets", {}), *b.get("each", []), *b.get("left", []), *b.get("right", [])} - {"", *ports(self.master(b))}
            if unknown:
                raise ValueError(f"{b['name']} has no port {', '.join(sorted(unknown))}")

    def master(self, b):
        return (self.root / "blocks" / b["name"] / f"{b['name']}.kicad_sch").read_text(encoding="utf-8")

    def title(self, name, text):
        c = self.cfg
        return (f'(title {q(name)}) (date {q(c["date"])}) (rev {q(c["rev"])}) (company {q(c["company"])}) (comment 1 {q(c["repo"])}) '
                f'(comment 2 {q(text)}) (comment 3 {q("Author: " + c["author"])})')

    def copies(self, b):
        lo, hi = b.get("repeat", (0, 0))
        return range(lo, hi + 1)

    def design(self, b):
        return read_toml(self.root / "blocks" / b["name"] / "topology.toml")["design"]

    def outside(self, b):
        """{port: shape} of a repeated block's own sheet: a bus for each `each` port, every other port as it is."""
        lo, hi = b["repeat"]
        return {f"{p}[{lo}..{hi}]" if p in b.get("each", []) else p: s for p, s in ports(self.master(b)).items()}

    def side(self, b, key):
        lo, hi = b.get("repeat", (0, 0))
        return [f"{p}[{lo}..{hi}]" if p in b.get("each", []) else p for p in b.get(key, [])]

    def path_of(self, sheet):
        uid = self.sheets.get(sheet, (Sheet(self.name, "top", "").uid("sheet", sheet),))[0]
        return f"/{self.uuid}/{uid}"

    def repeat_sheet(self, b, page):
        """(text, {sheet path: base number}) of the sheet that holds every copy of a repeated block."""
        s, shapes, paths = Sheet(self.name, b["sheet"], self.path_of(b["sheet"])), ports(self.master(b)), {}
        rows = max(len(b.get("left", [])), len(b.get("right", [])), (len(shapes) + 1) // 2) + 5
        n, per = len(self.copies(b)), max(1, int((PAGE[1] - 40) // (rows * G)))
        if n > 3 * per:
            raise ValueError(f"{b['sheet']}: {n} copies do not fit on one sheet (at most {3 * per})")
        for k, i in enumerate(self.copies(b)):
            at = (round((120 + 100 * (k // per)) / G) * G, round((25 + rows * G * (k % per)) / G) * G)
            nets = {p: f"{p}{i}" for p in b.get("each", [])}
            uid, _ = s.block(f"{b['as']}{i}", f"{b['name']}.kicad_sch", shapes, at, b.get("left", []), b.get("right", []), nets, page + k)
            paths[f"{s.path}/{uid}"] = b["ref"] + k * b.get("ref_step", 100)
        for i, (p, shape) in enumerate(self.outside(b).items()):
            x, y = 15 * G, G * (10 + 2 * i)
            s.end(p, x, y, 1)
            s.items.append(f'(hierarchical_label {q(p)} (shape {shape}) (at {x:.2f} {y:.2f} 180) {FONT.format(" (justify right)")} (uuid "{s.uid()}"))')
        s.finish()
        lo, hi = b["repeat"]
        s.text(f"{b['as']}{lo} to {b['as']}{hi}: {n} copies of {b['name']}. Drawn by eda.board from board.toml; do not edit.", 15 * G, 5 * G)
        return s.dump(s.uid("root"), self.title(b["sheet"], f"{b['name']}, {b['as']}{lo} to {b['as']}{hi}")), paths

    def locked(self):
        """{file name: text} of everything in locked/, and the pins the top sheet's symbols should have {sheet: ports}."""
        files, paths, pins, page = {}, {}, {}, 2
        for b in self.cfg["block"]:
            if "repeat" in b:
                files[f"{b['sheet']}.kicad_sch"], where = self.repeat_sheet(b, page + 1)
                pins[b["sheet"]] = set(self.outside(b))
            else:
                where, pins[b["as"]] = {self.path_of(b["as"]): b["ref"]}, set(ports(self.master(b)))
            page += 1 + ("repeat" in b) * len(self.copies(b))
            paths.setdefault(b["name"], {}).update(where)
        for b in self.cfg["block"]:
            files[f"{b['name']}.kicad_sch"] = renumber(self.master(b), self.name, paths[b["name"]])
        return files, pins

    def draw_top(self):
        """(text, nets that stand alone) of the top sheet."""
        s, page = Sheet(self.name, "top", f"/{self.uuid}"), 2
        for b in self.cfg["block"]:
            rep = "repeat" in b
            shapes = self.outside(b) if rep else ports(self.master(b))
            name = b["sheet"] if rep else b["as"]
            notes = [fill_in(n, self.design(b)) for n in b.get("notes", [])]
            s.block(name, f"locked/{name if rep else b['name']}.kicad_sch", shapes, [G * v for v in b["at"]], self.side(b, "left"), self.side(b, "right"),
                    b.get("nets", {}), page, notes, G * b.get("width", 18))
            page += 1 + rep * len(self.copies(b))
        for p in self.cfg.get("part", []):
            lib_id, sym = plain(p["plain"]) if "plain" in p else library_symbol(p["part"], self.root)
            at = [G * v for v in p["at"]]
            s.part(p["ref"], lib_id, sym, at, p["nets"], p.get("value"))
            for i, n in enumerate(p.get("notes", [])):
                s.text(n, at[0] - 6 * G, at[1] + G * (p.get("note_dy", 4) + i))
        gx, gy = (G * v for v in self.cfg["ground_at"])  # one ground symbol names the net GND, so KiCad's own GND symbols join it
        s.part("#PWR01", *plain("ground"), (gx, gy), {})
        for i, net in enumerate(["GND", *self.cfg.get("fed_by_connector", [])]):  # nets no output pin drives: a flag tells KiCad's ERC they are fed
            y = gy + (4 * i + 2 * (i > 0)) * G
            s.part(f"#FLG{i + 1:02d}", *plain("flag"), (gx + 2 * G, y), {})
            for x1, x2 in ([(gx, gx + 2 * G)] if not i else []) + [(gx + 2 * G, gx + 7 * G)]:
                s.line("wire", (x1, y), (x2, y))
            s.label(net, gx + 7 * G, y, "right bottom")
        alone = s.finish()
        return s.dump(self.uuid, self.title(self.name, self.cfg["title"]), root=True), alone


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write_locked(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.chmod(0o644)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o444)


def keep_edited(b, path):
    keep = b.dir / "edited" / path.name
    keep.parent.mkdir(exist_ok=True)
    keep.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return f"locked/{path.name}: the edited sheet is kept in edited/{path.name}"


def read_lock(b):
    f = b.dir / "locked" / "blocks.lock"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"sheets": {}}


def check(folder, root=ROOT, restore=True):
    """(problem lines, note lines) of a drawn board."""
    b = Board(folder, root)
    files, pins = b.locked()
    lock, problems, notes = read_lock(b)["sheets"], [], []
    for f in sorted({p.name for p in (b.dir / "locked").glob("*.kicad_sch")} - set(files)):
        notes.append(f"locked/{f}: no longer used by board.toml")
    for f, new in files.items():
        path = b.dir / "locked" / f
        got = path.read_text(encoding="utf-8") if path.exists() else None
        if got is not None and sha(got) == lock.get(f):
            if differences(new, got):
                notes.append(f"locked/{f}: AgentEDA or board.toml has a newer version; draw takes it over")
            path.chmod(0o444)  # git does not keep read-only
            continue
        diff = ["missing"] if got is None else differences(new, got)
        problems += [f"locked/{f}: {d}" for d in diff]
        if diff and restore and sha(new) == lock.get(f):
            if got is not None:
                problems.append(keep_edited(b, path))
            write_locked(path, new)
            problems.append(f"locked/{f}: restored")
        elif diff:
            problems.append(f"locked/{f}: not restored" + (": the block has changed since; take the sheet from the board's git history" if restore else ""))
    for sheet, want in pins.items():
        have = b.sheets.get(sheet, (None, set()))[1]
        if sheet not in b.sheets:
            problems.append(f"top sheet: no sheet named {sheet}")
        elif have != want:
            problems.append(f"top sheet, {sheet}: add pins {sorted(want - have)}, remove {sorted(have - want)}")
    problems += [f"contract, {net}: {text}" for state, net, _, text in contract.check(contract.board_nets(b.dir, b.root), b.root) if state == "FAIL"]
    if restore:
        from . import board_docs
        notes += board_docs.stale(b)
        notes += [f"{f} is missing or older than AgentEDA's: `eda.board repo` writes it" for f in board_repo.outdated(b.dir, b.root)]
    return problems, notes


def draw(folder, root=ROOT):
    b = Board(folder, root)
    if not b.top.exists():
        text, alone = b.draw_top()
        b.top.write_text(text, encoding="utf-8")
        pro = b.dir / f"{b.name}.kicad_pro"
        if not pro.exists():
            pro.write_text(json.dumps({"meta": {"filename": f"{b.name}.kicad_pro", "version": 3}}, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {b.top.name}; {len(alone)} ports not connected: {' '.join(alone)}")
        b = Board(folder, root)
    else:
        print(f"kept {b.top.name}: it is the engineer's")
    for f in board_repo.write(b.dir, b.root):
        print(f"wrote {f}")
    old, files = read_lock(b)["sheets"], b.locked()[0]
    for f, text in files.items():
        path = b.dir / "locked" / f
        if path.exists() and sha(path.read_text(encoding="utf-8")) != old.get(f) and differences(text, path.read_text(encoding="utf-8")):
            print(keep_edited(b, path))
        write_locked(path, text)
        print(f"wrote locked/{f}")
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=b.root, capture_output=True, text=True)
    versions = {n: lc.version(lc.Item(b.root / "blocks" / n)) for n in sorted({x["name"] for x in b.cfg["block"]})}
    write_locked(b.dir / "locked" / "blocks.lock", json.dumps({"agenteda": git.stdout.strip(), "blocks": versions, "sheets": {f: sha(t) for f, t in files.items()}}, indent=2) + "\n")
    return check(folder, root, restore=False)


def propose_pins(folder, root=ROOT):
    """{port: net} for the repeated nets that no processor pin carries yet: pins next to each other, one run per copy. Never a pin the bootloader or the
    debug port uses, a weak one (PC13 to PC15) or an analog one (_C); every `interrupt` signal gets its own EXTI line (the pin's number)."""
    b = Board(folder, root)
    mcu = next(x for x in b.cfg["block"] if "pinmap" in read_toml(b.root / "blocks" / x["name"] / "topology.toml") and x["name"].startswith("STM32"))
    rep = next(x for x in b.cfg["block"] if "repeat" in x)
    topo = read_toml(b.root / "blocks" / mcu["name"] / "topology.toml")
    role = next(r["part"] for r in topo["role"].values() if r["part"].startswith("STM32"))
    raw = read_toml(next((b.root / "parts").glob(f"*/{role}/component.toml")))
    never = {*topo["pinmap"]["bootloader"], *topo["pinmap"]["debug"], "PC13", "PC14", "PC15"}
    free = [p["name"].split("-")[0] for p in sorted(raw["pin"], key=lambda p: int(p["number"]))]
    free = [p for p in free if p in ports(b.master(mcu)) and re.fullmatch(r"P[A-H]\d+", p) and p not in never]
    signals, irq = rep["pins"], set(rep.get("interrupt", []))
    best = None
    for start in range(len(free)):
        at, lines, got = start, set(), {}
        for i in b.copies(rep):
            while at + len(signals) <= len(free):
                run = free[at:at + len(signals)]
                fresh = []
                for p in run:
                    line = int(re.sub(r"\D", "", p))
                    if line not in lines and line not in [int(re.sub(r"\D", "", f)) for f in fresh]:
                        fresh.append(p)
                if len(fresh) >= len(irq):
                    ints = iter(fresh[:len(irq)])
                    rest = iter([p for p in run if p not in fresh[:len(irq)]])
                    for sig in signals:
                        got[next(ints if sig in irq else rest)] = f"{sig}{i}"
                    lines |= {int(re.sub(r"\D", "", p)) for p in fresh[:len(irq)]}
                    at += len(signals)
                    break
                at += 1
        if len(got) == len(signals) * len(b.copies(rep)) and (best is None or at - start < best[0]):
            best = (at - start, got)
    if best is None:
        raise ValueError("not enough free pins")
    return best[1]


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or args[0] not in ("draw", "check", "docs", "updates", "repo", "pins"):
        print(__doc__)
        return 2
    try:
        if args[0] == "pins":
            print("nets = {" + ", ".join(f'{p} = "{n}"' for p, n in propose_pins(args[1]).items()) + "}")
            return 0
        if args[0] == "updates":
            from . import board_updates
            name, n, text = board_updates.run(args[1])
            print(f"{text}PASS: {name}, {n} blocks and parts with changes in AgentEDA")
            return 0
        if args[0] == "docs":
            from . import board_docs
            for ln in board_docs.docs(Board(args[1])):
                print(f"  LOOK | {ln}")
        problems, notes = {"draw": draw, "repo": board_repo.repo}.get(args[0], check)(args[1])
    except (ValueError, KeyError, FileNotFoundError) as e:
        problems, notes = [str(e)], []
    for kind, lines in (("NOTE", notes), ("PROBLEM", problems)):
        for ln in lines:
            print(f"  {kind} | {ln}")
    print(f"{'FAIL' if problems else 'PASS'}: {Path(args[1]).resolve().name}, {len(problems)} problems, {len(notes)} notes")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
