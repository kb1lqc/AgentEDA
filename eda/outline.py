"""The part itself drawn over its footprint on the review sheet: its terminals where they stand on the board and its outline seen from
above, from the 3D model that eda.step_shapes draws from the part's own rows ([model] draw). The model's shape function runs with a
writer that keeps each solid's corners instead of writing STEP, once at the nominal rows and once with every row at its max.

    overlay(folder, data) -> [(kind, x, y, w, h)]   footprint frame (mm, KiCad y down), kind a key of eda.sheet.OVERLAY

Nothing here is a new number: every size is a cited row the model already reads, and the drawing choices are the model's own."""
from . import kicad, step, step_draw, step_shapes

ON_BOARD = 0.005  # mm: a solid whose underside is this close to the board stands on it (bodies sit step_shapes.FLOOR above it)
GAGE = 0.25       # mm: the gage plane above the seating plane, where a lead's foot length is measured (JEDEC; TI DGX0019A Detail A)


class _Corners(step_draw.Writer):
    """A Writer that keeps [(name, [(x, y, z)])] of every solid and writes nothing."""

    def __init__(self):
        super().__init__()
        self.got, self.rings = [], {}

    def solid(self, name, lo, hi, rgb, holes=()):
        self.got.append((name, [tuple(map(float, p)) for p in (*lo, *hi)]))
        self.rings[len(self.got) - 1] = [[tuple(map(float, p)) for p in ring] for ring in (lo, hi)]

    def prism(self, name, axis, profile, lo, hi, rgb):
        pts = []
        for w in (lo, hi):
            for u, v in profile:
                p = [0.0, 0.0, 0.0]
                p[axis], p[(axis + 1) % 3], p[(axis + 2) % 3] = w, u, v
                pts.append(tuple(p))
        self.got.append((name, pts))
        n = len(profile)
        self.rings[len(self.got) - 1] = [pts[:n], pts[n:]]
        for i in range(n):                                  # the side faces too: a prism drawn out along z has its profile flat
            j = (i + 1) % n
            self.rings[len(self.got) - 1].append([pts[i], pts[j], pts[n + j], pts[n + i]])

    def text(self, name):
        return [(name, pts, self.rings.get(i, [pts])) for i, (name, pts) in enumerate(self.got)]


class _At(step.Dims):
    """Dims that gives one column (min or max) of the rows named in `columns` where the row has it, else the nominal size, and
    keeps the keys of every mm row the shape read."""

    def __init__(self, data, columns=None):
        super().__init__(data)
        self.columns, self.read = columns or {}, set()

    def __call__(self, key, column=None):
        t = self._row(key)
        if t is not None and t.get("unit") == "mm":
            self.read.add(key)
        want = self.columns.get(key, self.columns.get("*"))
        if column is None and want and t is not None and t.get("unit") == "mm" and want in t:
            return float(t[want])
        return super().__call__(key, column)


def solids(folder, data, columns=None, read=None):
    """[(name, [(x, y, z)])] of the part's drawn model in the footprint's frame (y down), or [] when it has none or cannot be drawn.
    columns {row key or "*": "min" | "max"}; read, a set, receives the keys of the rows the shape read."""
    shape = (data.get("model") or {}).get("draw")
    fp = folder / (data.get("part") or {}).get("kicad_footprint", "-")
    if shape not in step_shapes.SHAPES or not fp.is_file():
        return []
    pads = {}
    for n, x, y, w, h in kicad.pads(fp):
        pads.setdefault(n, []).append((x, -y, w, h))
    dims = _At(data, {"*": columns} if isinstance(columns, str) else columns)
    saved = step_shapes.Writer, step_draw.Writer
    step_shapes.Writer = step_draw.Writer = _Corners
    try:
        got = step_shapes.SHAPES[shape](folder.name, dims, pads)
    except (ValueError, KeyError, ZeroDivisionError):
        return []
    finally:
        step_shapes.Writer, step_draw.Writer = saved
    if read is not None:
        read |= dims.read
    flip = lambda ps: [(x, -y, z) for x, y, z in ps]  # noqa: E731
    return [(name, flip(pts), [flip(r) for r in rings]) for name, pts, rings in got or []]


def _edges(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), max(xs), min(ys), max(ys)]


def _below(rings, z):
    """The corners of the rings at or below height z, and each ring edge cut where it crosses z."""
    out = []
    for ring in rings:
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if a[2] <= z:
                out.append(a)
            if (a[2] - z) * (b[2] - z) < 0:
                f = (z - a[2]) / (b[2] - a[2])
                out.append(tuple(u + f * (v - u) for u, v in zip(a, b)))
    return out


def _section(poly, axis, level):
    """The stretches [(lo, hi)] across (the other axis) where a flat polygon covers the line at `level` along `axis`."""
    cuts = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[axis] - level) * (b[axis] - level) < 0:
            f = (level - a[axis]) / (b[axis] - a[axis])
            cuts.append(a[1 - axis] + f * (b[1 - axis] - a[1 - axis]))
    cuts.sort()
    return list(zip(cuts[::2], cuts[1::2]))


def _prongs(poly, axis, out):
    """A flat terminal with slots cut in from its outer end (a Kelvin strip's sense finger beside its force prong) as [x0, x1, y0, y1]
    boxes: each prong from the slot bottom to the outer end, and the joined bar inside them; None when no slot parts its outer end.
    axis: the axis the terminal points along; out: +1 or -1, which way is outward."""
    levels = sorted({p[axis] for p in poly}, key=lambda v: v * out)
    if len(levels) < 2:
        return None
    parts = [((u + v) / 2, u, v) for u, v in zip(levels, levels[1:])]  # inner to outer
    if len(_section(poly, axis, parts[-1][0])) < 2:
        return None
    k = len(parts) - 1
    while k > 0 and len(_section(poly, axis, parts[k - 1][0])) > 1:
        k -= 1
    bottom, inner, outer = parts[k][1], levels[0], levels[-1]

    def box(a0, a1, c0, c1):
        a0, a1 = sorted((a0, a1))
        return [a0, a1, c0, c1] if axis == 0 else [c0, c1, a0, a1]
    out_boxes = [box(bottom, outer, c0, c1) for c0, c1 in _section(poly, axis, parts[-1][0])]
    if k > 0:
        across = _section(poly, axis, parts[0][0])
        out_boxes.append(box(inner, bottom, min(c for c, _ in across), max(c for _, c in across)))
    return out_boxes


def terminals(parts, whole=False):
    """[x0, x1, y0, y1] of each solid that stands on the board (whole: [(edges, outline or None)], a slotted piece whole, as its outline
    [(x, y)]; else its prongs as boxes): its metal up to the gage plane (GAGE above its underside, where the
    datasheet measures a foot), except that the edges facing away from the part's centre reach as far as the metal does seen from
    above. So a J-bend's rounded toe counts to its outer face, as the datasheet's span does, and a gullwing's shoulder, in the air
    between its foot and the body, does not."""
    found = []
    for _, pts, rings in parts:
        low = min(p[2] for p in pts)
        if low <= ON_BOARD:
            flat = next((r for r in rings if len(r) > 4 and max(p[2] for p in r) <= low + ON_BOARD), None)  # a slab's underside
            found.append((_edges(_below(rings, low + GAGE)), _edges(pts), flat))
    if not found:
        return []
    cx = (min(u[0] for u, _, _ in found) + max(u[1] for u, _, _ in found)) / 2
    cy = (min(u[2] for u, _, _ in found) + max(u[3] for u, _, _ in found)) / 2
    wx = max(u[1] for u, _, _ in found) - min(u[0] for u, _, _ in found) or 1.0
    wy = max(u[3] for u, _, _ in found) - min(u[2] for u, _, _ in found) or 1.0
    out = []
    for under, plan, flat in found:
        mx, my = (under[0] + under[1]) / 2, (under[2] + under[3]) / 2
        axis = 0 if abs(mx - cx) / wx >= abs(my - cy) / wy else 1
        split = flat and _prongs(flat, axis, 1 if (mx - cx, my - cy)[axis] > 0 else -1)
        if split and whole:
            out.append((_edges(flat), [(p[0], p[1]) for p in flat]))    # one slotted piece, as its own outline
            continue
        if split:
            out += split
            continue
        edges = [plan[0] if mx < cx else under[0], plan[1] if mx > cx else under[1],
                 plan[2] if my < cy else under[2], plan[3] if my > cy else under[3]]
        out.append((edges, None) if whole else edges)
    return out


def _body(parts):
    every = [p for _, pts, _ in parts for p in pts if p[2] > ON_BOARD]
    return [_edges(every)] if every else []


def envelope(folder, data):
    """(nominal, reach, always, body) as lists of [x0, x1, y0, y1]: each terminal at the nominal rows; the furthest it can reach and
    the area it always covers, every row the model reads taken at its min and at its max with the others nominal and the shifts of
    each edge added up (a worst-case stack: the outward shifts for reach, the inward ones for always; a terminal that may not cover
    any one place has no `always`); and the body's furthest reach. None for a part with no drawn model."""
    read = set()
    nominal = solids(folder, data, read=read)
    base, body = terminals(nominal), _body(nominal)
    if not base:
        return None
    out = [[0.0] * 4 for _ in base]
    inward = [[0.0] * 4 for _ in base]
    grow = [0.0] * 4
    rows = data.get("param") or {}
    names = data.get("model") or {}
    for key in sorted(read):
        t = rows.get(names.get(key, key)) or {}
        if not ("min" in t and "max" in t):
            continue
        deltas = []
        for col in ("min", "max"):
            parts = solids(folder, data, {key: col})
            got, bod = terminals(parts), _body(parts)
            deltas.append((got if len(got) == len(base) else None, bod))
        for i, b in enumerate(base):
            for e, sign in enumerate((-1, 1, -1, 1)):
                ds = [(g[i][e] - b[e]) * sign for g, _ in deltas if g]
                out[i][e] += max([0.0, *ds])
                inward[i][e] += max([0.0, *(-d for d in ds)])
        for e, sign in enumerate((-1, 1, -1, 1)):
            ds = [(bod[0][e] - body[0][e]) * sign for _, bod in deltas if bod and body]
            grow[e] += max([0.0, *ds])
    sign = (-1, 1, -1, 1)
    reach = [[b[e] + sign[e] * out[i][e] for e in range(4)] for i, b in enumerate(base)]
    always = [[b[e] - sign[e] * inward[i][e] for e in range(4)] for i, b in enumerate(base)]
    always = [a for a in always if a[0] < a[1] and a[2] < a[3]]
    body = [[body[0][e] + sign[e] * grow[e] for e in range(4)]] if body else []
    return base, reach, always, body


def _box(kind, e):
    return kind, (e[0] + e[1]) / 2, (e[2] + e[3]) / 2, e[1] - e[0], e[3] - e[2]


def overlay(folder, data):
    """[(kind, x, y, w, h[, outline])] for eda.sheet.OVERLAY from envelope(): "nominal" (a slotted terminal whole, with its outline
    [(x, y)]), and "reach", "always" and "body" per piece. [] with no drawn model."""
    env = envelope(folder, data)
    if not env:
        return []
    _, reach, always, body = env
    whole = terminals(solids(folder, data), whole=True)
    return ([(*_box("nominal", e), poly) if poly else _box("nominal", e) for e, poly in whole]
            + [_box(k, e) for k, es in (("reach", reach), ("always", always), ("body", body)) for e in es])
