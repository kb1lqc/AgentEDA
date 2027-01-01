"""eda.extract.drawing_ocr: dimensions read off a land drawing that is a picture, each kept only when its mm and inch values agree."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from eda.extract import drawing_ocr as O


class TestParse(unittest.TestCase):
    def test_mm_and_inch_agree(self):
        self.assertEqual(O.parse("8.89 [.350]")[:2], (8.89, False))
        self.assertEqual(O.parse("11.43[.450]")[:2], (11.43, False))

    def test_a_misread_digit_is_dropped(self):
        self.assertIsNone(O.parse("7.27 [.050]"))            # 1.27 read as 7.27: the inch value says no
        self.assertIsNone(O.parse("13.39 [.526]"))           # 13.35: .5272 is not .526

    def test_a_diameter_sign_read_as_a_letter_or_a_digit(self):
        self.assertEqual(O.parse("@0.90 [B.035]")[:2], (0.9, True))
        self.assertEqual(O.parse("1.70[9.067]")[:2], (1.7, True))
        self.assertEqual(O.parse("21.70[.067]")[:2], (1.7, True))   # the sign read as a 2: dropping it passes the inch check

    def test_no_dimension(self):
        self.assertIsNone(O.parse("8 Pins, w/ LED"))
        self.assertIsNone(O.parse("0.90"))                  # no inch value: nothing to check it against

    def test_turn(self):
        w, h, px = O._turn(3, 2, bytes([1, 2, 3, 4, 5, 6]))   # rows 1 2 3 / 4 5 6, turned clockwise: 4 1 / 5 2 / 6 3
        self.assertEqual((w, h, px), (2, 3, bytes([4, 1, 5, 2, 6, 3])))


def pdf_with(lines):
    """A one-page PDF (200 x 200 pt) with each (x, y, size, angle, text) in Helvetica: angle 90 writes upwards."""
    ops = []
    for x, y, size, angle, text in lines:
        m = "1 0 0 1" if angle == 0 else "0 1 -1 0"
        ops.append(f"BT /F1 {size} Tf {m} {x} {y} Tm ({text}) Tj ET")
    content = "\n".join(ops).encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


@unittest.skipUnless(O.available(), "tesseract or pdftoppm not installed")
class TestRead(unittest.TestCase):
    def test_level_and_upwards(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "d.pdf"
            pdf.write_bytes(pdf_with([(60, 150, 11, 0, "8.89 [.350]"), (60, 110, 11, 0, "15.70 [.618]"), (30, 20, 11, 90, "6.35 [.250]")]))
            got = O.read(pdf, 1, (0, 0, 200, 200))
        self.assertEqual([(d["value"], d["up"], d["state"]) for d in got], [(6.35, True, "READ"), (8.89, False, "READ"), (15.7, False, "READ")])
        self.assertTrue(55 < got[1]["at"][0] < 140 and 40 < got[1]["at"][1] < 60, got[1]["at"])  # page points, y down


if __name__ == "__main__":
    unittest.main()
