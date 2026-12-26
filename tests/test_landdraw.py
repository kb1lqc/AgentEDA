"""eda.extract.landdraw: a drawn footprint is taken only when its numbers, its shapes and the pin count agree."""

import sys
from pathlib import Path

from eda.extract import land, landdraw

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import phase3b_pdf as fx  # noqa: E402

K = 20  # points per mm


def so8(numbers, title="Figure 3. SO-8 - Footprint example", w=0.6, l=1.5, span=5.2, pitch=1.27):  # noqa: E741
    """A page with two rows of four pads drawn to scale, and the printed numbers beside them."""
    fills = [(1, 200 + i * pitch * K, y, 200 + i * pitch * K + w * K, y + l * K, 0.6) for i in range(4) for y in (300, 300 + span * K)]
    items = [(100, 250, 9, title)] + [(320, 300 + 20 * i, 8, t) for i, t in enumerate(numbers)] + [fx.footer(1)]
    return fx.build_pdf([items], fills=fills)


def drawn(tmp_path, *args, pins=8, package="SO-8 (SOP)", **kw):
    f = tmp_path / "x.pdf"
    f.write_bytes(so8(*args, **kw))
    return landdraw.read(f, 1)


def test_sizes_come_from_the_printed_numbers_that_fit_the_drawing(tmp_path):
    found, why = drawn(tmp_path, ["1.27", "0.60", "1.50", "3.70", "6.70", "4.90"])
    assert why == "" and [(f["count"], f["rows"]) for f in found] == [(8, 2)]
    assert found[0]["sizes"] == {"pitch": 1.27, "pad_w": 0.6, "pad_l": 1.5, "row_gap": 3.7, "row_outer": 6.7}


def test_a_drawing_that_does_not_fit_or_agree_gives_nothing(tmp_path):
    assert drawn(tmp_path, ["1.27", "0.60", "3.70"])[0] == []  # the pad length is not printed
    assert drawn(tmp_path, ["1.27", "0.60", "1.50"])[0] == []  # no row distance
    assert drawn(tmp_path, ["1.27", "0.60", "1.50", "5.20", "3.75"])[0] == []  # 5.20 - 1.50 is not 3.75
    assert drawn(tmp_path, ["1.27", "0.60", "1.50", "1.52", "3.70"])[0] == []  # which one is the pad length?


def test_a_body_size_in_the_title_is_no_dimension(tmp_path):
    found, _ = drawn(tmp_path, ["1.27", "0.60", "1.50", "5.20"], "SO-8 land pattern, 3.75 mm Body")
    assert found[0]["sizes"] == {"pitch": 1.27, "pad_w": 0.6, "pad_l": 1.5, "row_span": 5.2}


def test_the_page_must_name_the_package_and_the_pads_match_its_pins(tmp_path):
    f = tmp_path / "x.pdf"
    f.write_bytes(so8(["1.27", "0.60", "1.50", "5.20"], "Figure 3. SOIC8 - Footprint example"))
    assert land.drawn(f, "SOIC8 (150 mil)", 8)[0]["title"] == "Figure 3. SOIC8 - Footprint example"
    assert land.drawn(f, "SOIC9 (150 mil)", 9)[0] is None  # an exposed pad the reader did not see
    d, why = land.drawn(f, "TSSOP8", 8)
    assert d is None and "names it" in why


def qfn(numbers, ep=(1.6, 2.4), turned=False):
    """Two rows of four pads with a rectangle between them; turned: the rows stand upright on the page."""
    boxes = [(i * 0.65, y, i * 0.65 + 0.3, y + 0.6) for i in range(4) for y in (0, 2.8)]
    cx, cy = 1.5 * 0.65 + 0.15, 1.7
    boxes.append((cx - ep[1] / 2, cy - ep[0] / 2, cx + ep[1] / 2, cy + ep[0] / 2))
    boxes = [(b[1], b[0], b[3], b[2]) if turned else b for b in boxes]
    fills = [(1, *(round(220 + v * K if i % 2 == 0 else 320 + v * K, 2) for i, v in enumerate(b)), 0.6) for b in boxes]
    items = [(100, 250, 9, "Figure 3. DFN8 - Footprint example")] + [(300, 300 + 18 * i, 8, t) for i, t in enumerate(numbers)] + [fx.footer(1)]
    return fx.build_pdf([items], fills=fills)


def test_a_rectangle_in_the_middle_is_the_exposed_pad_of_a_part_with_one_pin_more(tmp_path):
    f, numbers = tmp_path / "x.pdf", ["0.65", "0.30", "0.60", "2.80", "1.60", "2.40"]
    for turned in (False, True):                           # the sizes are those of the footprint with its leads along x, however it is drawn
        f.write_bytes(qfn(numbers, turned=turned))
        d, why = land.drawn(f, "DFN8 (3x3)", 9)
        assert why == "" and d["count"] == 9 and (d["sizes"]["ep_w"], d["sizes"]["ep_l"], d["sizes"]["row_span"]) == (1.6, 2.4, 2.8)
        assert "ep_w" not in land.drawn(f, "DFN8 (3x3)", 8)[0]["sizes"]  # the outline of a body looks the same
    f.write_bytes(qfn(numbers[:5]))                        # one side of the pad is not printed
    assert land.drawn(f, "DFN8 (3x3)", 9)[0] is None
