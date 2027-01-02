"""Land-pattern check (eda.kicad.land_check / measure), ported from AgentEDA-Parts tests/test_label.py and
tests/test_land.py."""

import math
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

from eda import kicad as land
from eda.kicad import land_check

ROOT = Path(__file__).resolve().parent.parent

def pad(n, x, y, w, h, rot=None):
    at = f"(at {x} {y}{'' if rot is None else ' ' + str(rot)})"
    return f'(pad "{n}" smd rect {at} (size {w} {h}) (layers "F.Cu" "F.Mask" "F.Paste"))'


def soic8(pitch=1.27, span=5.4, w=0.6, h=1.55, ep=None):
    """Two horizontal rows of four pads (pins 1-4 bottom, 5-8 top), pads long in y; optional exposed pad 9."""
    ps = [pad(i + 1, round((i - 1.5) * pitch, 4), span / 2, w, h) for i in range(4)]
    ps += [pad(8 - i, round((i - 1.5) * pitch, 4), -span / 2, w, h) for i in range(4)]
    if ep:
        ps.append(pad(9, 0, 0, *ep))
    return "(footprint \"T\"\n" + "\n".join(ps) + "\n)\n"


def row(key, unit="mm", **v):
    vals = "\n".join(f"{k} = {x}" for k, x in v.items())
    return (f'[param.{key}]\nname = "{key}"\nkind = "mechanical"\nscope = "na"\nunit = "{unit}"\n{vals}\n'
            f'conditions = "-"\ncite = "DS p.1, Land pattern, {key}"\n')


def part_dir(root, fp_text, land_map=None, rows="", part_extra=""):
    d = Path(root) / "parts" / "Acme" / "T1"
    d.mkdir(parents=True, exist_ok=True)
    (d / "T1.kicad_mod").write_text(fp_text)
    fmt = lambda k: f'"{k}"' if isinstance(k, str) else "[" + ", ".join(f'"{x}"' for x in k) + "]"
    lm = "" if land_map is None else "[land]\n" + "".join(f"{q} = {fmt(k)}\n" for q, k in land_map.items())
    (d / "component.toml").write_text(f'[part]\nvalue = "T1"\nkicad_footprint = "T1.kicad_mod"\n{part_extra}\n{lm}\n{rows}')
    return d


def data(d):
    return tomllib.loads((Path(d) / "component.toml").read_text())


SOIC_ROWS = (row("lp_w", typ=0.6) + row("lp_l", typ=1.55) + row("lp_pitch", typ=1.27) + row("lp_span", typ=5.4))
SOIC_MAP = {"pad_w": "lp_w", "pad_l": "lp_l", "pitch": "lp_pitch", "row_span": "lp_span"}



class TestMeasure(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def measure(self, text):
        f = self.root / "f.kicad_mod"
        f.write_text(text)
        return land.measure(f)

    def test_soic(self):
        dims, problems = self.measure(soic8())
        self.assertEqual(problems, [])
        self.assertEqual(dims, {"pad_count": 8, "pad_w": 0.6, "pad_l": 1.55, "pitch": 1.27, "pad_gap": 0.67,
                                "positions": 8, "row_span": 5.4, "row_gap": 3.85, "row_outer": 6.95})

    def test_exposed_pad(self):
        dims, problems = self.measure(soic8(ep=(2.4, 3.1)))
        self.assertEqual(problems, [])
        self.assertEqual((dims["pad_count"], dims["ep_w"], dims["ep_l"]), (9, 2.4, 3.1))

    def test_rotation_swaps_size(self):
        dims, _ = self.measure("(footprint \"R\"\n" + pad(1, -0.75, 0, 0.9, 0.8, 90) + pad(2, 0.75, 0, 0.9, 0.8, 90) + ")")
        self.assertEqual((dims["pad_w"], dims["pad_l"], dims["pitch"]), (0.8, 0.9, 1.5))

    def test_unsupported(self):
        sq = lambda n, x, y: pad(n, x, y, 1, 1)
        _, p = self.measure("(footprint \"S\"\n" + sq(1, 0, 0) + sq(2, 2, 0) + sq(3, 4, 0) + ")")
        self.assertIn("square", p[0])
        _, p = self.measure("(footprint \"S\"\n" + sq(1, 0, 0) + sq(2, 2, 1) + ")")
        self.assertIn("square", p[0])
        _, p = self.measure(soic8().replace("(size 0.6 1.55)", "(size 0.7 1.5)", 1))
        self.assertIn("signal pad sizes", p[0])
        _, p = self.measure(soic8().replace("(at -0.635 2.7)", "(at -0.5 2.7)", 1))
        self.assertIn("pitch not uniform", p[0])

    def test_pads_of_two_widths(self):
        """Some pads wider than the rest and as long (TI USON-10): both widths are measured, and the map has to name the wide one."""
        text = soic8().replace("(size 0.6 1.55)", "(size 0.7 1.55)", 1)
        dims, p = self.measure(text)
        self.assertEqual((p, dims["pad_w"], dims["pad_w_wide"], dims["pad_l"]), ([], 0.6, 0.7, 1.55))
        with tempfile.TemporaryDirectory() as tmp:
            names = {"pad_w": "b", "pad_l": "c", "pitch": "e", "row_span": "s"}
            rows = "".join(row(k, typ=v) for k, v in (("b", 0.6), ("c", 1.55), ("e", 1.27), ("s", 5.4)))
            d = part_dir(Path(tmp), text, names, rows)
            state, why = land_check(d, data(d))
        self.assertEqual(state, "UNCHECKED")
        self.assertIn("pad_w_wide", why[0])

    def test_two_square_pads_one_row(self):
        """An 0805 chip land: two square pads; the row runs through their centres (either axis)."""
        dims, p = self.measure("(footprint \"S\"\n" + pad(1, -1.175, 0, 1.15, 1.15) + pad(2, 1.175, 0, 1.15, 1.15) + ")")
        self.assertEqual(p, [])
        self.assertEqual((dims["pitch"], dims["pad_gap"], dims["outer_len"]), (2.35, 1.2, 3.5))
        dims, p = self.measure("(footprint \"S\"\n" + pad(1, 0, -1.175, 1.15, 1.15) + pad(2, 0, 1.175, 1.15, 1.15) + ")")
        self.assertEqual((p, dims["outer_len"]), ([], 3.5))

    def test_position_without_a_pad(self):
        """A row with one pad removed (TI DGX0019A, pin 16): pitch stays, positions counts the empty one."""
        text = soic8(pitch=0.5).replace(pad(6, 0.25, -2.7, 0.6, 1.55), "")
        dims, p = self.measure(text)
        self.assertEqual(p, [])
        self.assertEqual((dims["pad_count"], dims["positions"], dims["pitch"]), (7, 8, 0.5))
        self.assertEqual(dims["empty"], ["1 between pads 5 and 7"])

    def test_custom_pad_bounding_box(self):
        """A custom pad (chamfered QFN corner lead, chamfered exposed pad) measures as its bounding box."""
        corner = ('(pad "1" smd custom (at -2.375 -1.75) (size 0.05 0.05) (layers "F.Cu") (options (anchor rect)) '
                  '(primitives (gr_poly (pts (xy -0.375 -0.125) (xy 0.225 -0.125) (xy 0.375 0.025) (xy 0.375 0.125) '
                  '(xy -0.375 0.125)) (width 0) (fill yes))))')
        ep = ('(pad "33" smd custom (at 0 0) (size 0.05 0.05) (layers "F.Cu") (options (anchor rect)) (primitives '
              '(gr_poly (pts (xy -1.35 -1.7) (xy 1.7 -1.7) (xy 1.7 1.7) (xy -1.7 1.7) (xy -1.7 -1.35)) (width 0))))')
        f = self.root / "c.kicad_mod"
        f.write_text("(footprint \"Q\"\n" + corner + "\n" + ep + "\n)")
        self.assertEqual(land.pads(f), [("1", -2.375, -1.75, 0.75, 0.25), ("33", 0.0, 0.0, 3.4, 3.4)])
        rotated = corner.replace("(at -2.375 -1.75)", "(at 0 0 90)")
        f.write_text("(footprint \"Q\"\n" + rotated + "\n)")
        self.assertEqual(land.pads(f)[0][3:], (0.25, 0.75))

    def test_real_footprint_vnf1248f(self):
        """ST's QFN32 with custom corner leads and a chamfered exposed pad: four rows, one size, one pitch."""
        dims, problems = land.measure(ROOT / "parts/STMicroelectronics/VNF1248F/VNF1248F.kicad_mod")
        self.assertEqual(problems, [])
        self.assertEqual((dims["pad_count"], dims["pad_w"], dims["pad_l"], dims["row_outer"], dims["ep_w"]),
                         (33, 0.25, 0.75, 5.5, 3.4))

    def test_real_footprint_ina229(self):
        dims, problems = land.measure(ROOT / "parts/TexasInstruments/INA229AIDGS/INA229AIDGS.kicad_mod")
        self.assertEqual(problems, [])
        self.assertEqual((dims["pad_count"], dims["pitch"], dims["row_span"]), (10, 0.5, 4.4))


class TestLandCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, **kw):
        d = part_dir(self.root, kw.pop("fp", soic8()), **kw)
        return land_check(d, data(d))

    def test_no_map_unchecked(self):
        self.assertEqual(self.state()[0], land.UNCHECKED)

    def test_verified_typ(self):
        self.assertEqual(self.state(land_map=SOIC_MAP, rows=SOIC_ROWS), (land.VERIFIED, []))

    def test_diff_names_quantity(self):
        st, why = self.state(land_map=SOIC_MAP, rows=SOIC_ROWS.replace("typ = 1.27", "typ = 1.25"))
        self.assertEqual(st, land.DIFF)
        self.assertEqual(why, ["pitch (lp_pitch): datasheet 1.25 +/- 0.01, footprint 1.27"])

    def test_range_rows(self):
        rows = row("a", min=0.5, max=0.7) + row("b", min=1.5, max=1.6) + row("c", min=0.6, max=0.7) + row("d", min=3.8, max=3.9)
        m = {"pad_w": "a", "pad_l": "b", "pad_gap": "c", "row_gap": "d"}
        self.assertEqual(self.state(land_map=m, rows=rows)[0], land.VERIFIED)
        st, why = self.state(land_map=m, rows=rows.replace("min = 3.8", "min = 3.86"))
        self.assertEqual(st, land.DIFF)
        self.assertIn("row_gap (d): datasheet 3.86 to 3.9, footprint 3.85", why)

    def test_incomplete_map_unchecked(self):
        st, why = self.state(land_map={"pad_w": "lp_w"}, rows=SOIC_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("pitch or pad_gap", why[0])

    def test_exposed_pad_must_be_mapped(self):
        st, why = self.state(fp=soic8(ep=(2.4, 3.1)), land_map=SOIC_MAP, rows=SOIC_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("ep_w", why[0])

    def test_inner_and_outer_span_stand_in_for_pad_l(self):
        rows = row("w", typ=0.6) + row("p", typ=1.27) + row("g", typ=3.85) + row("o", typ=6.95)
        m = {"pad_w": "w", "pitch": "p", "row_gap": "g", "row_outer": "o"}
        self.assertEqual(self.state(land_map=m, rows=rows), (land.VERIFIED, []))
        st, why = self.state(land_map={"pad_w": "w", "pitch": "p", "row_gap": "g"}, rows=rows)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("pad_l", why[0])

    def test_empty_position_is_a_note(self):
        rows = SOIC_ROWS.replace("typ = 1.27", "typ = 0.5") + row("pos", unit="", typ=8)
        fp = soic8(pitch=0.5).replace(pad(6, 0.25, -2.7, 0.6, 1.55), "")
        st, why = self.state(fp=fp, land_map={**SOIC_MAP, "positions": "pos"}, rows=rows)
        self.assertEqual((st, why), (land.VERIFIED, ["note: position without a pad, 1 between pads 5 and 7"]))

    def test_pad_count_exact(self):
        rows = SOIC_ROWS + row("n", unit="", typ=10)
        st, why = self.state(land_map={**SOIC_MAP, "pad_count": "n"}, rows=rows)
        self.assertEqual(st, land.DIFF)
        self.assertIn("pad_count (n): datasheet 10 +/- 0, footprint 8", why)

    def test_list_must_pass_every_row(self):
        """A quantity naming several rows (one land row per chip tolerance) passes only when every row passes."""
        rows = SOIC_ROWS + row("lp_w2", min=0.55, max=0.65) + row("lp_w3", min=0.62, max=0.7)
        self.assertEqual(self.state(land_map={**SOIC_MAP, "pad_w": ["lp_w", "lp_w2"]}, rows=rows),
                         (land.VERIFIED, []))
        st, why = self.state(land_map={**SOIC_MAP, "pad_w": ["lp_w", "lp_w3"]}, rows=rows)
        self.assertEqual(st, land.DIFF)
        self.assertEqual(why, ["pad_w (lp_w3): datasheet 0.62 to 0.7, footprint 0.6"])

    def test_list_names_a_missing_row(self):
        st, why = self.state(land_map={**SOIC_MAP, "pad_w": ["lp_w", "nope"]}, rows=SOIC_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("pad_w = nope", why[0])

    def test_real_mlcc_rows_with_a_map(self):
        """GCM155's own land rows (min/max, DS letters a, b, c) against its own footprint, through a [land] map."""
        src = ROOT / "parts/Murata/GCM155"
        d = self.root / "GCM155"
        shutil.copytree(src, d)
        raw = data(d)
        raw["land"] = {"pad_gap": "land_a", "pad_w": "land_b", "pad_l": "land_c"}
        self.assertEqual(land_check(d, raw), (land.VERIFIED, []))


CHIP_MAP = {"pad_gap": "gap", "outer_len": "outer", "pad_l": "l"}
CHIP_ROWS = row("gap", typ=0.7) + row("outer", typ=2.5) + row("l", typ=1.25)


def chip2():
    """Two pads 1.6 mm centre to centre, 0.9 x 1.25 mm, one row: pad_gap 0.7, outer_len 2.5."""
    return '(footprint "C"\n' + pad(1, -0.8, 0, 0.9, 1.25) + "\n" + pad(2, 0.8, 0, 0.9, 1.25) + "\n)\n"


def row3():
    """Three pads on one row, 1.6 mm pitch: outer_len 4.1, pad_w not printed anywhere."""
    return '(footprint "R"\n' + "\n".join(pad(i + 1, -1.6 + 1.6 * i, 0, 0.9, 1.25) for i in range(3)) + "\n)\n"


class TestOuterLen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def measure(self, text):
        f = self.root / "f.kicad_mod"
        f.write_text(text)
        return land.measure(f)

    def test_outer_len_two_pads(self):
        dims, problems = self.measure(chip2())
        self.assertEqual(problems, [])
        self.assertEqual((dims["outer_len"], dims["pad_gap"], dims["pad_w"]), (2.5, 0.7, 0.9))
        self.assertNotIn("row_span", dims)

    def rows_of(self, count):
        return self.measure('(footprint "S"\n' + "\n".join(pad(r * count + i + 1, i * 1.27, 2.7 - 5.4 * r, 0.6, 1.55) for r in (0, 1) for i in range(count)) + "\n)\n")[0]

    def test_outer_len_on_two_rows_only_with_two_pads_each(self):
        dims = self.rows_of(3)
        self.assertIn("row_span", dims)
        self.assertNotIn("outer_len", dims)
        self.assertEqual(self.rows_of(2)["outer_len"], 1.87)  # a push button's four pads


class TestOuterLenCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, fp, rows):
        d = part_dir(self.root, fp, land_map=CHIP_MAP, rows=rows)
        return land_check(d, data(d))

    def test_two_pads_verified_without_pad_w(self):
        self.assertEqual(self.state(chip2(), CHIP_ROWS), (land.VERIFIED, []))

    def test_three_pads_still_need_pad_w(self):
        st, why = self.state(row3(), CHIP_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])

    def test_two_pads_pad_gap_only_needs_pad_w(self):
        d = part_dir(self.root, chip2(), land_map={"pad_gap": "gap", "pad_l": "l"}, rows=CHIP_ROWS)
        st, why = land_check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])

    def test_two_pads_outer_len_only_needs_pad_w(self):
        d = part_dir(self.root, chip2(), land_map={"outer_len": "outer", "pad_l": "l"}, rows=CHIP_ROWS)
        st, why = land_check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])

    def test_two_pads_in_two_rows_need_pad_w(self):
        two_rows = ('(footprint "C"\n' + pad(1, 0, -1.0, 0.9, 1.25) + "\n" + pad(2, 0, 1.0, 0.9, 1.25) + "\n)\n")
        st, why = self.state(two_rows, CHIP_ROWS)
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: pad_w", why[0])


WSK_PADS = ((1, -2.9845, -0.635, 2.286, 2.032), (2, -3.2766, 1.27, 1.7018, 0.762),
            (3, 3.2766, -1.27, 1.7018, 0.762), (4, 2.9845, 0.635, 2.286, 2.032))
KELVIN_MAP = {"pad_count": "n", "force_len": "a", "force_gap": "l", "sense_len": "e", "sense_wid": "c", "fs_gap": "d",
              "end_span": "b"}
KELVIN_ROWS = (row("n", unit="-", typ=4) + row("a", typ=2.29) + row("l", typ=3.68) + row("e", typ=1.70)
               + row("c", typ=0.76) + row("d", typ=0.51) + row("b", typ=3.30))


def wsk(sense_shift=0.0):
    """The Vishay WSK2512 pad set; sense_shift moves pad 2 toward the centre (mm)."""
    ps = [(n, x + (sense_shift if n == 2 else 0), y, w, h) for n, x, y, w, h in WSK_PADS]
    return '(footprint "W"\n' + "\n".join(pad(*p) for p in ps) + "\n)\n"


class TestKelvin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def measure(self, text):
        f = self.root / "f.kicad_mod"
        f.write_text(text)
        return land.measure(f)

    def state(self, fp, rows=KELVIN_ROWS):
        d = part_dir(self.root, fp, land_map=KELVIN_MAP, rows=rows)
        return land_check(d, data(d))

    def test_measures_wsk2512(self):
        dims, problems = self.measure(wsk())
        self.assertEqual(problems, [])
        got = {q: round(dims[q], 4) for q in ("force_len", "force_gap", "sense_len", "sense_wid", "fs_gap", "end_span")}
        self.assertEqual(got, {"force_len": 2.286, "force_gap": 3.683, "sense_len": 1.7018, "sense_wid": 0.762,
                               "fs_gap": 0.508, "end_span": 3.302})
        self.assertEqual(dims["pad_count"], 4)
        self.assertNotIn("pitch", dims)

    def test_verified(self):
        self.assertEqual(self.state(wsk()), (land.VERIFIED, []))

    def test_sense_pad_not_flush(self):
        st, why = self.state(wsk(0.3))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("kelvin: sense pad not flush with force pad outer edge", why[0])

    def test_row_off_is_diff(self):
        st, why = self.state(wsk(), KELVIN_ROWS.replace("typ = 3.68", "typ = 3.88"))
        self.assertEqual(st, land.DIFF)
        self.assertIn("force_gap (l)", why[0])

    def test_v1_only_quantity_is_a_map_error(self):
        d = part_dir(self.root, wsk(), land_map={**KELVIN_MAP, "pitch": "l"}, rows=KELVIN_ROWS)
        st, why = land_check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("map error", why[0])
        self.assertIn("pitch = l", why[0])

    def test_rotated_90_measures_the_same(self):
        rot = '(footprint "W"\n' + "\n".join(pad(n, y, x, h, w) for n, x, y, w, h in WSK_PADS) + "\n)\n"
        dims, problems = self.measure(rot)
        self.assertEqual(problems, [])
        self.assertEqual({q: round(dims[q], 4) for q in KELVIN_MAP if q != "pad_count"},
                         {"force_len": 2.286, "force_gap": 3.683, "sense_len": 1.7018, "sense_wid": 0.762,
                          "fs_gap": 0.508, "end_span": 3.302})

    def test_missing_quantity_reported(self):
        d = part_dir(self.root, wsk(), land_map={q: k for q, k in KELVIN_MAP.items() if q != "fs_gap"}, rows=KELVIN_ROWS)
        st, why = land_check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("incomplete: fs_gap", why[0])


class TestDrainTab(unittest.TestCase):
    """A power package: pin-1 row, solid drain tab (exposed pad) holding the other row's pads, origin at the crosshair."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def fp(self, drain_x=2.88):
        ps = [pad(i + 1, -2.88, round((i - 1.5) * 1.27, 4), 0.815, 0.5) for i in range(4)]
        ps += [pad(8 - i, drain_x, round((i - 1.5) * 1.27, 4), 0.815, 0.5) for i in range(4)]
        ps.append(pad(5, 1.08, 0, 4.42, 4.31))
        return "(footprint \"P\"\n" + "\n".join(ps) + "\n)\n"

    ROWS = (row("w", typ=0.5) + row("l", typ=0.815) + row("p", typ=1.27) + row("r1", typ=2.88) + row("far", typ=3.29)
            + row("ex", typ=4.42) + row("ey", typ=4.31))
    MAP = {"pad_w": "w", "pad_l": "l", "pitch": "p", "row1_pos": "r1", "ep_far": "far", "ep_w": "ex", "ep_l": "ey"}

    def test_measured(self):
        f = self.root / "p.kicad_mod"
        f.write_text(self.fp())
        dims, problems = land.measure(f)
        self.assertEqual(problems, [])
        self.assertEqual((dims["row1_pos"], dims["ep_far"], dims["far_row_in_ep"]), (2.88, 3.29, True))

    def test_tab_stands_in_for_row_span(self):
        d = part_dir(self.root, self.fp(), land_map=self.MAP, rows=self.ROWS)
        self.assertEqual(land_check(d, data(d)), (land.VERIFIED, []))
        d = part_dir(self.root, self.fp(), land_map=self.MAP, rows=self.ROWS.replace("typ = 3.29", "typ = 3.2"))
        self.assertEqual(land_check(d, data(d)), (land.DIFF, ["ep_far (far): datasheet 3.2 +/- 0.01, footprint 3.29"]))

    def test_tab_row_pad_size_is_not_a_signal_size(self):
        """BSC040N10NS5: drain lead pads 0.8 x 0.6 inside the tab, source pads 0.925 x 0.5: one signal size."""
        def bsc(drain_x):
            ps = [pad(i + 1, -2.863, round((i - 1.5) * 1.27, 4), 0.925, 0.5) for i in range(4)]
            ps += [pad(8 - i, drain_x, round((i - 1.5) * 1.27, 4), 0.8, 0.6) for i in range(4)]
            ps.append(pad(5, 1.0975, 0, 4.455, 4.41))
            return "(footprint \"B\"\n" + "\n".join(ps) + "\n)\n"
        f = self.root / "b.kicad_mod"
        f.write_text(bsc(2.925))
        dims, problems = land.measure(f)
        self.assertEqual(problems, [])
        self.assertEqual((dims["pad_w"], dims["pad_l"], dims["row1_pos"], dims["ep_far"]), (0.5, 0.925, 2.863, 3.325))
        f.write_text(bsc(3.0))  # the drain pads now stick out of the tab: two signal sizes again
        self.assertIn("signal pad sizes", land.measure(f)[1][0])

    def test_drain_pads_outside_the_tab_need_a_row_dimension(self):
        d = part_dir(self.root, self.fp(drain_x=3.0), land_map=self.MAP, rows=self.ROWS)
        st, why = land_check(d, data(d))
        self.assertEqual(st, land.UNCHECKED)
        self.assertIn("row_span or row_gap or row_outer", why[0])


class TestReviewDrawing(unittest.TestCase):
    """The footprint review sheet: dimensions measured from the pads, the land table, the corner radii."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_soic_dimensions_read_like_a_land_drawing(self):
        from eda import sheet as S
        f = self.root / "f.kicad_mod"
        f.write_text(soic8())
        labels = [d[3] for d in S.footprint_dims(land.pads(f))]
        # pad 1 sits in a horizontal row: 3 equal steps per row, 2 rows
        self.assertEqual(labels, ["8X 0.6", "8X 1.55", "6X 1.27", "5.4 c-c", "4.41 overall", "6.95 overall"])

    def test_two_pad_part_gets_centre_distance_and_gap(self):
        from eda import sheet as S
        ps = [("1", -0.725, 0, 0.65, 0.9), ("2", 0.725, 0, 0.65, 0.9)]
        self.assertEqual([d[3] for d in S.footprint_dims(ps)],
                         ["2X 0.65", "2X 0.9", "1.45 c-c", "0.8 gap", "2.1 overall", "0.9 overall"])

    def test_pads_turned_on_other_sides_count_once_each(self):
        """A quad package: pads on the left/right columns and turned pads on the top/bottom rows are one size."""
        from eda import sheet as S
        ps = [(str(i + 1), -3, i * 0.5, 1.2, 0.3) for i in range(3)]
        ps += [(str(i + 4), 1 + i * 0.5, 3, 0.3, 1.2) for i in range(3)]
        dims = [d[3] for d in S.footprint_dims(ps)]
        self.assertEqual(dims[:3], ["6X 1.2", "6X 0.3", "4X 0.5"])

    def test_four_equal_rows_have_one_length(self):
        """An LQFP land drawing prints the length of a row; rows of different lengths have none."""
        import tempfile
        from pathlib import Path

        def measured(last):
            at = [(x, y, w, h) for k in range(4) for x, y, w, h in ((-5, k * 0.5 - 0.75, 1.2, 0.3), (5, k * 0.5 - 0.75, 1.2, 0.3), (k * 0.5 - 0.75, -5, 0.3, 1.2))]
            at += [(k * 0.5 - 0.75, 5, 0.3, 1.2) for k in range(last)]
            pads = " ".join(f'(pad "{i}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu"))' for i, (x, y, w, h) in enumerate(at, 1))
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "a.kicad_mod"
                f.write_text(f'(footprint "a" {pads})')
                return land.measure(f)[0].get("outer_len")
        self.assertEqual((measured(4), measured(3)), (1.8, None))

    def test_the_drawing_shows_what_the_datasheet_prints(self):
        """Every mapped quantity of every part is drawn once (a set quantity once per distance but 0), with the value eda.kicad
        measures and the datasheet's letter."""
        from eda.part import read_toml
        seen = 0
        for f in sorted(ROOT.glob("parts/*/*/component.toml")):
            d = read_toml(f)
            fp = f.parent / d["part"].get("kicad_footprint", "-")
            wanted = land.printed(d, fp) if fp.is_file() else {}
            if not wanted:
                continue
            got, measured = land.land_dims(land.pads(fp), wanted, land.pad_outlines(fp), land.paste_pads(fp)), land.measure(fp)[0]
            text = [t for *_, t, _ in got]
            want = [float(v) for q in wanted for v in (measured[q] if q in land.SETS else (measured[q],)) if q not in land.SETS or v]
            self.assertEqual(len(got), len(want), (f.parent.name, wanted, text))
            values = sorted(float(t.split()[-1]) for t in text)
            for a, b in zip(values, sorted(want)):
                self.assertAlmostEqual(a, b, places=3, msg=f.parent.name)
            self.assertTrue(all(any(t.startswith(f"{s} = ") for t in text) for s in wanted.values() if s), f.parent.name)
            seen += 1
        self.assertGreaterEqual(seen, 50)

    def test_image_has_dimension_ink(self):
        from eda import sheet as S
        img = S.footprint_image([("1", -1.0, 0.0, 0.6, 0.9), ("2", 1.0, 0.0, 0.6, 0.9)], radii=[0.1, 0.1])
        w, h, px = img
        reds = sum(1 for i in range(0, len(px), 3) if px[i] > 150 and px[i + 1] < 80 and px[i + 2] < 80)
        self.assertGreater(reds, 50)

    def test_pad_radii_follow_the_shape(self):
        f = self.root / "r.kicad_mod"
        f.write_text('(footprint "R"\n'
                     '(pad "1" smd roundrect (at 0 0) (size 1.45 0.3) (layers "F.Cu") (roundrect_rratio 0.166667))\n'
                     '(pad "2" smd roundrect (at 0 1) (size 1 0.4) (layers "F.Cu"))\n'
                     '(pad "3" smd oval (at 0 2) (size 1 0.6) (layers "F.Cu"))\n'
                     '(pad "4" smd rect (at 0 3) (size 1 0.6) (layers "F.Cu"))\n)\n')
        r = land.pad_radii(f)
        self.assertEqual(len(r), len(land.pads(f)))
        self.assertAlmostEqual(r[0], 0.05, places=4)
        self.assertEqual(r[1:], [0.1, 0.3, 0.0])

    def test_land_table_sets_each_dimension_beside_its_row(self):
        d = part_dir(self.root, soic8(), land_map=SOIC_MAP, rows=SOIC_ROWS.replace("typ = 1.27", "typ = 1.3"))
        table = {q: (ks, want, got, v) for q, ks, want, got, v in land.land_table(d, data(d))}
        self.assertEqual(table["pad_w"], (["lp_w"], "0.6 +/- 0.01", 0.6, "OK"))
        self.assertEqual(table["pitch"], (["lp_pitch"], "1.3 +/- 0.01", 1.27, "DIFF"))
        self.assertEqual(table["pad_gap"], ([], "-", 0.67, "-"))  # measured, no row mapped: nothing to compare


def fcrlf(corner_x=1.05, end_x=(-0.55, -0.05, 0.5), leg=0.25):
    """TI's WQFN-FCRLF land shape: side columns at x = +/-1.2 (pads long in x), end rows at y = +/-1.7 at uneven steps, four
    L-shaped corner pads (legs 0.25 wide on x = +/-corner_x and y = +/-1.5) and an exposed pad off centre."""
    ps = [pad(n, s * 1.2, y, 0.6, 0.25) for s, ns in ((-1, range(2, 7)), (1, range(16, 11, -1))) for n, y in zip(ns, (-1, -0.5, 0, 0.5, 1))]
    ps += [pad(n, x, s * 1.7, 0.25, 0.6) for s, ns in ((1, (8, 9, 10)), (-1, (20, 19, 18))) for n, x in zip(ns, end_x)]
    for n, sx, sy in ((1, -1, -1), (7, -1, 1), (11, 1, 1), (17, 1, -1)):
        # the L: one leg along y in the end row's line, one along x in the side column's line, joined at the anchor
        h = leg / 2
        pts = [(h, h), (-0.45, h), (-0.45, -h), (-h, -h), (-h, -0.5), (h, -0.5)]
        xy = " ".join(f"(xy {round(-sx * u, 4)} {round(-sy * v, 4)})" for u, v in pts)
        ps.append(f'(pad "{n}" smd custom (at {sx * corner_x} {sy * 1.5}) (size 0.2 0.2) (layers "F.Cu") '
                  f'(primitives (gr_poly (pts {xy}) (width 0) (fill yes))))')
    ps.append(pad(21, -0.075, 0, 0.95, 2.1))
    return "(footprint \"T\"\n" + "\n".join(ps) + "\n)\n"


FCRLF_ROWS = (row("w", typ=0.25) + row("l", typ=0.6) + row("cw", typ=0.575) + row("cl", typ=0.625) + row("cx", typ=1.05)
              + row("cy", typ=1.5) + row("col", typ=1.2) + row("rowy", typ=1.7) + row("ex1", typ=0.05) + row("ex2", typ=0.5)
              + row("ex3", typ=0.55) + row("sy0", typ=0) + row("sy1", typ=0.5) + row("sy2", typ=1) + row("epw", typ=0.95)
              + row("epl", typ=2.1) + row("epx", typ=0.075))
FCRLF_MAP = {"pad_w": "w", "pad_l": "l", "corner_w": "cw", "corner_l": "cl", "corner_x": "cx", "corner_y": "cy", "col_x": "col",
             "row_y": "rowy", "along_x": ["ex1", "ex2", "ex3"], "along_y": ["sy0", "sy1", "sy2"], "ep_w": "epw", "ep_l": "epl",
             "ep_x": "epx"}


class TestArcRadii(unittest.TestCase):
    def test_arcs_of_a_custom_outline_and_roundrect_corners(self):
        # a 1 x 0.6 rectangle with one corner of radius 0.2 and one of 0.05, chords to 4 decimals as footprint files store them
        def arc(cx, cy, r, a0):
            return [(round(cx + r * math.cos(math.radians(a0 + 10 * i)), 4), round(cy + r * math.sin(math.radians(a0 + 10 * i)), 4))
                    for i in range(10)]
        pts = [(-0.5, -0.3)] + arc(0.3, -0.1, 0.2, -90) + arc(0.45, 0.25, 0.05, 0) + [(-0.5, 0.3)]
        xy = " ".join(f"(xy {x} {y})" for x, y in pts)
        text = ('(footprint "T"\n(pad "1" smd custom (at 0 0) (size 0.2 0.2) (layers "F.Cu") '
                f'(primitives (gr_poly (pts {xy}) (width 0) (fill yes))))\n'
                '(pad "2" smd roundrect (at 2 0) (size 0.25 0.6) (layers "F.Cu") (roundrect_rratio 0.2))\n'
                '(pad "3" smd rect (at 3 0) (size 0.25 0.6) (layers "F.Cu"))\n)\n')
        with tempfile.TemporaryDirectory() as d:
            fp = Path(d) / "t.kicad_mod"
            fp.write_text(text)
            self.assertEqual(land.arc_radii(fp), [[0.05, 0.2], [0.05], []])
            arcs = land.pad_arcs(fp)
            self.assertEqual([len(a) for a in arcs], [2, 4, 0])
            mid = {r: p for r, p in arcs[0]}  # each arc spans 0 to 90 degrees of its circle: its midpoint is at 45
            for r, cx, cy, a in ((0.2, 0.3, -0.1, -45), (0.05, 0.45, 0.25, 45)):
                self.assertLess(math.dist(mid[r], (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))), 0.002)
            inset = 0.05 * (1 - math.sqrt(0.5))  # the roundrect's top left corner, at 45 degrees
            self.assertLess(math.dist(arcs[1][0][1], (2 - 0.125 + inset, -0.3 + inset)), 1e-9)

    def test_one_label_for_each_radius(self):
        from eda import sheet as S
        p = (0.0, 0.0)
        arcs = [[(0.05, p)] * 4, [(0.05, p)] * 4, [(0.1, p)], [(0.1, p)], [(0.223, p)] * 3 + [(0.005, p)]]
        self.assertEqual([t for t, _ in S.radius_labels([None] * 5, arcs)], ["R0.05", "R0.1", "3X R0.223"])
        self.assertEqual([t for t, _ in S.radius_labels([None] * 3, arcs[:3])], ["R0.05 TYP", "R0.1"])

    def test_leaders_end_on_their_arcs_and_square_corners_get_none(self):
        from eda import sheet as S
        with tempfile.TemporaryDirectory() as d:
            fp = Path(d) / "t.kicad_mod"
            rounded = fcrlf().replace('(layers "F.Cu" "F.Mask" "F.Paste"))', '(layers "F.Cu") (roundrect_rratio 0.2))')
            rounded = rounded.replace("smd rect", "smd roundrect")
            for text, want in ((fcrlf(), []), (rounded, ["4X R0.19", "R0.05 TYP"])):
                fp.write_text(text)
                pads, arcs, got = land.pads(fp), land.pad_arcs(fp), []
                S.footprint_image(pads, outlines=land.pad_outlines(fp), arcs=arcs, leaders=got)
                self.assertEqual([t for t, _, _ in got], want)
                for _, num, tip in got:
                    self.assertIn(tip, [p for q, own in zip(pads, arcs) if q[0] == num for _, p in own])


class TestCornerPads(unittest.TestCase):
    def test_a_part_without_corner_pads_has_no_leg_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = part_dir(Path(tmp), soic8(), {"pad_w": "w"}, row("w", typ=0.6))
            self.assertNotIn("corner_leg", [r[0] for r in land.land_table(d, data(d))])

    """Four-sided packages with L-shaped corner pads, side rows at different distances and uneven steps (TI's RZT0020A)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, fp, land_map=FCRLF_MAP, rows=FCRLF_ROWS):
        d = part_dir(self.root, fp, land_map, rows)
        return land_check(d, data(d))

    def test_measures_corner_legs_rows_and_positions(self):
        f = self.root / "f.kicad_mod"
        f.write_text(fcrlf())
        dims, problems = land.measure(f)
        self.assertEqual(problems, [])
        self.assertEqual((dims["corner_w"], dims["corner_l"], dims["corner_x"], dims["corner_y"]), (0.575, 0.625, 1.05, 1.5))
        self.assertEqual((dims["col_x"], dims["row_y"], dims["along_x"], dims["along_y"]), (1.2, 1.7, (0.05, 0.5, 0.55), (0.0, 0.5, 1.0)))
        self.assertEqual((dims["ep_x"], dims["positions"], dims["corner_leg"]), (0.075, 20, 0.25))
        self.assertNotIn("pitch", dims)

    def test_verified(self):
        self.assertEqual(self.state(fcrlf()), (land.VERIFIED, []))

    def test_corner_off_its_line_is_diff(self):
        st, why = self.state(fcrlf(corner_x=1.1))
        self.assertEqual(st, land.DIFF)
        self.assertEqual(why, ["corner_x (cx): datasheet 1.05 +/- 0.01, footprint 1.1"])

    def test_pad_off_its_place_is_diff(self):
        st, why = self.state(fcrlf(end_x=(-0.55, -0.05, 0.45)))
        self.assertEqual(st, land.DIFF)
        self.assertEqual(why, ["along_x (ex1, ex2, ex3): datasheet 0.05, 0.5, 0.55, footprint 0.05, 0.45, 0.55"])

    def test_corner_legs_are_checked_against_the_pad_width(self):
        """TI's "24X (0.25)" counts the eight corner legs with the sixteen pads: a leg of another width is a DIFF."""
        st, why = self.state(fcrlf(leg=0.3))
        self.assertEqual(st, land.DIFF)
        self.assertIn("corner_leg (w): datasheet 0.25 +/- 0.01, footprint 0.3", why)

    def test_positions_must_be_mapped(self):
        m = {k: v for k, v in FCRLF_MAP.items() if k != "along_x"}
        self.assertEqual(self.state(fcrlf(), land_map=m), (land.UNCHECKED, ["[land] map incomplete: along_x"]))

    def test_uneven_steps_without_corner_pads_stay_unsupported(self):
        ps = [pad(i + 1, x, 2.7, 0.6, 1.55) for i, x in enumerate((-1.9, -0.6, 0.6, 1.9))]
        ps += [pad(8 - i, x, -2.7, 0.6, 1.55) for i, x in enumerate((-1.9, -0.6, 0.6, 1.9))]
        f = self.root / "f.kicad_mod"
        f.write_text("(footprint \"T\"\n" + "\n".join(ps) + "\n)\n")
        self.assertEqual(land.measure(f)[1], ["signal pad pitch not uniform: [1.2, 1.3]"])

    def test_dimensions_drawn_on_the_pads(self):
        f = self.root / "f.kicad_mod"
        f.write_text(fcrlf())
        got = {d[3] for d in land.land_dims(land.pads(f), {q: "" for q in FCRLF_MAP}, land.pad_outlines(f))}
        self.assertTrue({"1.05", "1.5", "1.2", "1.7", "0.05", "0.55", "0.075", "4X 0.575", "4X 0.625", "24X 0.25"} <= got, got)

    def test_outlines_of_custom_pads(self):
        f = self.root / "f.kicad_mod"
        f.write_text(fcrlf())
        outs = land.pad_outlines(f)
        one = outs[[p[0] for p in land.pads(f)].index("1")]
        self.assertEqual(len(one), 6)
        self.assertIn((-1.5, -1.375), [(round(x, 4), round(y, 4)) for x, y in one])
        self.assertIsNone(outs[0])

    def test_real_footprint_lm656x5_q1(self):
        folder = ROOT / "parts/TexasInstruments/LM656x5-Q1"
        self.assertEqual(land_check(folder, data(folder)), (land.VERIFIED, []))


def th(n, x, y, drill, kind="thru_hole circle"):
    return f'(pad "{n}" {kind} (at {x} {y}) (size {drill + 1} {drill + 1}) (drill {drill}) (layers "*.Cu" "*.Mask"))'


def jack(stagger=1.27, peg_x=-1.27):
    """Eight pins in two staggered rows, two LEDs, two shield tabs and two unnumbered pegs, as an RJ45 land drawing places them."""
    ps = [th(i + 1, round(i * stagger, 4), 0 if i % 2 == 0 else -2.54, 0.9) for i in range(8)]
    ps += [th(9, -2.23, 10.41, 0.9), th(10, 0.31, 10.41, 0.9), th(11, 8.58, 10.41, 0.9), th(12, 11.12, 10.41, 0.9)]
    ps += [th("SH", -3.405, 3.3, 1.7), th("SH", 12.295, 3.3, 1.7)]
    ps += [th("", peg_x, 6.35, 3.2, "np_thru_hole circle"), th("", round(peg_x + 11.43, 4), 6.35, 3.2, "np_thru_hole circle")]
    return "(footprint \"T\"\n" + "\n".join(ps) + "\n)\n"


JACK_ROWS = (row("l_span", typ=8.89) + row("l_rp", typ=2.54) + row("l_p", typ=1.27) + row("l_h", typ=0.9) + row("l_tab", typ=1.7)
             + row("l_peg", typ=3.2) + row("l_in", typ=8.27) + row("l_pegs", typ=11.43) + row("l_out", typ=13.35) + row("l_tabs", typ=15.7)
             + row("l_r2", typ=8.89) + row("l_r1", typ=6.35) + row("l_tr", typ=3.05) + row("l_led", typ=4.06))
JACK_HOLES = ('[land.holes]\nl_span = "x 1-8"\nl_rp = "x pitch 1,3,5,7"\nl_p = "x pitch 1-8"\nl_h = "drill 1-12"\nl_tab = "drill SH"\n'
              'l_peg = "drill hole"\nl_in = "x 10 11"\nl_pegs = "x hole"\nl_out = "x 9 12"\nl_tabs = "x SH"\nl_r2 = "y 2,4,6,8 hole"\n'
              'l_r1 = "y 1,3,5,7 hole"\nl_tr = "y SH hole"\nl_led = "y 9-12 hole"\n')


class TestHoles(unittest.TestCase):
    """[land.holes]: a through-hole land drawing's rows, each measured between hole centres or as a drill (eda.kicad.hole_check)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, fp, holes=JACK_HOLES, rows=JACK_ROWS):
        return part_dir(self.root, fp, rows=holes + "\n" + rows)

    def test_every_row_matches(self):
        d = self.make(jack())
        self.assertEqual(land_check(d, data(d)), ("VERIFIED", []))
        table = {k: (got, v) for k, _, _, got, v, _ in land.hole_table(d, data(d))}
        self.assertEqual(table["l_r2"], (8.89, "OK"))
        self.assertEqual(table["l_pegs"], (11.43, "OK"))
        self.assertEqual(table["l_h"], (0.9, "OK"))

    def test_a_moved_hole_is_a_diff(self):
        d = self.make(jack(stagger=1.3))           # pitch 1.3: the 1.27 and 2.54 rows and the 8.89 span differ
        state, found = land_check(d, data(d))
        self.assertEqual(state, "DIFF")
        self.assertTrue(any(f.startswith("l_p (x pitch 1-8): datasheet 1.27 +/- 0.01, footprint 1.3") for f in found), found)

    def test_a_hole_no_row_places_is_unchecked(self):
        holes = JACK_HOLES.replace('l_led = "y 9-12 hole"\n', "")
        d = self.make(jack(), holes=holes, rows=JACK_ROWS.replace("[param.l_led]", "[param.l_led_unused]"))
        state, found = land_check(d, data(d))
        self.assertEqual(state, "UNCHECKED")
        self.assertIn("y: 9, 10, 11, 12", found[0])

    def test_specs(self):
        d = self.make(jack())
        hs = land.holes(d / "T1.kicad_mod")
        self.assertEqual(land.hole_value(hs, "x 1 8"), (8.89, None))
        self.assertEqual(land.hole_value(hs, "y 2 hole"), (8.89, None))
        self.assertIsNone(land.hole_value(hs, "y 1-8 hole")[0])          # two rows are not one line
        self.assertIn("no pad 13", land.hole_value(hs, "drill 13")[1])
        self.assertIn("drills differ", land.hole_value(hs, "drill 1,SH")[1])
        self.assertIn("not \"drill", land.hole_value(hs, "z 1 2")[1])

    def test_eda_check_validates_the_table(self):
        from eda.check import check_land
        params = tomllib.loads(JACK_ROWS)["param"]
        self.assertEqual(check_land(tomllib.loads(JACK_HOLES)["land"], params), [])
        bad = check_land({"holes": {"l_h": "radius 1", "l_missing": "drill 1"}}, params)
        self.assertTrue(any("l_h" in b and "not" in b for b in bad) and any("no [param.l_missing]" in b for b in bad), bad)


class TestHoleDims(unittest.TestCase):
    """eda.kicad.hole_dims: the pad drawing carries every dimension of the maker's through-hole drawing, where the maker prints it."""

    def test_every_spec_drawn_on_its_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = part_dir(tmp, jack(), rows=JACK_HOLES + "\n" + JACK_ROWS)
            dims = land.hole_dims(land.holes(d / "T1.kicad_mod"), land.hole_map(data(d)).values())
        got = {(k, label, side) for k, _, _, label, side in dims}
        self.assertEqual(len(dims), 14)
        for want in (("h", "8.89", "near"), ("h", "2.54", "near"), ("h", "1.27", "near"), ("h", "12X Ø0.9", "near"),
                     ("h", "11.43", "far"), ("h", "15.7", "far"), ("h", "Ø3.2", "far"), ("v", "8.89", "near"), ("v", "4.06", "near")):
            self.assertIn(want, got)
        span = next(dm for dm in dims if dm[3] == "8.89" and dm[0] == "h")
        self.assertEqual((span[1], span[2]), ((0.0, 0.0), (8.89, -2.54)))   # pin 1 to pin 8, centre to centre


class TestDrawingBox(unittest.TestCase):
    """eda.review.drawing_box: the maker's drawing under the title that ends a land row's cite heading."""

    def page(self):
        def line(text, x, y):
            words, at = [], x
            for w in text.split():
                words.append((at, y, at + 5 * len(w), y + 12, w))
                at += 5 * len(w) + 3
            return {"words": words}
        return {"w": 612, "h": 792, "lines": [line("Recommended Layout", 46, 140), line("8 Pins, no LED", 130, 199),
                                              line("8 Pins, w/ LED", 409, 199), line("For 100 Base-T", 408, 211),
                                              line("10 Pins, w/ LED", 407, 454)]}

    def test_the_drawing_under_its_title(self):
        from eda.review import drawing_box
        x0, y0, x1, y1 = drawing_box(self.page(), "Recommended Layout, Pin Layout = 1, 8 Pins, w/ LED")
        self.assertTrue(250 < x0 < 320 and x1 == 612 and y0 < 199 and 440 < y1 < 454, (x0, y0, x1, y1))

    def test_no_title_no_box(self):
        from eda.review import drawing_box
        self.assertIsNone(drawing_box(self.page(), "Recommended Layout, 6 Pins"))


def test_one_sided_smb_limits_are_checked():
    """Littelfuse prints SMB pads as limits only (I, J at least, K at most): the land check and table use them, and the sheet says
    how our pads were chosen inside them."""
    import tomllib
    from eda import kicad, review
    d = ROOT / "parts" / "Littelfuse" / "SMBJ43A"
    data = tomllib.loads((d / "component.toml").read_text())
    assert kicad.land_check(d, data) == ("VERIFIED", [])
    rows = {q: (want, got, ok) for q, _, want, got, ok in kicad.land_table(d, data)}
    assert rows["pad_gap"] == ("at most 2.74", 1.95, "OK") and rows["pad_l"][0] == "at least 2.26"
    basis = review.smb_basis(data)
    assert basis[1].startswith("  gap 1.95 = G min 5.21 - 2 x E max 1.52") and all(len(line) < 110 for line in basis)
    assert kicad._passes({"max": 2.74}, 2.8, 0.01)[0] is False and kicad._passes({"min": 2.26}, 2.2, 0.01)[0] is False


def test_smb_sheet_draws_worst_case_leads():
    """The SMB footprint picture draws the foot E max long and A max wide at G min and G max, and the largest body."""
    import tomllib
    from eda import review
    data = tomllib.loads((ROOT / "parts" / "Littelfuse" / "SMBJ43A" / "component.toml").read_text())
    ov = review.smb_overlay(data)
    assert [k for k, *_ in ov] == ["shortest", "shortest", "longest", "longest", "body"]
    kind, x, _, w, h = ov[1]
    assert round(x - w / 2, 3) == 1.085 and (w, h) == (1.52, 2.2)      # the heel at G min
    assert round(ov[3][1] + ov[3][3] / 2, 3) == 2.795 and ov[4][3:] == (4.75, 3.94)
