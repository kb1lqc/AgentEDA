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
    """Dims that gives one column of each row (min or max) where the row has it, else the nominal size."""

    def __init__(self, data, column):
        super().__init__(data)
        self.column = column

    def __call__(self, key, column=None):
        t = self._row(key)
        if column is None and self.column and t is not None and t.get("unit") == "mm" and self.column in t:
            return float(t[self.column])
        return super().__call__(key, column)


def solids(folder, data, column=None):
    """[(name, [(x, y, z)])] of the part's drawn model in the footprint's frame (y down), or [] when it has none or cannot be drawn."""
    shape = (data.get("model") or {}).get("draw")
    fp = folder / (data.get("part") or {}).get("kicad_footprint", "-")
    if shape not in step_shapes.SHAPES or not fp.is_file():
        return []
    pads = {}
    for n, x, y, w, h in kicad.pads(fp):
        pads.setdefault(n, []).append((x, -y, w, h))
    saved = step_shapes.Writer, step_draw.Writer
    step_shapes.Writer = step_draw.Writer = _Corners
    try:
        got = step_shapes.SHAPES[shape](folder.name, _At(data, column), pads)
    except (ValueError, KeyError, ZeroDivisionError):
        return []
    finally:
        step_shapes.Writer, step_draw.Writer = saved
    return [(name, [(x, -y, z) for x, y, z in pts]) for name, pts in got or []]


def _box(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)


def terminals(parts):
    """(x, y, w, h) of each solid that stands on the board, around its corners at its lowest level."""
    out = []
    for _, pts in parts:
        low = min(p[2] for p in pts)
        if low <= ON_BOARD:
            out.append(_box([p for p in pts if p[2] <= low + ON_BOARD]))
    return out


def overlay(folder, data):
    """[(kind, x, y, w, h)]: the terminals at the nominal rows ("nominal") and with every row at its max ("largest"), and the whole
    model seen from above with every row at its max ("body"). [] for a part with no drawn model."""
    nominal, largest = solids(folder, data), solids(folder, data, "max")
    out = [("nominal", *b) for b in terminals(nominal)] + [("largest", *b) for b in terminals(largest)]
    every = [p for _, pts in (largest or nominal) for p in pts if p[2] > ON_BOARD]
    return out + ([("body", *_box(every))] if every else [])
