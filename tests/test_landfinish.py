"""The finish of a land pattern: pad corner radius, solder mask clearance and stencil apertures, read from the datasheet
(eda.extract.landfinish), drawn (eda.libdraw), measured and checked (eda.kicad.finish, land_check) and shown (eda.review)."""

import tempfile
import tomllib
from pathlib import Path

import pytest

from eda import kicad, libdraw, review, sheet
from eda.extract import landfinish
from eda.part import ROOT, find, read_toml

DP = ROOT / "docs" / "datasheets" / "dp83826e.pdf"


def need(pdf):
    if review.D.check_file(str(pdf)):
        pytest.skip("datasheet not on this machine (eda.fetch)")


def qfn(margin=None, ep_ratio=None, paste=((-0.57, -0.57), (0.57, -0.57), (-0.57, 0.57), (0.57, 0.57)), size=0.94, paste_ratio=None):
    """Eight lead pads in two rows and an exposed pad 2.1 mm square with its own paste apertures."""
    m = "" if margin is None else f" (solder_mask_margin {margin})"
    out = ['(footprint "T"']
    for i in range(4):
        y = (i - 1.5) * 0.5
        out.append(f'(pad "{i + 1}" smd roundrect (at -2.4 {y}) (size 0.6 0.25) (roundrect_rratio 0.2) (layers "F.Cu" "F.Mask" "F.Paste"){m})')
        out.append(f'(pad "{8 - i}" smd roundrect (at 2.4 {y}) (size 0.6 0.25) (roundrect_rratio 0.2) (layers "F.Cu" "F.Mask" "F.Paste"){m})')
    shape = f"roundrect (at 0 0) (size 2.1 2.1) (roundrect_rratio {ep_ratio})" if ep_ratio else "rect (at 0 0) (size 2.1 2.1)"
    out.append(f'(pad "9" smd {shape} (layers "F.Cu" "F.Mask"){m})')
    for x, y in paste:
        sh = f"roundrect (at {x} {y}) (size {size} {size}) (roundrect_rratio {paste_ratio})" if paste_ratio else f"rect (at {x} {y}) (size {size} {size})"
        out.append(f'(pad "" smd {sh} (layers "F.Paste"))')
    return "\n".join(out) + "\n)\n"


def measure(text):
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "t.kicad_mod"
        f.write_text(text)
        return kicad.finish(f)


def test_finish_measures_radius_mask_and_paste():
    got = measure(qfn(margin=0.07, ep_ratio=0.05 / 2.1, paste_ratio=0.05 / 0.94))
    assert got["pad_radius"] == 0.05 and got["ep_radius"] == 0.05 and got["mask_clear"] == 0.07
    assert (got["paste_ep_n"], got["paste_ep_w"], got["paste_ep_l"], got["paste_ep_x"], got["paste_ep_y"]) == (4, 0.94, 0.94, 0.57, 0.57)
    assert got["paste_ep_radius"] == 0.05


def test_finish_without_mask_margin_leaves_it_out():
    got = measure(qfn())
    assert "mask_clear" not in got and got["ep_radius"] == 0.0


def test_finish_mask_on_some_pads_only():
    text = qfn().replace('(pad "1" smd roundrect (at -2.4 -0.75) (size 0.6 0.25) (roundrect_rratio 0.2) (layers "F.Cu" "F.Mask" "F.Paste"))',
                         '(pad "1" smd roundrect (at -2.4 -0.75) (size 0.6 0.25) (roundrect_rratio 0.2) (layers "F.Cu" "F.Mask" "F.Paste") (solder_mask_margin 0.05))')
    assert measure(text)["mask_clear"] == "not on every pad"


def row(key, **v):
    vals = "\n".join(f"{k} = {x}" for k, x in v.items())
    return f'[param.{key}]\nname = "{key}"\nkind = "mechanical"\nscope = "na"\nunit = "mm"\n{vals}\nconditions = "-"\ncite = "DS p.1, {key}"\n'


LAND = (row("lp_w", typ=0.25) + row("lp_l", typ=0.6) + row("lp_pitch", typ=0.5) + row("lp_span", typ=4.8) + row("lp_ep", typ=2.1))
MAP = '[land]\npad_w = "lp_w"\npad_l = "lp_l"\npitch = "lp_pitch"\nrow_span = "lp_span"\nep_w = "lp_ep"\nep_l = "lp_ep"\n'


def check(fp, rows):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "T.kicad_mod").write_text(fp)
        (d / "component.toml").write_text(f'[part]\nvalue = "T"\nkicad_footprint = "T.kicad_mod"\n{MAP}\n{LAND}{rows}')
        return kicad.land_check(d, tomllib.loads((d / "component.toml").read_text()))


def test_land_check_reads_finish_rows_by_key():
    rows = row("land_mask_clear", max=0.07) + row("land_pad_radius", typ=0.05) + row("land_paste_ep_w", typ=0.94)
    assert check(qfn(margin=0.07), rows)[0] == kicad.VERIFIED
    assert check(qfn(margin=0.05), rows)[0] == kicad.VERIFIED      # 0.07 MAX: a smaller opening passes
    state, why = check(qfn(margin=0.1), rows)
    assert state == kicad.DIFF and why == ["mask_clear (land_mask_clear): datasheet 0.07 max, footprint 0.1"]
    state, why = check(qfn(), rows)
    assert state == kicad.DIFF and why == ["mask_clear (land_mask_clear): datasheet 0.07 max, footprint none"]
    state, why = check(qfn(margin=0.07, size=0.815), rows)
    assert state == kicad.DIFF and "paste_ep_w (land_paste_ep_w): datasheet 0.94 +/- 0.01, footprint 0.815" in why


def test_land_table_lists_finish_rows():
    rows = row("land_mask_clear", max=0.07)
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "T.kicad_mod").write_text(qfn(margin=0.07))
        (d / "component.toml").write_text(f'[part]\nvalue = "T"\nkicad_footprint = "T.kicad_mod"\n{MAP}\n{LAND}{rows}')
        table = kicad.land_table(d, tomllib.loads((d / "component.toml").read_text()))
    assert ("mask_clear", ["land_mask_clear"], "0.07 max", 0.07, "OK") in table


def test_paste_windows_from_rows():
    data = {"param": {"land_paste_ep_n": {"typ": 4}, "land_paste_ep_w": {"typ": 0.94}, "land_paste_ep_l": {"typ": 0.94},
                      "land_paste_ep_x": {"typ": 0.57}, "land_paste_ep_y": {"typ": 0.57}, "land_paste_ep_radius": {"typ": 0.05}}}
    got = libdraw.paste_windows(data, 0, 0)
    assert sorted((x, y) for x, y, *_ in got) == [(-0.57, -0.57), (-0.57, 0.57), (0.57, -0.57), (0.57, 0.57)]
    assert {(w, h, r) for *_, w, h, r in got} == {(0.94, 0.94, 0.05)}
    assert libdraw.paste_windows({"param": {}}, 0, 0) is None
    with pytest.raises(ValueError):
        libdraw.paste_windows({"param": {"land_paste_ep_n": {"typ": 6}, "land_paste_ep_w": {"typ": 0.5}, "land_paste_ep_l": {"typ": 0.5}}}, 0, 0)
    assert libdraw.finish_value({"param": {"land_mask_clear": {"max": 0.07}}}, "mask_clear") == 0.07


def test_dp83826_footprint_is_drawn_from_its_finish_rows():
    folder = find("DP83826ERHB")[0]
    data = read_toml(folder / "component.toml")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "t.kicad_mod"
        f.write_text(libdraw.footprint_text(folder, data)[0])
        got = kicad.finish(f)
        assert {q: got[q] for q in kicad.FINISH} == {"pad_radius": 0.05, "ep_radius": 0.05, "mask_clear": 0.07, "paste_ep_n": 4, "paste_ep_w": 0.94,
                                                     "paste_ep_l": 0.94, "paste_ep_x": 0.57, "paste_ep_y": 0.57, "paste_ep_radius": 0.05}
        # without the finish rows: the library's choices (TI radius on the leads, 2 x 2 apertures over 60 %, no mask margin)
        bare = {**data, "param": {k: v for k, v in data["param"].items() if k not in landfinish.KEYS}}
        f.write_text(libdraw.footprint_text(folder, bare)[0])
        got = kicad.finish(f)
        assert got["pad_radius"] == 0.05 and got["ep_radius"] == 0 and "mask_clear" not in got and got["paste_ep_w"] == 0.815


def test_compare_sees_a_finish_change():
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "a.kicad_mod", Path(tmp) / "b.kicad_mod"
        a.write_text(qfn(margin=0.07))
        b.write_text(qfn())
        assert libdraw.compare(a, b) == ["mask_clear: 0.07 | was none"]


def test_reader_dp83826():
    need(DP)
    data = read_toml(find("DP83826ERHB")[0] / "component.toml")
    got, asks = landfinish.read(data, str(DP))
    assert not asks
    assert {q: v[0] for q, v in got.items()} == {"mask_clear": 0.07, "pad_radius": 0.05, "ep_radius": 0.05, "paste_ep_n": 4, "paste_ep_w": 0.94,
                                                 "paste_ep_l": 0.94, "paste_ep_x": 0.57, "paste_ep_y": 0.57, "paste_ep_radius": 0.05}
    assert got["mask_clear"][1] == "0.07 MAX" and got["mask_clear"][5]["side"] == "max"
    assert got["paste_ep_x"][1] == "2X (0.57)" and got["paste_ep_y"][1] == "(0.57)"   # printed below the pad, beside it
    assert got["paste_ep_n"][3] == 113 and got["pad_radius"][3] == 112
    text, keys, asks = landfinish.propose({**data, "param": {}}, str(DP))
    assert len(keys) == 9 and not asks and 'cite       = "DS PDF p.113, Example Stencil Design RHB0032M, Solder Paste Example, 4X (0.94)"' in text
    assert landfinish.propose(data, str(DP))[1] == []           # rows already there


def test_reader_inch_drawing_takes_the_millimetres():
    folder = find("TCAN3404DQ1")[0]
    data = read_toml(folder / "component.toml")
    pdf = ROOT / data["part"]["datasheet_file"]
    need(pdf)
    got, _ = landfinish.read(data, str(pdf))
    assert got["mask_clear"][:2] == (0.07, ".0028 MAX [0.07]") and got["pad_radius"][:2] == (0.05, "(R.002) TYP [0.05]")


def test_reader_asks_about_an_exposed_pad_it_cannot_settle():
    folder = find("LM5163")[0]
    data = read_toml(folder / "component.toml")
    pdf = ROOT / data["part"]["datasheet_file"]
    need(pdf)
    got, asks = landfinish.read(data, str(pdf))
    assert "ep_radius" not in got and "pad_radius" in got and any("exposed pad's corners" in a for a in asks)


def test_callouts_join_a_bracket_apart_and_name_a_via():
    def w(x, y, text):
        return (x, y, x + 6 * len(text), y + 8, text)
    page = {"lines": [{"words": [w(300, 100, "2.1)")]}, {"words": [w(288, 101, "(")]}, {"words": [w(270, 130, "4X"), w(288, 130, "(")]},
                      {"words": [w(300, 130, "0.94)")]}, {"words": [w(100, 200, "VIA"), w(125, 200, "TYP")]}]}
    assert [c[0] for c in review.callouts(page)] == ["(2.1)", "4X (0.94)", "VIA TYP"]


def test_footprint_sheet_compares_the_stencil_page():
    need(DP)
    label = review.sheet_footprint(find("DP83826ERHB")[0])[0]
    rows = [ln.split(" | ") for ln in label if ln.count(" | ") == 3]
    by = {}
    for c in rows:
        by.setdefault(c[0], []).append(tuple(c[1:]))
    assert ("solder mask opening beyond the copper", "0.07", "OK") in by["0.07 MAX"]
    assert ("exposed pad width; exposed pad length", "2.1; 2.1", "OK") in by["(2.1)"]
    assert ("paste aperture width; paste aperture length", "0.94; 0.94", "OK") in by["4X (0.94)"]
    assert ("paste aperture centre x", "0.57", "OK") in by["2X (0.57)"]
    assert ("thermal via", "none drawn", "not read: its number is not in the PDF's text") in by["VIA TYP"]
    assert "-- stencil and finish, p.113" in label


def test_footprint_image_draws_paste_and_mask():
    pads = [("1", -1, 0, 0.6, 0.25), ("2", 1, 0, 0.6, 0.25), ("3", 0, 0, 1, 1)]
    assert sheet.footprint_image(pads, paste=[(0, 0, 0.5, 0.5, 0.05)], mask=0.07) is not None
