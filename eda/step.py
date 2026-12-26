"""Check a part's 3D model against its datasheet body rows and its footprint.

    python -m eda.step [<Value> ...]
        Opens each part's .step (all parts when none is named), places it as the footprint's (model ...) line does, and
        prints one line per part: `<Value> | OK|DIFF|UNCHECKED | <size x, y, z> | <findings>`, then PASS or FAIL with
        counts. Exit 1 on any DIFF.

    python -m eda.step fit <Value>
        Scales the part's own .step in z to the datasheet's nominal height and checks it again. Only for a block model
        (flat, square faces, standing on z = 0), such as a chip resistor drawn at a generic height. The footprint, and
        so its review mark, does not change.

    python -m eda.step draw <Value>
        Draws the part's .step from its datasheet rows and checks it, for a part that has no usable model from its maker. The part
        names the shape in [model] draw (eda/step_shapes.py lists the shapes and the rows each one reads); the sizes are nominal
        (stacked_frame: the HIGHEST height). It never replaces a file it did not draw.

Checks:
  drawn     a model this script drew is exactly what its rows and footprint give now.
  seated    the lowest point is at the board surface (SEAT_TOL_MM): a model on edge or sunk into the board fails. The
            finding names the quarter turns that lay it flat. A part whose pins or shell stakes go through the board
            names their datasheet length in [model] (below_board = "<param key>"): the lowest point must then lie that
            far below the surface, and the height is counted from the surface.
  turned    the long side of the model runs along the long side of the pads (skipped for near-square outlines and
            for a model this script drew: its terminals stand in the pads by construction).
  height, length, width
            the size is inside the datasheet row's min and max (SIZE_TOL_MM allowed). Rows come from an optional
            [model] table in component.toml (height = "<param key>", or a list of keys), else from mechanical rows whose
            key says so: length, width, thickness_t, dim_l, dim_w, dim_t, with any suffix. With several rows (one per
            dielectric) the union of their ranges counts. A row with only a typ counts as that size exactly. A size with no row is
            listed as `no row`, never as OK. Solids whose name starts with [model] flexible (the EMI fingers of a jack, which
            the maker leaves out of the body size) are left out of the size.
UNCHECKED: step = "none" or "embedded", or a file this reader cannot place (no known length unit, no vertices).

The size is the bounding box of the solids' vertices, assembly placements and units applied. It equals OpenCASCADE's
(KiCad's kernel) within 0.02 mm on every model in the library (tests/test_step.py holds those reference sizes).
"""

import math
import re
import sys
from pathlib import Path

from . import kicad, step_draw, step_shapes
from .part import find, part_dirs, read_toml

SEAT_TOL_MM = 0.15  # DESIGN CHOICE: package standoff and vendor rounding stay below this
SIZE_TOL_MM = 0.05  # DESIGN CHOICE: vendor models round inch sizes (0.022 in = 0.559 mm for a 0.55 mm maximum)
SQUARE_MM = 0.6     # outlines whose sides differ less than this have no long side to compare
PREFIX = {"$": 1000.0, ".MILLI.": 1.0, ".CENTI.": 10.0, ".MICRO.": 1e-3}
ROWS = {"height": r"(?:thickness_t|dim_t|height)(?:_|$)", "length": r"(?:length|dim_l)(?:_|$)",
        "width": r"(?:width|dim_w)(?:_|$)"}
NUM = r"[-+]?\d*\.?\d+(?:\.)?(?:[Ee][-+]?\d+)?"


def _refs(text):
    return [int(i) for i in re.findall(r"#(\d+)", text)]


class Step:
    """Entities of a STEP file and the placed vertices of its solids, in mm."""

    def __init__(self, text, skip=None):
        """skip: leave out the solids whose name starts with this."""
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        self.e = {int(i): b for i, b in re.findall(r"#(\d+)\s*=\s*(.*?);\s*(?=#|ENDSEC)", text, re.S)}
        if not self.e:
            raise ValueError("no STEP entities")
        if skip:
            self.e = {i: b for i, b in self.e.items() if not b.startswith(f"MANIFOLD_SOLID_BREP('{skip}")}

    def _vec(self, i):
        m = re.search(r"\(\s*([^()]*)\)\s*\)\s*$", self.e[i])
        v = tuple(float(x) for x in m[1].split(","))
        if len(v) != 3:
            raise ValueError(f"#{i}: not a 3D point")
        return v

    def _axes(self, i, scale):
        """(x, y, z unit vectors, origin in mm) of an AXIS2_PLACEMENT_3D."""
        args = [a.strip() for a in re.search(r"\((.*)\)", self.e[i], re.S)[1].split(",")][-3:]
        o = tuple(scale * c for c in self._vec(_refs(args[0])[0]))
        z = _unit(self._vec(_refs(args[1])[0])) if "#" in args[1] else (0.0, 0.0, 1.0)
        a = self._vec(_refs(args[2])[0]) if "#" in args[2] else ((1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0))
        d = sum(p * q for p, q in zip(a, z))
        x = _unit(tuple(p - d * q for p, q in zip(a, z)))
        return x, _cross(z, x), z, o

    def _scale(self, rep):
        """mm per length unit of a representation, from its context's GLOBAL_UNIT_ASSIGNED_CONTEXT."""
        ctx = self.e.get(_refs(self.e[rep])[-1], "")
        m = re.search(r"GLOBAL_UNIT_ASSIGNED_CONTEXT\s*\(\s*\((.*?)\)", ctx, re.S)
        for u in _refs(m[1]) if m else []:
            s = self._unit_mm(u)
            if s:
                return s
        raise ValueError("no known length unit")

    def _unit_mm(self, u):
        body = self.e.get(u, "")
        if "LENGTH_UNIT" not in body:
            return None
        si = re.search(r"SI_UNIT\s*\(\s*([^,]+?)\s*,\s*\.METRE\.", body)
        if si:
            return PREFIX.get(si[1])
        conv = re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'[^']*'\s*,\s*#(\d+)", body)
        if conv:
            measure = self.e.get(int(conv[1]), "")
            v = re.search(rf"LENGTH_MEASURE\s*\(\s*({NUM})\s*\)", measure)
            base = next((s for s in map(self._unit_mm, _refs(measure)) if s), None)
            return float(v[1]) * base if v and base else None
        return None

    def points(self):
        """Every vertex of the model's solids, placed, in mm."""
        kind = re.compile(r"(?:\w+_)?SHAPE_REPRESENTATION\s*\(")
        reps = {i: b for i, b in self.e.items() if kind.match(b) and not b.startswith("CONTEXT_DEPENDENT")
                and not b.startswith("SHAPE_DEFINITION")}
        same, placed = {}, []  # placed: (child rep, parent rep, from axes, to axes)
        for b in self.e.values():
            if "REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION" in b:
                child, parent = _refs(re.search(r"REPRESENTATION_RELATIONSHIP\s*\((.*?)\)", b, re.S)[1])[-2:]
                t = _refs(re.search(r"WITH_TRANSFORMATION\s*\((.*?)\)", b, re.S)[1])[0]
                frm, to = _refs(self.e[t])[-2:]
                placed.append((child, parent, self._axes(frm, self._scale(child)), self._axes(to, self._scale(parent))))
            elif b.startswith("SHAPE_REPRESENTATION_RELATIONSHIP"):
                a, c = _refs(b)[-2:]
                same.setdefault(a, set()).add(c)
                same.setdefault(c, set()).add(a)

        for i, b in reps.items():  # a solid placed as a mapped item: the same as an assembly placement
            for k in _refs(b):
                if self.e.get(k, "").startswith("MAPPED_ITEM"):
                    source, target = _refs(self.e[k])[-2:]
                    origin, child = _refs(self.e[source])[-2:]
                    placed.append((child, i, self._axes(origin, self._scale(child)), self._axes(target, self._scale(i))))

        def group(i):
            seen, todo = {i}, [i]
            while todo:
                for k in same.get(todo.pop(), ()):
                    if k not in seen:
                        seen.add(k)
                        todo.append(k)
            return seen

        def items(i):  # a representation's own items: not its context
            return _refs(reps[i])[:-1]

        def solids(i):
            return {k for k in items(i) if not self.e.get(k, "").startswith("AXIS2")}

        def vertices(i):
            out, seen, todo, scale = [], set(), list(items(i)), self._scale(i)
            while todo:
                j = todo.pop()
                body = self.e.get(j)
                if j in seen or body is None:
                    continue
                seen.add(j)
                if body.startswith("VERTEX_POINT"):
                    out.append(tuple(scale * c for c in self._vec(_refs(body)[0])))
                elif not body.startswith("MAPPED_ITEM"):  # those are in `placed`
                    todo += _refs(body)
            return out

        def world(i, depth=0):
            if depth > 12:
                raise ValueError("assembly nested too deeply")
            g = group(i)
            out = [p for r in g if r in reps for p in vertices(r)]
            for child, parent, frm, to in placed:
                if parent in g and child not in g:
                    out += [_move(p, frm, to) for p in world(child, depth + 1)]
            return out

        inside = set().union(*(group(c) for c, *_ in placed)) if placed else set()
        used = set().union(*(solids(i) for i in inside if i in reps)) if inside else set()
        out, done = [], set()
        for i in reps:
            # a representation that only lists a placed child's solid again is not a second copy of it
            if i in inside or i in done or (solids(i) and solids(i) <= used):
                continue
            done |= group(i)
            out += world(i)
        if not out:
            raise ValueError("no solid with vertices")
        return out


def _unit(v):
    n = math.sqrt(sum(c * c for c in v))
    return tuple(c / n for c in v)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _move(p, frm, to):
    q = [p[k] - frm[3][k] for k in range(3)]
    c = [sum(q[k] * frm[j][k] for k in range(3)) for j in range(3)]
    return tuple(to[3][k] + sum(c[j] * to[j][k] for j in range(3)) for k in range(3))


def bbox(points):
    """((x, y, z) lowest, (x, y, z) highest)."""
    return tuple(min(p[k] for p in points) for k in range(3)), tuple(max(p[k] for p in points) for k in range(3))


def turn(points, rx, ry, rz):
    """Points under KiCad's (rotate (xyz rx ry rz)): clockwise angles, applied about x, then y, then z."""
    for axis, deg in ((0, rx), (1, ry), (2, rz)):
        if deg % 360:
            c, s = math.cos(math.radians(-deg)), math.sin(math.radians(-deg))
            a, b = [(1, 2), (2, 0), (0, 1)][axis]
            new = []
            for p in points:
                q = list(p)
                q[a], q[b] = c * p[a] - s * p[b], s * p[a] + c * p[b]
                new.append(tuple(q))
            points = new
    return points


def placement(footprint):
    """(offset, scale, rotate) of the footprint's first (model ...) line; none when it has no such line."""
    model = next((c for c in kicad.read(footprint) if isinstance(c, list) and c and c[0] == "model"), [])
    out = []
    for name, default in (("offset", 0.0), ("scale", 1.0), ("rotate", 0.0)):
        node = next((c for c in model if isinstance(c, list) and c[0] == name), None)
        out.append(tuple(float(x) for x in node[1][1:4]) if node else (default,) * 3)
    return out


def size_rows(data):
    """{"height" | "length" | "width": [param key, ...]} from [model], else from the row keys."""
    params, given = data.get("param") or {}, data.get("model") or {}
    out = {}
    for what, pat in ROWS.items():
        if what in given:
            out[what] = [given[what]] if isinstance(given[what], str) else list(given[what])
        else:
            out[what] = [k for k, t in params.items() if re.match(pat, k) and t.get("kind") == "mechanical"
                         and t.get("unit") == "mm" and {"min", "max"} & t.keys()]
    return out


def _extent(ps):
    return tuple(max(p[i] + p[i + 2] / 2 for p in ps) - min(p[i] - p[i + 2] / 2 for p in ps) for i in (1, 2))


def check(folder, data=None):
    """(state, size or None, [finding, ...]) of one part directory."""
    folder = Path(folder)
    data = data or read_toml(folder / "component.toml")
    part, params = data["part"], data.get("param") or {}
    name, footprint = part.get("step", "none"), folder / part.get("kicad_footprint", "-")
    if name in ("none", "embedded"):  # "embedded": older parts; take the file out of the footprint
        return "UNCHECKED", None, [f'step = "{name}"']
    try:
        text = (folder / name).read_text(encoding="utf-8", errors="replace")
        raw = Step(text, (data.get("model") or {}).get("flexible")).points()
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        return "UNCHECKED", None, [f"{name}: {e}"]
    old = ""
    if (data.get("model") or {}).get("draw") and step_draw.DRAWN in text[:1000]:
        try:
            old = "" if draw_text(folder, data) == text else "drawn from older rows or another footprint: draw it again"
        except (ValueError, KeyError) as e:
            old = f"cannot be drawn from its rows any more: {e}"
    offset, scale, rotate = placement(footprint) if footprint.is_file() else ((0,) * 3, (1,) * 3, (0,) * 3)

    def put(rot):
        pts = turn([tuple(c * s for c, s in zip(p, scale)) for p in raw], *rot)
        return bbox([tuple(c + o for c, o in zip(p, offset)) for p in pts])

    tail = params.get((data.get("model") or {}).get("below_board"))
    deep = [-float(tail.get(k, tail.get("typ"))) for k in ("max", "min")] if tail else [0.0, 0.0]

    def seated(box):
        return deep[0] - SEAT_TOL_MM <= box[0][2] <= deep[1] + SEAT_TOL_MM

    def along(box):
        """False when the model's long side runs across the pads' long side."""
        ps = kicad.pads(footprint) if footprint.is_file() else []
        if not ps or step_draw.DRAWN in text[:1000]:
            return True
        pad, mod = _extent(ps), (box[1][0] - box[0][0], box[1][1] - box[0][1])
        a, b = pad[0] - pad[1], mod[0] - mod[1]
        return abs(a) < SQUARE_MM or abs(b) < SQUARE_MM or a * b > 0

    box = put(rotate)
    size = tuple(round(h - l, 3) for l, h in zip(*box))
    bad, notes = [old] if old else [], []
    if not seated(box) or not along(box):
        if not seated(box):
            bad.append(f"seated: lowest point at z = {box[0][2]:.2f} mm, "
                       + (f"datasheet {deep[0]:g} to {deep[1]:g} mm" if tail else "not on the board"))
        if not along(box):
            bad.append("turned: the model's long side runs across the pads' long side")
        # flat = the turns that lay the model on its thinnest side, long side along the pads; it then needs lifting too
        turns = [(x, y, z) for z in (0, 90) for x, y in ((0, 0), (90, 0), (270, 0), (0, 90), (0, 270))]
        flat = min(put(r)[1][2] - put(r)[0][2] for r in turns)
        fixes = [r for r in turns if put(r)[1][2] - put(r)[0][2] <= flat + 0.01 and along(put(r))]
        said = ["rotate (xyz %d %d %d)" % r + (f" and offset z {-put(r)[0][2]:+.2f}" if not seated(put(r)) else "")
                for r in fixes[:2]]
        bad[-1] += "; lies flat with " + " or with ".join(said) + " (one of them is upside down: look before choosing)"
    for what, keys in size_rows(data).items():
        i = 2 if what == "height" else None
        got = (box[1][2] if tail else size[2]) if i == 2 else (max if what == "length" else min)(size[0], size[1])
        rows = [params[k] for k in keys if isinstance(params.get(k), dict)]
        if not rows:
            notes.append(f"{what}: no row")
            continue
        exact = [float(t["typ"]) for t in rows if "typ" in t and not {"min", "max"} & t.keys()]
        lo = min([float(t["min"]) for t in rows if "min" in t] + exact, default=0.0)
        hi = max([float(t["max"]) for t in rows if "max" in t] + exact, default=math.inf)
        if not lo - SIZE_TOL_MM <= got <= hi + SIZE_TOL_MM:
            bad.append(f"{what}: model {got:.2f} mm, datasheet {lo:g} to {hi:g} mm ({', '.join(keys)})")
    return ("DIFF" if bad else "OK"), size, bad + notes


def fit(value):
    """Scale the part's STEP model in z to the datasheet's nominal height (the typ of its height row, else the middle)."""
    folder = find(value)[0]
    data = read_toml(folder / "component.toml")
    file, params = folder / data["part"]["step"], data.get("param") or {}
    rows = [params[k] for k in size_rows(data)["height"] if isinstance(params.get(k), dict)]
    if len(rows) != 1 or not ("typ" in rows[0] or {"min", "max"} <= rows[0].keys()):
        raise ValueError("needs one height row with a typ, or a min and a max")
    want = float(rows[0].get("typ", (rows[0].get("min", 0) + rows[0].get("max", 0)) / 2))
    text = file.read_bytes().decode("utf-8")  # bytes: the file keeps its line ends
    if re.search(r"=\s*(CYLINDRICAL|SPHERICAL|TOROIDAL|CONICAL|B_SPLINE)|=\s*(CIRCLE|ELLIPSE|ITEM_DEFINED_TRANSFORMATION|MAPPED_ITEM)", text):
        raise ValueError(f"{file.name} is not made of flat faces only: scaling it would distort it")
    slant = [d for d in re.findall(r"=\s*DIRECTION\s*\([^(]*\(([^)]*)\)", text) if sum(float(x) != 0 for x in d.split(",")) != 1]
    if slant:
        raise ValueError(f"{file.name} has slanted faces: scaling it would leave their directions wrong")
    box = bbox(Step(text).points())
    if abs(box[0][2]) > SEAT_TOL_MM:
        raise ValueError(f"{file.name} does not stand on z = 0")
    k = want / (box[1][2] - box[0][2])
    point = re.compile(r"(=\s*CARTESIAN_POINT\s*\([^(]*\([^,()]*,[^,()]*,)([^,()]*)(\))")
    file.write_bytes(point.sub(lambda m: f"{m[1]}{round(float(m[2]) * k, 6)!r}{m[3]}", text).encode("utf-8"))
    return box[1][2] - box[0][2], want


class Dims:
    """The part's mechanical rows in mm, by key, for a shape: dims(key) is the nominal size, dims(key, "max") one column."""

    def __init__(self, data):
        self.rows, self.names = data.get("param") or {}, data.get("model") or {}

    def _row(self, key):
        return self.rows.get(self.names.get(key, key))

    def has(self, key):
        return self._row(key) is not None

    def __call__(self, key, column=None):
        t = self._row(key)
        if t is None or t.get("unit") != "mm":
            raise ValueError(f"needs a row {key} in mm")
        if column:
            if column not in t:
                raise ValueError(f"row {key} has no {column}")
            return float(t[column])
        if "typ" in t:
            return float(t["typ"])
        limits = [float(t[k]) for k in ("min", "max") if k in t]
        if not limits:
            raise ValueError(f"row {key} has no number")
        return round(sum(limits) / len(limits), 6)


def draw_text(folder, data):
    """The STEP text of a part with [model] draw, from its rows and its footprint's pads alone."""
    shape = (data.get("model") or {}).get("draw")
    if shape not in step_shapes.SHAPES:
        raise ValueError(f"[model] draw = {shape!r}: name one of {', '.join(step_shapes.SHAPES)}")
    pads = {}
    for n, x, y, w, h in kicad.pads(folder / data["part"]["kicad_footprint"]):
        pads.setdefault(n, []).append((x, -y, w, h))  # a footprint counts y downwards, a model upwards
    return step_shapes.SHAPES[shape](folder.name, Dims(data), pads)


def seat(footprint):
    """Take out the offset, scale and turn that another maker's model needed: a drawn model stands in the footprint's own frame. True when
    the footprint changed."""
    if placement(footprint) == [(0.0,) * 3, (1.0,) * 3, (0.0,) * 3]:
        return False
    text = footprint.read_text(encoding="utf-8")
    at = text.index("(model")
    tail = text[at:]
    for name, zero in (("offset", "0 0 0"), ("scale", "1 1 1"), ("rotate", "0 0 0")):
        tail = re.sub(rf"(\({name}\s*\(xyz )[^)]*\)", rf"\g<1>{zero})", tail, count=1)
    footprint.write_text(text[:at] + tail, encoding="utf-8", newline="\n")
    return True


def draw(value):
    """Write the part's STEP model from its datasheet rows; return (file, (x, y, z) in mm)."""
    folder = find(value)[0]
    text = draw_text(folder, read_toml(folder / "component.toml"))
    file = folder / f"{folder.name}.step"
    if file.exists() and step_draw.DRAWN not in file.read_text(encoding="utf-8", errors="replace")[:1000]:
        raise ValueError(f"{file.name} is not a model this script drew: remove it first")
    file.write_text(text, encoding="utf-8", newline="\n")
    lo, hi = bbox(Step(text).points())
    return file, tuple(round(b - a, 3) for a, b in zip(lo, hi))


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if args[:1] == ["fit"]:
        if len(args) != 2:
            print("give one part: eda.step fit <Value>")
            return 2
        try:
            was, now = fit(args[1])
        except (ValueError, KeyError, OSError) as e:
            print(f"FAIL: {args[1]}: {e}; nothing written")
            return 1
        print(f"{args[1]} | height {was:.3f} -> {now:.3f} mm | footprint unchanged")
        args = args[1:]
    if args[:1] == ["draw"]:
        if len(args) != 2:
            print("give one part: eda.step draw <Value>")
            return 2
        try:
            file, size = draw(args[1])
        except (ValueError, KeyError, OSError) as e:
            print(f"FAIL: {args[1]}: {e}; nothing written")
            return 1
        print(f"{args[1]} | drew {file.name} | {' x '.join(f'{c:.2f}' for c in size)} mm")
        if seat(file.with_name(read_toml(file.parent / "component.toml")["part"]["kicad_footprint"])):
            print(f"{args[1]} | footprint | the old model's offset and turn taken out")
        args = args[1:]
    counts = {"OK": 0, "DIFF": 0, "UNCHECKED": 0}
    for d in [find(a)[0] for a in args] if args else part_dirs():
        state, size, why = check(d)
        counts[state] += 1
        print(f"{d.name} | {state} | {' x '.join(f'{c:.2f}' for c in size) + ' mm' if size else '-'} | "
              f"{'; '.join(why) or '-'}")
    print(f"{'FAIL' if counts['DIFF'] else 'PASS'}: " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    return 1 if counts["DIFF"] else 0


if __name__ == "__main__":
    sys.exit(main())
