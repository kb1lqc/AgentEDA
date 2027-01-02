"""The part itself drawn over its footprint on the review sheet: its terminals where they stand on the board and its outline seen from
above, from the 3D model that eda.step_shapes draws from the part's own rows ([model] draw). The model's shape function runs with a
writer that keeps each solid's corners instead of writing STEP, once at the nominal rows and once with every row at its max.

    overlay(folder, data) -> [(kind, x, y, w, h)]   footprint frame (mm, KiCad y down), kind a key of eda.sheet.OVERLAY

Nothing here is a new number: every size is a cited row the model already reads, and the drawing choices are the model's own."""
from . import kicad, step, step_draw, step_shapes

ON_BOARD = 0.005  # mm: a solid whose underside is this close to the board stands on it (bodies sit step_shapes.FLOOR above it)


class _Corners(step_draw.Writer):
    """A Writer that keeps [(name, [(x, y, z)])] of every solid and writes nothing."""

    def __init__(self):
        super().__init__()
        self.got = []

    def solid(self, name, lo, hi, rgb, holes=()):
        self.got.append((name, [tuple(map(float, p)) for p in (*lo, *hi)]))

    def prism(self, name, axis, profile, lo, hi, rgb):
        pts = []
        for w in (lo, hi):
            for u, v in profile:
                p = [0.0, 0.0, 0.0]
                p[axis], p[(axis + 1) % 3], p[(axis + 2) % 3] = w, u, v
                pts.append(tuple(p))
        self.got.append((name, pts))

    def text(self, name):
        return self.got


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
    return [(name, [(x, -y, z) for x, y, z in pts]) for name, pts in got or []]


def _edges(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), max(xs), min(ys), max(ys)]


def terminals(parts):
    """[x0, x1, y0, y1] of each solid that stands on the board, seen from above (the plan view the datasheet's lead sizes describe)."""
    out = []
    for _, pts in parts:
        low = min(p[2] for p in pts)
        if low <= ON_BOARD:
            out.append(_edges(pts))
    return out


def _body(parts):
    every = [p for _, pts in parts for p in pts if p[2] > ON_BOARD]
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
    """[(kind, x, y, w, h)] for eda.sheet.OVERLAY from envelope(): "nominal", "reach", "always" and "body". [] with no drawn model."""
    env = envelope(folder, data)
    if not env:
        return []
    nominal, reach, always, body = env
    return [_box(k, e) for k, es in (("nominal", nominal), ("reach", reach), ("always", always), ("body", body)) for e in es]
