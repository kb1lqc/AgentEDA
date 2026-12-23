"""eda.figures: group boxes of a sheet, cropping KiCad's plot, and the check that figures match their sheet."""

import pytest

from eda import figures as F
from eda.part import file_hash


def rect(x0, y0, x1, y1):
    return f"\n\t(rectangle\n\t\t(start {x0} {y0})\n\t\t(end {x1} {y1})\n\t\t(stroke\n\t\t\t(width 0.1524)\n\t\t\t(type dash)\n\t\t)\n\t)"


def text(t, x, y, bold=True):
    return f'\n\t(text "{t}"\n\t\t(at {x} {y} 0)\n\t\t(effects{" (bold yes)" if bold else ""})\n\t)'


SHEET = (rect(10, 10, 100, 50) + text("POWER PATH", 11, 11) + rect(20, 20, 60, 40) + text("INNER", 21, 21)
         + rect(110, 10, 150, 50) + text("UVLO / OV", 111, 11) + text("a note", 112, 12, bold=False))
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100"><title>x date 2026</title><desc>d</desc>'
       '<g><path d="M20 20\nL30 30"/></g><g><path d="M120 20\nL130 30"/><circle cx="140" cy="20" r="1"/><rect x="110" y="10" width="40" height="40"/></g>'
       '<path d="M90 30\nL120 30"/><text x="180" y="90">far</text></svg>')


def test_boxes_are_the_outermost_titled_rectangles():
    assert F.boxes(SHEET) == {"POWER PATH": (10, 10, 100, 50), "UVLO / OV": (110, 10, 150, 50)}


def test_a_box_without_a_title_is_an_error():
    with pytest.raises(ValueError, match="0 titles"):
        F.boxes(rect(10, 10, 100, 50))


def test_crop_keeps_what_touches_the_box_and_drops_the_rest_and_the_date():
    out = F.crop(SVG, (110, 10, 150, 50), "t", "ab", pad=0)
    assert 'viewBox="110.0000 10.0000 40.0000 40.0000"' in out
    assert "M120 20" in out and "M90 30" in out and "circle" in out  # inside, and a wire that enters the box
    assert "M20 20" not in out and "far" not in out and "2026" not in out


def test_a_figure_leaves_out_the_other_circuits_boxes():
    out = F.crop(SVG, (10, 10, 150, 50), "t", "ab", mine=[(10, 10, 100, 50)], others=[(110, 10, 150, 50)])
    assert "M20 20" in out and "M90 30" in out and "M120 20" not in out and "circle" not in out and 'width="40"' not in out


def test_stale_and_missing_figures_are_found(tmp_path):
    d = tmp_path / "blocks" / "B" / "figures"
    d.mkdir(parents=True)
    sheet = d.parent / "B.kicad_sch"
    sheet.write_text(SHEET)
    (d / "figures.toml").write_text('power = ["POWER PATH"]\ndivider = ["UVLO / OV"]\n')
    for name, svg in F.figures(sheet, SVG).items():
        (d / name).write_text(svg)
    assert file_hash(sheet) in (d / "sheet.svg").read_text()
    assert F.stale(tmp_path) == (3, [])
    (d / "divider.svg").unlink()
    (d / "old.svg").write_text("")
    assert F.stale(tmp_path)[1] == ["B: divider.svg is missing", "B: old.svg is not in figures.toml"]
    sheet.write_text(SHEET + "\n")
    assert "B: sheet.svg was drawn from an older sheet" in F.stale(tmp_path)[1]
    (d / "figures.toml").write_text('power = ["POWER PATH"]\n')
    assert "the sheet has ['POWER PATH', 'UVLO / OV']" in F.stale(tmp_path)[1][0]


def test_the_blocks_figures_match_their_sheets():
    assert F.main(["--check"]) == 0
