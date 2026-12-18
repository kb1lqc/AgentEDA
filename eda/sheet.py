"""Raster helpers for review images, stdlib only: render a PDF region or a few text lines with pdftoppm, stack
images, outline a box, write a PNG. An image is (width, height, bytearray of RGB rows).

Used by `eda.review sheet` to put several rows' datasheet crops into one labelled picture the engineer looks at
inside Claude Code (in a cloud session it is shown inline).
"""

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


def footprint_image(pads, width_px=700, dpi=150):
    """A plan view of footprint pads [(number, x, y, w, h)] in mm (KiCad: y down), each pad filled and numbered,
    with a 1 mm scale bar; None when there are no pads."""
    if not pads:
        return None
    xs = [v for _, x, _, w, _ in pads for v in (x - w / 2, x + w / 2)]
    ys = [v for _, _, y, _, h in pads for v in (y - h / 2, y + h / 2)]
    span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
    width_pt = width_px * 72 / dpi
    k = min((width_pt - 40) / max(span_x, 0.1), 300 / max(span_y, 0.1))  # points per mm
    h = span_y * k + 50
    ox, oy = 20 - min(xs) * k, h - 30 + min(ys) * k  # PDF y up: flip KiCad's y
    ops = []
    for num, x, y, w, hh in pads:
        ops.append(f"0.55 0.75 0.95 rg 0.1 0.2 0.5 RG 0.8 w {ox + (x - w / 2) * k:.2f} {oy - (y + hh / 2) * k:.2f} "
                   f"{w * k:.2f} {hh * k:.2f} re B")
        size = max(6, min(12, min(w, hh) * k * 0.5))
        ops.append(f"0 0 0 rg BT /F2 {size:.1f} Tf {ox + x * k - size * 0.3 * len(str(num)):.2f} "
                   f"{oy - y * k - size * 0.35:.2f} Td ({_pdf_escape(str(num))}) Tj ET")
    ops.append(f"0 0 0 RG 1.5 w 20 12 m {20 + k:.2f} 12 l S BT /F1 8 Tf {24 + k:.2f} 9 Td (1 mm) Tj ET")
    return _raster(_pdf(width_pt, h, "\n".join(ops).encode("latin-1")), dpi)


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
