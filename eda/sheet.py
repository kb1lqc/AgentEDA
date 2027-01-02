"""Raster helpers for review images, stdlib only: render a PDF region or a few text lines with pdftoppm, stack
images, outline a box, write a PNG. An image is (width, height, bytearray of RGB rows).

Used by `eda.review sheet` to put several rows' datasheet crops into one labelled picture the engineer looks at
inside Claude Code (in a cloud session it is shown inline).
"""

import math
import subprocess
import tempfile
import zlib
from pathlib import Path

WHITE, GREY, RED = (255, 255, 255), (200, 200, 200), (220, 30, 30)


def read_ppm(data):
    """(w, h, rgb) of binary P6 PPM bytes, maxval 255."""
    parts, i = [], 0
    while len(parts) < 4:  # magic, width, height, maxval; '#' comments skipped
        while data[i:i + 1].isspace():
            i += 1
        if data[i:i + 1] == b"#":
            i = data.index(b"\n", i) + 1
            continue
        j = i
        while not data[j:j + 1].isspace():
            j += 1
        parts.append(data[i:j])
        i = j
    if parts[0] != b"P6" or int(parts[3]) != 255:
        raise ValueError("not an 8-bit P6 PPM")
    w, h = int(parts[1]), int(parts[2])
    return w, h, bytearray(data[i + 1:i + 1 + w * h * 3])


def render(pdf, pn, box, dpi=150):
    """The region box = (x0, y0, x1, y1) in PDF points of PDF page pn, rendered at dpi; None when pdftoppm fails."""
    s = dpi / 72
    x0, y0 = max(0, int(box[0] * s)), max(0, int(box[1] * s))
    w, h = int((box[2] - box[0]) * s) + 1, int((box[3] - box[1]) * s) + 1
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "r"
        r = subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(pn), "-l", str(pn), "-x", str(x0), "-y", str(y0),
                            "-W", str(w), "-H", str(h), "-singlefile", str(pdf), str(out)], capture_output=True)
        f = out.with_suffix(".ppm")
        return read_ppm(f.read_bytes()) if r.returncode == 0 and f.exists() else None


def rotate_cw(img):
    """The image turned 90 degrees clockwise (text that reads bottom to top becomes upright)."""
    w, h, px = img
    out = bytearray(w * h * 3)
    for y in range(h):
        for x in range(w):
            i, j = (y * w + x) * 3, (x * h + h - 1 - y) * 3
            out[j:j + 3] = px[i:i + 3]
    return h, w, out


def beside(a, b):
    """Image a with image b to its right, white below the shorter one."""
    h, out = max(a[1], b[1]), bytearray()
    for y in range(h):
        for w, ih, px in (a, b):
            out += px[y * w * 3:(y + 1) * w * 3] if y < ih else bytes(WHITE) * w
    return a[0] + b[0], h, out


def column_image(rows, width_pt, height_pt, dpi, size=5.5):
    """Lines of text at given heights: rows = [(y centre from the top in points, [(x, text, colour), ...])], each on a thin
    rule; the first text of a line is bold, a colour is "r g b" from 0 to 1."""
    ops = []
    for y, cells in rows:
        base = height_pt - y - size * 0.35
        ops.append(f"0.85 0.85 0.85 RG 0.3 w 0 {base - size * 0.35:.2f} m {width_pt:.2f} {base - size * 0.35:.2f} l S")
        ops += [f"{rgb} rg BT /F{2 if i == 0 else 1} {size} Tf {x:.2f} {base:.2f} Td ({_pdf_escape(t)}) Tj ET" for i, (x, t, rgb) in enumerate(cells)]
    return _raster(_pdf(width_pt, height_pt, "\n".join(ops).encode("latin-1")), dpi)


def _pdf_escape(t):
    t = t.encode("latin-1", "replace").decode("latin-1")
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf(width_pt, h, stream):
    """A one-page PDF of a content stream, fonts F1 Helvetica and F2 Helvetica-Bold."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width_pt:.2f} {h:.2f}] /Contents 4 0 R "
            f"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>".encode(),
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


def _raster(pdf_bytes, dpi=150):
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / "t.pdf"
        pdf.write_bytes(pdf_bytes)
        r = subprocess.run(["pdftoppm", "-r", str(dpi), "-singlefile", str(pdf), str(Path(tmp) / "t")],
                           capture_output=True)
        f = Path(tmp) / "t.ppm"
        return read_ppm(f.read_bytes()) if r.returncode == 0 and f.exists() else None


KAPPA = 0.5523  # Bezier control-point ratio of a quarter circle
DIM_RGB = "0.75 0.1 0.1"  # dimension lines and their text: dark red
DIM_PT = 7.5  # dimension text size (points)


def _rrect(x, y, w, h, r):
    """PDF path ops of a rectangle (x, y its lower-left corner, in points) with corner radius r."""
    r = max(0.0, min(r, w / 2, h / 2))
    if r < 0.05:
        return f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re"
    c = r * (1 - KAPPA)
    x1, y1 = x + w, y + h
    return (f"{x + r:.2f} {y:.2f} m {x1 - r:.2f} {y:.2f} l {x1 - c:.2f} {y:.2f} {x1:.2f} {y + c:.2f} {x1:.2f} {y + r:.2f} c "
            f"{x1:.2f} {y1 - r:.2f} l {x1:.2f} {y1 - c:.2f} {x1 - c:.2f} {y1:.2f} {x1 - r:.2f} {y1:.2f} c "
            f"{x + r:.2f} {y1:.2f} l {x + c:.2f} {y1:.2f} {x:.2f} {y1 - c:.2f} {x:.2f} {y1 - r:.2f} c "
            f"{x:.2f} {y + r:.2f} l {x:.2f} {y + c:.2f} {x + c:.2f} {y:.2f} {x + r:.2f} {y:.2f} c h")


def _same(a, b):
    return abs(a - b) < 1e-4


def _text_w(label, size=DIM_PT):
    return size * 0.52 * len(label)  # Helvetica, a generous average advance


def _label(x, y, label):
    """PDF ops of dimension text at (x, y) on a white box, so extension lines never run through it."""
    w = _text_w(label)
    return (f"1 1 1 rg {x - 1:.2f} {y - 2:.2f} {w + 2:.2f} {DIM_PT + 2:.2f} re f "
            f"{DIM_RGB} rg BT /F1 {DIM_PT} Tf {x:.2f} {y:.2f} Td ({_pdf_escape(label)}) Tj ET")


def footprint_dims(pads):
    """[(kind, (x0, y0), (x1, y1), label)] in mm (KiCad axes): the dimensions a land drawing prints, measured from the
    pads alone. The pad numbered 1 (or the first pad) is the reference: its width and height with the count of pads
    that size on any side ("10X 0.3"); its pitch to the nearest same-size pad in its line of pads, with the count of equal steps;
    the centre-to-centre span to the farthest same-size pad across that line (two same-size pads: their
    centre-to-centre distance and the gap between their inner edges); the overall copper extent in x and y. kind 'h' runs along x, 'v' along y."""
    if not pads:
        return []
    ref = next((p for p in pads if p[0] == "1"), pads[0])
    _, x, y, w, h = ref
    same = [p for p in pads if _same(p[3], w) and _same(p[4], h)]  # same size, same orientation as the reference
    turned = [p for p in pads if _same(p[3], h) and _same(p[4], w) and not _same(w, h)]  # same size, turned 90 degrees
    count = len(same) + len(turned)  # a land drawing counts a pad size on every side ("144X 0.3")
    n = f"{count}X " if count > 1 else ""
    out = [("h", (x - w / 2, y - h / 2), (x + w / 2, y - h / 2), f"{n}{w:g}"),
           ("v", (x - w / 2, y - h / 2), (x - w / 2, y + h / 2), f"{n}{h:g}")]
    others = [p for p in same if p is not ref]
    if len(same) == 2:
        o = others[0]
        kind = "h" if abs(o[1] - x) >= abs(o[2] - y) else "v"
        out.append((kind, (x, y), (o[1], o[2]), f"{abs((o[1] - x) if kind == 'h' else (o[2] - y)):g} c-c"))
        # the gap between the two pads' inner edges, the "a" or "G" a chip part's land drawing prints
        i, size = (1, w) if kind == "h" else (2, h)
        lo, hi = sorted((ref, o), key=lambda p: p[i])
        gap = round(hi[i] - lo[i] - size, 6)
        if gap > 0:
            a, b = lo[i] + size / 2, hi[i] - size / 2
            out.append((kind, (a, y) if kind == "h" else (x, a), (b, y) if kind == "h" else (x, b), f"{gap:g} gap"))
    else:
        col = [p for p in others if _same(p[1], x)]  # same x: a line of pads along y
        row = [p for p in others if _same(p[2], y)]  # same y: a line of pads along x
        near = lambda ps, i, c: min((abs(p[i] - c) for p in ps), default=None)
        dc, dr = near(col, 2, y), near(row, 1, x)
        if dc is not None and (dr is None or dc <= dr):
            along, pitch, line, across, i, c = "v", dc, col, row, 2, y
        elif dr is not None:
            along, pitch, line, across, i, c = "h", dr, row, col, 1, x
        else:
            along = None
        if along:
            # equal steps counted over every parallel line of same-size pads, as a land drawing's "8X (0.5)" does
            j = 1 if along == "v" else 2  # the coordinate that names a line
            lines = {}
            for p in same:
                lines.setdefault(("same", round(p[j], 4)), []).append(p[i])
            for p in turned:  # a turned pad's line runs the other way
                lines.setdefault(("turned", round(p[i], 4)), []).append(p[j])
            steps = sum(1 for cs in lines.values() for a, b in zip(sorted(cs), sorted(cs)[1:]) if _same(b - a, pitch))
            nb = min(line, key=lambda p: abs(p[i] - c))
            out.append((along, (x, y), (nb[1], nb[2]), f"{steps}X {pitch:g}" if steps > 1 else f"{pitch:g}"))
            if across:
                far = max(across, key=lambda p: abs(p[1] - x) + abs(p[2] - y))
                out.append(("h" if along == "v" else "v", (x, y), (far[1], far[2]),
                            f"{abs((far[1] - x) if along == 'v' else (far[2] - y)):g} c-c"))
    xs = [v for _, px, _, pw, _ in pads for v in (px - pw / 2, px + pw / 2)]
    ys = [v for _, _, py, _, ph in pads for v in (py - ph / 2, py + ph / 2)]
    out.append(("h", (min(xs), max(ys)), (max(xs), max(ys)), f"{max(xs) - min(xs):g} overall"))
    out.append(("v", (max(xs), min(ys)), (max(xs), max(ys)), f"{max(ys) - min(ys):g} overall"))
    return out


R_MIN = 0.01  # mm: a smaller corner radius is a square corner and gets no leader


def radius_labels(pads, arcs):
    """[(label, [(pad index, arc midpoint)])], one for each distinct radius of arcs (kicad.pad_arcs, in the order of pads), with
    the arcs a leader for it may point at. The label: "3X R0.223" when one pad alone has the radius, on 3 arcs (arcs are
    counted, not pads); else "R0.05 TYP" when more than half of the pads have it; else "R0.1"."""
    found = {}
    for i, own in enumerate(arcs):
        for r, point in own:
            if r >= R_MIN:
                found.setdefault(r, []).append((i, point))
    out = []
    for r, at in sorted(found.items()):
        holders = len({i for i, _ in at})
        text = f"{len(at)}X R{r:g}" if holders == 1 and len(at) > 1 else f"R{r:g} TYP" if 2 * holders > len(pads) else f"R{r:g}"
        out.append((text, at))
    return out


def _inside(p, poly):
    """True when the point is inside the polygon."""
    x, y, hit = p[0], p[1], False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
    return hit


def _number_at(poly, centre):
    """Where a custom pad's number goes: centre (its box's) when that point is well inside the copper, else the point of the
    copper farthest from its edge (on a 40 x 40 grid): an L-shaped pad's centre falls on its inner corner."""
    def depth(p):
        if not _inside(p, poly):
            return 0.0
        out = []
        for a, b in zip(poly, poly[1:] + poly[:1]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy or 1.0)))
            out.append(math.dist(p, (a[0] + t * dx, a[1] + t * dy)))
        return min(out)

    (x0, x1), (y0, y1) = ((min(c), max(c)) for c in zip(*poly))
    grid = [(x0 + (x1 - x0) * i / 40, y0 + (y1 - y0) * j / 40) for i in range(41) for j in range(41)]
    best = max(grid, key=depth)
    return best if depth(best) > 1.5 * depth(centre) else centre


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _crosses(p, q, r, s):
    """True when segments p-q and r-s cross."""
    side = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])  # noqa: E731
    return side(p, q, r) * side(p, q, s) < 0 and side(r, s, p) * side(r, s, q) < 0


def _place_leader(label, tips, copper, boxes, lines, faint, page):
    """(cost, tip index, tip, tail, text origin, label box) of the cheapest leader for label, in points. tips: the arcs it may
    name. copper: pad polygons; boxes: texts already placed; lines: dimension lines and earlier leaders; faint: extension
    lines. The cost is the leader's length plus a heavy charge for a label on copper, on a text or on a line, and for a leader
    through copper or a text."""
    w, h = _text_w(label) + 2, DIM_PT + 2
    left, bottom = min(u for c in copper for u, _ in c), min(v for c in copper for _, v in c)
    body = (left, bottom, max(u for c in copper for u, _ in c), max(v for c in copper for _, v in c))
    turns = [(math.cos(math.radians(a)), math.sin(math.radians(a)), 0 if a % 90 == 45 else 4) for a in range(0, 360, 15)]
    cand = sorted((d + extra, n, d, cs, sn) for n in range(len(tips)) for d in range(8, 240, 4) for cs, sn, extra in turns)
    best = None
    for base, n, d, cs, sn in cand:
        if best and base >= best[0]:
            break
        tip = tips[n]
        tail = (tip[0] + d * cs, tip[1] + d * sn)
        x = tail[0] if cs > 0.3 else tail[0] - w if cs < -0.3 else tail[0] - w / 2
        y = tail[1] - h / 2 if abs(cs) > 0.3 else tail[1] if sn > 0 else tail[1] - h
        box = (x, y, x + w, y + h)
        if x < 1 or y < 1 or box[2] > page[0] - 1 or box[3] > page[1] - 1:
            continue
        cost = base + 2000 * _overlap(box, body) + sum(1000 for b in boxes if _overlap(box, b))
        corners = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
        for segs, on_box, across in ((lines, 500, 25), (faint, 40, 2)):
            for a, b in segs:
                if _overlap(box, (min(a[0], b[0]) - 0.5, min(a[1], b[1]) - 0.5, max(a[0], b[0]) + 0.5, max(a[1], b[1]) + 0.5)):
                    cost += on_box
                cost += across * _crosses(tip, tail, a, b)
        cost += sum(200 for a, b in zip(corners, corners[1:] + corners[:1]) if any(_crosses(a, b, *s) for s in lines))
        if best and cost >= best[0]:
            continue
        for i in range(1, int((d - 1.5) / 1.5) + 1):  # every 1.5 pt of the leader, from just off the arc
            t = 1.5 * i + 0.5
            p = (tip[0] + t * cs, tip[1] + t * sn)
            cost += 100 * any(_inside(p, c) for c in copper) + 60 * any(b[0] < p[0] < b[2] and b[1] < p[1] < b[3] for b in boxes)
            if best and cost >= best[0]:
                break
        if not best or cost < best[0]:
            best = (cost, n, tip, tail, (x + 1, y + 2), box)
    return best


OVERLAY = {"nominal": ("0.85 0.35 0 RG 1.2 w []0 d", "orange: terminals up to the 0.25 mm gage plane (to their outer face), nominal rows (the 3D model)"),
           "reach": ("0.5 0 0.6 RG 1.2 w [4 2]0 d", "purple dashed: the furthest a terminal can reach, every row's tolerance added up"),
           "always": ("0 0.55 0.2 RG 1.2 w [4 2]0 d", "green dashed: where a terminal always stands, every row's tolerance added up"),
           "body": ("0 0 0 RG 0.8 w [2 2]0 d", "black dotted: the furthest the part reaches, seen from above")}


def footprint_image(pads, width_px=1000, dpi=150, radii=None, dims=None, outlines=None, arcs=None, leaders=None, paste=None, mask=None, holes=None,
                    under=None, overlay=None):
    """A plan view of footprint pads [(number, x, y, w, h)] in mm (KiCad: y down), each pad filled, numbered and drawn
    with its corner radius (radii: mm per pad, same order; square corners when None), dimensioned in mm with dims
    (kicad.land_dims: the dimensions the maker's own drawing prints, with its letters), or without them with footprint_dims
    (pad size, pitch, centre-to-centre span above and left of the copper, the overall extent below and right). Grey extension
    lines run to the features measured; there is a 1 mm scale bar. outlines (kicad.pad_outlines, same order) draws a custom pad
    as its own polygon in place of its bounding box. arcs (kicad.pad_arcs, same order) adds one radius leader for each distinct
    radius (radius_labels), its arrow on the midpoint of one arc; leaders, a list, receives (label, pad number, arc midpoint in
    mm) for each one drawn. paste [(x, y, w, h, corner radius)]: apertures of their own (kicad.paste_pads), drawn in red over the copper;
    mask: the solder mask margin in mm, drawn as a green outline that far around every pad. holes [(number or "", x, y, drill)]
    (kicad.holes): each drill drawn white in its copper, and an unnumbered hole (non-plated) as an outlined circle with a centre
    cross, labelled NPTH, the copper extent taking it in. under [(x, y, w, h)]: copper under the solder mask, drawn grey beneath the pads
    (which are then the mask openings). overlay [(kind, x, y, w, h[, outline [(x, y)]])]: the part's leads or body drawn as outlines over the pads (a polygon where given), kind a key of
    OVERLAY (eda.outline.overlay), each kind named in the key. None when there are no pads."""
    if not pads:
        return None
    radii = radii or [0.0] * len(pads)
    ref = next((p for p in pads if p[0] == "1"), pads[0])

    def placed(d):
        """A footprint_dims entry with its side; a point on the reference pad's centre line moves to that pad's edge first."""
        kind, (x0, y0), (x1, y1), label = d
        if label.endswith("overall"):
            return *d, "far"
        if kind == "h" and _same(y0, ref[2]):
            y0, y1 = y0 - ref[4] / 2, y1 - ref[4] / 2
        if kind == "v" and _same(x0, ref[1]):
            x0, x1 = x0 - ref[3] / 2, x1 - ref[3] / 2
        return kind, (x0, y0), (x1, y1), label, "near"

    dims = dims or [placed(d) for d in footprint_dims(pads)]
    npth = [(x, y, d) for n, x, y, d in holes or [] if n == ""]
    boxes_ = [*pads, *(o[:5] for o in overlay or [])]
    xs = [v for _, x, _, w, _ in boxes_ for v in (x - w / 2, x + w / 2)] + [v for x, _, d in npth for v in (x - d / 2, x + d / 2)]
    ys = [v for _, _, y, _, h in boxes_ for v in (y - h / 2, y + h / 2)] + [v for _, y, d in npth for v in (y - d / 2, y + d / 2)]
    span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
    width_pt = width_px * 72 / dpi
    # dimension lanes, the shortest distance next to the copper: 'h' above (far: below), 'v' left (far: right)
    size = lambda d: abs(d[2][0] - d[1][0]) if d[0] == "h" else abs(d[2][1] - d[1][1])  # noqa: E731
    top, left, below, right = (sorted((d for d in dims if (d[0], d[4]) == k), key=size)
                               for k in (("h", "near"), ("v", "near"), ("h", "far"), ("v", "far")))
    lane_h = 16
    widths = lambda lane: [max(_text_w(d[3]) + 14, 30) for d in lane]  # noqa: E731
    lane_w, lane_r = widths(left), widths(right)
    m_left, m_right = 20 + sum(lane_w), 30 + sum(lane_r)
    keyed = sorted({kind for kind, *_ in overlay or []}, key=list(OVERLAY).index)
    m_top, m_bot = 14 + lane_h * len(top), 30 + lane_h * max(1, len(below)) + (10 if paste or mask or under else 0) + 10 * len(keyed)
    k = min((width_pt - m_left - m_right) / max(span_x, 0.1), 360 / max(span_y, 0.1))  # points per mm
    hgt = span_y * k + m_top + m_bot
    ox, oy = m_left - min(xs) * k, hgt - m_top + min(ys) * k  # PDF y up: flip KiCad's y
    X, Y = (lambda v: ox + v * k), (lambda v: oy - v * k)
    ops = [f"0.82 0.82 0.82 rg 0.45 0.45 0.45 RG 0.6 w {_rrect(X(x - w / 2), Y(y + hh / 2), w * k, hh * k, 0)} B" for x, y, w, hh in under or []]
    outlines = outlines or [None] * len(pads)
    for (num, x, y, w, hh), r, poly in zip(pads, radii, outlines):
        shape = (" ".join(f"{X(u):.2f} {Y(v):.2f} {'m' if i == 0 else 'l'}" for i, (u, v) in enumerate(poly)) + " h") if poly \
            else _rrect(X(x - w / 2), Y(y + hh / 2), w * k, hh * k, r * k)
        ops.append(f"0.55 0.75 0.95 rg 0.1 0.2 0.5 RG 0.8 w {shape} B")
    for kind, x, y, w, hh, *poly in overlay or []:
        shape = (" ".join(f"{X(u):.2f} {Y(v):.2f} {'m' if i == 0 else 'l'}" for i, (u, v) in enumerate(poly[0])) + " h") if poly and poly[0] \
            else _rrect(X(x - w / 2), Y(y + hh / 2), w * k, hh * k, 0)
        ops.append(f"q {OVERLAY[kind][0]} {shape} S Q")
    for i, kind in enumerate(keyed):
        ops.append(f"0.3 0.3 0.3 rg BT /F1 7 Tf 20 {24 + 10 * i + (10 if paste or mask or under else 0)} Td ({_pdf_escape(OVERLAY[kind][1])}) Tj ET")
    for num, x, y, d in holes or []:
        r = d / 2 * k
        circle = _rrect(X(x) - r, Y(y) - r, 2 * r, 2 * r, r)
        if num:
            ops.append(f"1 1 1 rg 0.1 0.2 0.5 RG 0.4 w {circle} B")
        else:
            ops.append(f"1 1 1 rg 0.1 0.2 0.5 RG 0.8 w {circle} B 0.4 w {X(x) - r - 3:.2f} {Y(y):.2f} m {X(x) + r + 3:.2f} {Y(y):.2f} l S "
                       f"{X(x):.2f} {Y(y) - r - 3:.2f} m {X(x):.2f} {Y(y) + r + 3:.2f} l S")
            ops.append(f"0 0 0 rg BT /F2 7 Tf {X(x) - 9:.2f} {Y(y) - r - 10:.2f} Td (NPTH) Tj ET")
    for (num, x, y, w, hh), r, poly in zip(pads, radii, outlines):
        size = max(6, min(12, min(w, hh) * k * 0.5))
        nx, ny = _number_at(poly, (x, y)) if poly else (x, y)
        ops.append(f"0 0 0 rg BT /F2 {size:.1f} Tf {X(nx) - size * 0.3 * len(str(num)):.2f} "
                   f"{Y(ny) - size * 0.35:.2f} Td ({_pdf_escape(str(num))}) Tj ET")
    for (num, x, y, w, hh), r, poly in zip(pads, radii, outlines):
        if mask and not poly:
            ops.append(f"0.1 0.6 0.1 RG 0.6 w {_rrect(X(x - w / 2 - mask), Y(y + hh / 2 + mask), (w + 2 * mask) * k, (hh + 2 * mask) * k, (r + mask) * k)} S")
    for x, y, w, hh, r in paste or []:
        ops.append(f"0.85 0.1 0.1 RG 0.8 w [3 2] 0 d {_rrect(X(x - w / 2), Y(y + hh / 2), w * k, hh * k, r * k)} S [] 0 d")
    copper = (X(min(xs)), Y(max(ys)), X(max(xs)), Y(min(ys)))  # left, bottom, right, top in points

    boxes = [(18, 6, 46 + k, 18), (width_pt - 152, 2, width_pt, 22 if paste or mask or under else 12)]  # the scale bar and the footnote
    lines, faint = [], []  # dimension lines and extension lines, for the radius leaders to keep clear of

    def ext(x0, y0, x1, y1):
        faint.append(((x0, y0), (x1, y1)))
        return f"0.6 0.6 0.6 RG 0.4 w [2 2] 0 d {x0:.2f} {y0:.2f} m {x1:.2f} {y1:.2f} l S [] 0 d"

    labels = []  # drawn after every line, so no extension line crosses a label
    for lane, sign in ((top, 1), (below, -1)):
        for i, (_, (x0, y0), (x1, y1), label, _) in enumerate(lane):
            (a, ya), (b, yb) = sorted(((X(x0), Y(y0)), (X(x1), Y(y1))))
            at = copper[3] + 10 + lane_h * i if sign > 0 else copper[1] - 16 - lane_h * i
            ops.append(ext(a, ya, a, at + 3 * sign) + " " + ext(b, yb, b, at + 3 * sign))
            ops.append(f"{DIM_RGB} RG {DIM_RGB} rg 0.7 w {a:.2f} {at:.2f} m {b:.2f} {at:.2f} l S "
                       f"{a:.2f} {at - 3:.2f} m {a:.2f} {at + 3:.2f} l S {b:.2f} {at - 3:.2f} m {b:.2f} {at + 3:.2f} l S")
            tx, ty = (a + b) / 2 - _text_w(label) / 2, at + 3 if sign > 0 else at - 3 - DIM_PT
            labels.append(_label(tx, ty, label))
            boxes.append((tx - 1, ty - 2, tx + _text_w(label) + 1, ty + DIM_PT))
            lines += [((a, at), (b, at)), ((a, at - 3), (a, at + 3)), ((b, at - 3), (b, at + 3))]
    for lane, sign, room in ((left, -1, lane_w), (right, 1, lane_r)):
        for i, (_, (x0, y0), (x1, y1), label, _) in enumerate(lane):
            (a, xa), (b, xb) = sorted(((Y(y0), X(x0)), (Y(y1), X(x1))))
            at = (copper[0] if sign < 0 else copper[2]) + sign * (10 + sum(room[:i]))
            ops.append(ext(xa, a, at + 3 * sign, a) + " " + ext(xb, b, at + 3 * sign, b))
            ops.append(f"{DIM_RGB} RG {DIM_RGB} rg 0.7 w {at:.2f} {a:.2f} m {at:.2f} {b:.2f} l S "
                       f"{at - 3:.2f} {a:.2f} m {at + 3:.2f} {a:.2f} l S {at - 3:.2f} {b:.2f} m {at + 3:.2f} {b:.2f} l S")
            tx, ty = at - 4 - _text_w(label) if sign < 0 else at + 5, (a + b) / 2 - DIM_PT * 0.35
            labels.append(_label(tx, ty, label))
            boxes.append((tx - 1, ty - 2, tx + _text_w(label) + 1, ty + DIM_PT))
            lines += [((at, a), (at, b)), ((at - 3, a), (at + 3, a)), ((at - 3, b), (at + 3, b))]
    copper_shapes = [[(X(u), Y(v)) for u, v in poly] if poly else
                     [(X(x + sx * w / 2), Y(y + sy * hh / 2)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                     for (_, x, y, w, hh), poly in zip(pads, outlines)]
    # the radius with the fewest arcs to choose from is placed first
    for text, at in sorted(radius_labels(pads, arcs or []), key=lambda t: len(t[1])):
        _, n, tip, tail, (tx, ty), box = _place_leader(text, [(X(u), Y(v)) for _, (u, v) in at], copper_shapes, boxes, lines,
                                                       faint, (width_pt, hgt))
        ux, uy = (tail[0] - tip[0]) / math.dist(tip, tail), (tail[1] - tip[1]) / math.dist(tip, tail)
        wings = [(tip[0] + 5 * ux - s * 1.8 * uy, tip[1] + 5 * uy + s * 1.8 * ux) for s in (1, -1)]
        ops.append(f"{DIM_RGB} RG {DIM_RGB} rg 0.7 w {tip[0]:.2f} {tip[1]:.2f} m {tail[0]:.2f} {tail[1]:.2f} l S "
                   f"{tip[0]:.2f} {tip[1]:.2f} m " + " ".join(f"{u:.2f} {v:.2f} l" for u, v in wings) + " h f")
        labels.append(_label(tx, ty, text))
        boxes.append(box)
        lines.append((tip, tail))
        if leaders is not None:
            leaders.append((text, pads[at[n][0]][0], at[n][1]))
    ops += labels
    ops.append(f"0 0 0 RG 0 0 0 rg 1.5 w 20 12 m {20 + k:.2f} 12 l S BT /F1 8 Tf {24 + k:.2f} 9 Td (1 mm) Tj ET")
    ops.append(f"0.4 0.4 0.4 rg BT /F1 7 Tf {width_pt - 150:.2f} 4 Td (dimensions in mm, from the footprint file) Tj ET")
    if paste or mask or under:
        key = ", ".join(t for t in ("red dashed: paste" if paste else "", f"green: mask +{mask:g} mm" if mask else "",
                                    "grey: copper under mask" if under else "") if t)
        ops.append(f"0.4 0.4 0.4 rg BT /F1 7 Tf {width_pt - 150:.2f} 13 Td ({_pdf_escape(key)}) Tj ET")
    return _raster(_pdf(width_pt, hgt, "\n".join(ops).encode("latin-1")), dpi)


def text_pdf(lines, width_pt, size=9):
    """A one-page PDF (bytes) holding lines of text in Helvetica, the first in bold, width_pt wide."""
    lead = size * 1.35
    h = lead * len(lines) + size * 0.8
    ops = []
    for n, t in enumerate(lines):
        ops.append(f"BT /F{2 if n == 0 else 1} {size} Tf 4 {h - size * 0.4 - lead * (n + 1) + size * 0.3:.2f} Td "
                   f"({_pdf_escape(t)}) Tj ET")
    return _pdf(width_pt, h, "\n".join(ops).encode("latin-1"))


def text_image(lines, width_px, dpi=150):
    """Lines of text rendered to an image width_px wide (None when pdftoppm fails)."""
    return _raster(text_pdf(lines, width_px * 72 / dpi), dpi)


def blank(w, h, color=WHITE):
    return w, h, bytearray(bytes(color) * (w * h))


def outline(img, box, color=RED, t=3):
    """Draw a rectangle outline, box = (x0, y0, x1, y1) in pixels, clipped to the image; in place."""
    w, h, px = img
    x0, y0, x1, y1 = (max(0, min(int(v), lim - 1)) for v, lim in zip(box, (w, h, w, h)))
    c = bytes(color)
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if y - y0 < t or y1 - y < t or x - x0 < t or x1 - x < t:
                px[(y * w + x) * 3:(y * w + x) * 3 + 3] = c
    return img


def circle(img, cx, cy, r, color=RED, t=3):
    """Draw a ring of radius r and thickness t centred on (cx, cy) in pixels, clipped to the image; in place."""
    w, h, px = img
    c = bytes(color)
    for y in range(max(0, int(cy - r - 1)), min(h, int(cy + r + 2))):
        for x in range(max(0, int(cx - r - 1)), min(w, int(cx + r + 2))):
            if r - t <= ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 <= r:
                px[(y * w + x) * 3:(y * w + x) * 3 + 3] = c
    return img


def stack(images, gap=0, gap_color=GREY, width=None):
    """Images one under another, left-aligned on white, gap rows of gap_color between them."""
    images = [i for i in images if i]
    w = width or max(i[0] for i in images)
    rows = bytearray()
    for n, (iw, ih, px) in enumerate(images):
        if n and gap:
            rows += bytes(gap_color) * (w * gap)
        cw = min(iw, w)
        for y in range(ih):
            line = px[y * iw * 3:(y * iw + cw) * 3]
            rows += line + bytes(WHITE) * (w - cw)
    return w, len(rows) // (w * 3), rows


def write_png(path, img):
    w, h, px = img
    raw = b"".join(b"\x00" + bytes(px[y * w * 3:(y + 1) * w * 3]) for y in range(h))

    def chunk(kind, data):
        return len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")

    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big")
                                                         + b"\x08\x02\x00\x00\x00")
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
