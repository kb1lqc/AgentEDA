"""eda.step reads model sizes from STEP text alone; the numbers here came from OpenCASCADE on the same files."""

import re
import shutil
from pathlib import Path

import pytest

from eda import step
from eda.part import ROOT, find, part_dirs, read_toml

# (lowest corner, highest corner) in mm of the model as it stands in the file
GOLDEN = {
    "ISC035N10NM5LF2": ((-2.95, -2.603, 0), (2.95, 2.603, 1.05)),
    "GCM155": ((-0.5, -0.25, 0), (0.5, 0.25, 0.5)),
    "GCM32E": ((-1.6, -1.25, 0), (1.6, 1.25, 2.5)),
    "ERJ-8ENF": ((-1.6, -0.8, 0), (1.6, 0.8, 0.6)),
    "SMBJ40A": ((-2.7, -1.81, 0), (2.7, 1.81, 2.3)),
    "VNF1248F": ((-2.5, -2.5, 0), (2.5, 2.5, 0.9)),
    "INA229AIDGS": ((-2.45, -1.5, 0), (2.45, 1.5, 1.1)),
    "INA241DGK": ((-2.451, -1.499, 0), (2.451, 1.499, 1.1)),
    "150060RS75000": ((-0.8, -0.4, 0), (0.8, 0.4, 0.7)),
    "TPS48000QDGXQ1": ((-2.45, -2.55, 0), (2.45, 2.55, 1.1)),
    "STM32H723ZET6": ((-11, -11, 0), (11, 11, 1.6)),
    "PTS810SJK250SMTRLFS": ((-2.3, -1.6, 0), (2.3, 1.6, 2.5)),
}


@pytest.mark.parametrize("value", GOLDEN)
def test_size_matches_a_cad_kernel(value):
    folder = find(value)[0]
    lo, hi = step.bbox(step.Step((folder / f"{value}.step").read_text(errors="replace")).points())
    assert lo == pytest.approx(GOLDEN[value][0], abs=0.002) and hi == pytest.approx(GOLDEN[value][1], abs=0.002)


def broken(tmp_path, value, file, old, new):
    folder = tmp_path / value
    shutil.copytree(find(value)[0], folder)
    text = (folder / file).read_text()
    if file.endswith(".kicad_mod"):                        # one space or a line break between the words: the same file
        text = re.sub(r"\s+(?=\))", "", re.sub(r"\s+", " ", text))
    assert old in text
    (folder / file).write_text(text.replace(old, new))
    return folder


def test_a_model_too_tall_for_the_datasheet_is_a_diff(tmp_path):
    state, _, why = step.check(broken(tmp_path, "ERJ-2RKF", "ERJ-2RKF.kicad_mod", "(scale (xyz 1 1 1))", "(scale (xyz 1 1 2))"))
    assert state == "DIFF" and any("height" in w for w in why)


def test_a_model_on_its_edge_is_a_diff_with_the_turn_that_lays_it_flat(tmp_path):
    state, _, why = step.check(broken(tmp_path, "182-009-113R531", "182-009-113R531.kicad_mod", "(rotate (xyz 0 0 0))",
                                      "(rotate (xyz 90 0 0))"))
    assert state == "DIFF" and "rotate (xyz 0 0 0)" in " ".join(why)
    assert step.seat(folder := tmp_path / "182-009-113R531/182-009-113R531.kicad_mod") and step.check(folder.parent)[0] == "OK"
    assert not step.seat(folder)


def test_stakes_through_the_board_need_their_datasheet_length(tmp_path):
    state, _, why = step.check(find("USB4105-GF-A")[0])
    assert state == "OK", why
    folder = broken(tmp_path, "USB4105-GF-A", "component.toml", 'below_board = "stake_below"\n', "")
    state, _, why = step.check(folder)
    assert state == "DIFF" and "not on the board" in " ".join(why)


def test_stakes_of_another_length_are_a_diff(tmp_path):
    folder = broken(tmp_path, "USB4105-GF-A", "USB4105-GF-A.kicad_mod", "(xyz 0 0 0)", "(xyz 0 0 0.5)")
    state, _, why = step.check(folder)
    assert state == "DIFF" and "datasheet" in " ".join(why)


def test_no_model_is_unchecked(tmp_path):
    folder = broken(tmp_path, "BSC040N10NS5", "component.toml", '"BSC040N10NS5.step"', '"none"')
    assert step.check(folder)[0] == "UNCHECKED"


def test_a_row_with_only_a_typ_counts_as_that_size(tmp_path):
    folder = find("VNF1248F")[0]
    assert step.check(folder)[0] == "OK"
    row = read_toml(folder / "component.toml")["param"]["length"]
    assert "typ" in row and not {"min", "max"} & row.keys()
    data = read_toml(folder / "component.toml")
    data["param"]["length"]["typ"] += 0.2
    state, _, why = step.check(folder, data)
    assert state == "DIFF" and any(w.startswith("length") for w in why)


def test_flexible_parts_of_a_model_are_left_out_of_its_size():
    folder = find("ARJM11A1-009-AB-EW2")[0]
    data = read_toml(folder / "component.toml")
    assert step.check(folder, data)[0] == "OK"
    del data["model"]["flexible"]
    state, _, why = step.check(folder, data)
    assert state == "DIFF" and any("width" in w or "height" in w for w in why)


def test_only_a_drawn_model_skips_the_turned_check(tmp_path):
    value = "PTS810SJK250SMTRLFS"
    folder = broken(tmp_path, value, f"{value}.kicad_mod", "(rotate (xyz 0 0 0))", "(rotate (xyz 0 0 90))")
    assert step.check(folder)[0] == "OK"
    data, model = read_toml(folder / "component.toml"), folder / f"{value}.step"
    del data["model"]["draw"]
    model.write_text(model.read_text().replace(step.step_draw.DRAWN, "a maker's model"))
    state, _, why = step.check(folder, data)
    assert state == "DIFF" and "turned" in " ".join(why)


def test_the_whole_library_reads(capsys):
    step.main([])
    out = capsys.readouterr().out
    assert len([ln for ln in out.splitlines() if " | " in ln]) >= len(list(Path(ROOT / "parts").glob("*/*/component.toml")))
    assert read_toml(find("GCM188")[0] / "component.toml")["part"]["step"] == "GCM188.step"


def test_fit_scales_a_block_model_and_refuses_others(tmp_path, monkeypatch):
    folder = tmp_path / "ERJ-2RKF"
    shutil.copytree(find("ERJ-2RKF")[0], folder)
    monkeypatch.setattr(step, "find", lambda v: (folder, None))
    file = folder / "ERJ-2RKF.step"
    raw = file.read_bytes()
    toml = folder / "component.toml"
    toml.write_text(toml.read_text().replace("typ        = 0.35", "typ        = 0.70"))
    was, now = step.fit("ERJ-2RKF")
    assert (round(was, 3), now) == (0.35, 0.70)
    assert file.read_bytes().count(b"\r\n") == raw.count(b"\r\n")
    assert step.bbox(step.Step(file.read_text()).points())[1][2] == pytest.approx(0.70, abs=1e-4)
    file.write_text(file.read_text() + "#9999=CYLINDRICAL_SURFACE('',#1,1.0);")
    with pytest.raises(ValueError, match="flat faces"):
        step.fit("ERJ-2RKF")


def test_draw_makes_closed_solids_at_the_datasheet_size_and_never_replaces_another_file(tmp_path, monkeypatch):
    value = "CKG57NX7R2A106M500JJ"
    folder = tmp_path / value
    shutil.copytree(find(value)[0], folder)
    monkeypatch.setattr(step, "find", lambda v: (folder, None))
    file = folder / f"{value}.step"
    committed = file.read_text()
    assert step.draw(value) == (file, (6.0, 5.0, 5.5))
    text = file.read_text()
    assert text == committed  # the library holds exactly what the script draws
    (x0, y0, z0), (x1, y1, z1) = step.bbox(step.Step(text).points())
    assert (x1 - x0, y1 - y0, z0, z1) == pytest.approx((6.0, 5.0, 0.0, 5.5), abs=1e-6)
    assert text.count("MANIFOLD_SOLID_BREP") == 8
    curves = step.re.findall(r"#(\d+)=EDGE_CURVE", text)
    used = step.re.findall(r"ORIENTED_EDGE\('',\*,\*,#(\d+),\.([TF])\.\)", text)
    assert sorted(used) == sorted((c, way) for c in curves for way in "TF")  # each edge once each way: no gap, no flipped face
    file.write_text("ISO-10303-21; a maker's model")
    with pytest.raises(ValueError, match="not a model this script drew"):
        step.draw(value)
    toml = folder / "component.toml"
    toml.write_text(toml.read_text().replace('draw = "stacked_frame"', 'draw = "box"'))
    with pytest.raises(ValueError, match="name one of .*stacked_frame"):
        step.draw(value)


DRAWN = [d.name for d in part_dirs() if "draw" in (read_toml(d / "component.toml").get("model") or {})]


@pytest.mark.parametrize("value", DRAWN)
def test_every_drawn_model_is_what_the_script_draws_and_closed(tmp_path, monkeypatch, value):
    folder = tmp_path / value
    shutil.copytree(find(value)[0], folder)
    monkeypatch.setattr(step, "find", lambda v: (folder, None))
    file = folder / f"{value}.step"
    committed = file.read_text()
    step.draw(value)
    text = file.read_text()
    assert text == committed
    curves = step.re.findall(r"#(\d+)=EDGE_CURVE", text)
    used = step.re.findall(r"ORIENTED_EDGE\('',\*,\*,#(\d+),\.([TF])\.\)", text)
    assert sorted(used) == sorted((c, way) for c in curves for way in "TF")


@pytest.mark.parametrize("value", DRAWN)
def test_no_drawn_face_crosses_itself(value):
    """A corner list in the wrong order still gives closed edges, but the face folds over itself."""
    e = step.Step((find(value)[0] / f"{value}.step").read_text()).e
    refs = step._refs
    at = {i: tuple(map(float, step.re.findall(step.NUM, b.split(",", 1)[1]))) for i, b in e.items() if b.startswith("CARTESIAN_POINT")}
    vertex = {i: at[refs(b)[0]] for i, b in e.items() if b.startswith("VERTEX_POINT")}

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    for i, b in e.items():
        if not b.startswith("EDGE_LOOP"):
            continue
        ring = []
        for j in refs(b):
            ends = [vertex[v] for v in refs(e[refs(e[j])[0]])[:2]]
            ring.append(ends[0] if ".T." in e[j] else ends[1])
        area = [sum(p[(k + 1) % 3] * q[(k + 2) % 3] - q[(k + 1) % 3] * p[(k + 2) % 3] for p, q in zip(ring, ring[1:] + ring[:1])) for k in range(3)]
        k = max(range(3), key=lambda k: abs(area[k]))
        flat = [(p[(k + 1) % 3], p[(k + 2) % 3]) for p in ring]
        edges = list(zip(flat, flat[1:] + flat[:1]))
        for m, (p, q) in enumerate(edges):
            for r, s in edges[m + 1:]:
                assert not (cross(p, q, r) * cross(p, q, s) < -1e-12 and cross(r, s, p) * cross(r, s, q) < -1e-12), f"#{i}"


def test_a_chip_led_is_marked_at_its_cathode():
    from eda import step_shapes
    data = read_toml(ROOT / "parts/Wurth/150060RS75000/component.toml")
    dim = step.Dims(data)
    at = lambda s: {"1": [(-0.8 * s, 0, 0.8, 0.8)], "2": [(0.8 * s, 0, 0.8, 0.8)]}  # noqa: E731
    one, other = (step_shapes.chip_led("X", dim, at(s)) for s in (1, -1))
    assert "cathode mark" in one and one != other


def test_powerpole_housings_lie_toward_the_mounting_holes_and_the_legs_reach_the_printed_depth():
    from eda import step_shapes
    data = read_toml(ROOT / "parts/AndersonPower/ASMPR45-1X2-RK/component.toml")
    pads = {"1": [(0, 0, 1, 1)], "2": [(-7.9, 0, 1, 1)], "MP": [(-11.34, -18.24, 1, 1), (3.44, -18.24, 1, 1)]}
    text = step_shapes.powerpole_right_angle("X", step.Dims(data), pads)
    points = [tuple(map(float, m)) for m in re.findall(r"CARTESIAN_POINT\('[^']*',\((-?[\d.E+-]+),(-?[\d.E+-]+),(-?[\d.E+-]+)\)\)", text)]
    assert (min(p[1] for p in points), min(p[2] for p in points), max(p[2] for p in points)) == (-28.1, -5.7, 7.9)


def test_a_dsub_is_a_plug_or_a_socket_by_the_side_of_pin_1():
    from eda import step_shapes
    texts = []
    for value in ("182-009-113R531", "182-009-213R531"):
        folder = ROOT / "parts/NorComp" / value
        text = step.draw_text(folder, read_toml(folder / "component.toml"))
        lo, hi = step.bbox(step.Step(text).points())
        assert (round(lo[2], 3), round(hi[2], 3)) == (-3.18, 12.55)   # pin_below, height
        texts.append(text)
    assert "insulator face" not in texts[0] and "insulator face" in texts[1]
    assert step_shapes.pick("connector_dsub", "182 series, 9 positions, right angle through-hole") == "dsub_right_angle"


def test_a_bent_strip_keeps_its_outside_sizes_and_has_round_corners():
    from eda import step_shapes
    line = [(0, 0.6), (0.5, 0.6), (0.5, 0.1), (1.0, 0.1)]     # a gull wing lead, 0.2 thick
    ring, square = (step_shapes.bent(line, 0.2, r) for r in (0.25, 0.05))
    for path in (ring, square):
        assert [round(f(p[k] for p in path), 6) for k in (0, 1) for f in (min, max)] == [0, 1, 0, 0.7]
    assert sorted((round(x, 6), round(y, 6)) for x, y in square) == [(0, 0.5), (0, 0.7), (0.4, 0), (0.4, 0.5), (0.6, 0.2), (0.6, 0.7), (1, 0), (1, 0.2)]
    assert len(ring) == 2 * (2 + 2 * step_shapes.BEND_STEPS + 1) and (0.6, 0.7) not in ring   # the two bends share a point
    area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))) / 2
    assert 0.24 < area < 0.26                                # length of the bent centre line, 1.285, times 0.2


@pytest.mark.parametrize("value", ["LTC4364MS", "STM32H723ZET6", "INA229AIDGS", "INA241DGK", "INA821IDGK", "TPS48000QDGXQ1", "LM5164", "LM5163-Q1", "THVD1452D", "TCAN3404DQ1", "XTR111AIDGQ"])
def test_bent_leads_keep_the_datasheet_sizes(value, monkeypatch):
    """Every lead of a drawn package, measured on its outline: span, foot at the 0.25 mm gage plane, thickness, width, seating."""
    from eda import step_shapes
    folder, leads = find(value)[0], []
    data = read_toml(folder / "component.toml")
    solid = step_shapes.Writer.solid
    monkeypatch.setattr(step_shapes.Writer, "solid", lambda w, name, lo, hi, *a, **k: (leads.append((lo, hi)) if name.startswith("lead ") else None,
                                                                                      solid(w, name, lo, hi, *a, **k))[1])
    _, top = step.bbox(step.Step(step.draw_text(folder, data)).points())
    dim, rows = step.Dims(data), data["param"]

    def inside(key, got):
        row = rows[data.get("model", {}).get(key, key)]
        typ = row.get("typ")
        assert row.get("min", typ if typ is not None else 0) - 1e-6 <= got <= row.get("max", typ if typ is not None else 99) + 1e-6, (key, got)

    from eda.extract import outline
    pads = outline.pads_of(folder, data)
    assert len(leads) == len(data["pin"]) - bool(step_shapes.thermal_pad(pads)) and top[2] == pytest.approx(dim("height"))
    t = dim("lead_t") if dim.has("lead_t") else 0.15
    for lo, hi in leads:
        axis = 0 if lo[0][1] == lo[1][1] and lo[0][1] != hi[0][1] else 1   # the way the lead points
        path = [(abs(p[axis]), p[2]) for p in lo]
        reach = max(u for u, _ in path)
        inside("lead_w", abs(hi[0][1 - axis] - lo[0][1 - axis]))
        inside("span_l" if axis == 1 and dim.has("span_l") else "lead_span", 2 * reach)
        assert min(z for _, z in path) == pytest.approx(0, abs=1e-6)
        assert max(z for u, z in path if u == reach) == pytest.approx(t, abs=1e-6)
        cross = [a[0] + (b[0] - a[0]) * (0.25 - a[1]) / (b[1] - a[1]) for a, b in zip(path, path[1:] + path[:1]) if (a[1] - 0.25) * (b[1] - 0.25) < 0]
        inside("foot_l", reach - min(cross))


def test_usb_c_shell_stands_on_its_stakes_and_shows_its_tongue():
    folder = find("USB4105-GF-A")[0]
    text = step.draw_text(folder, read_toml(folder / "component.toml"))
    lo, hi = step.bbox(step.Step(text).points())
    assert (lo[2], hi[2]) == pytest.approx((-0.95, 3.31)) and hi[0] - lo[0] == pytest.approx(8.94)
    assert hi[1] - lo[1] == pytest.approx(7.35 + 0.38) and text.count("'contact'") >= 24 and text.count("'tail ") >= 12


def test_banana_socket_opens_away_from_its_pin():
    folder = find("S16N-PC")[0]
    lo, hi = step.bbox(step.Step(step.draw_text(folder, read_toml(folder / "component.toml"))).points())
    assert lo[0] == pytest.approx(-13.5 - 14.35) and hi[0] == pytest.approx(19 - 13.5) and (lo[2], hi[2]) == pytest.approx((-3.6, 0.8 + 11.5))


def test_a_wider_no_lead_terminal_has_its_own_width():
    folder = find("TPD4E05U06DQA")[0]
    text = step.draw_text(folder, read_toml(folder / "component.toml"))
    assert "lead 3" in text and re.search(r"0\.2\b", text)


def test_a_push_button_has_four_leads_and_its_button_on_top():
    folder = find("PTS810SJK250SMTRLFS")[0]
    text = step.draw_text(folder, read_toml(folder / "component.toml"))
    lo, hi = step.bbox(step.Step(text).points())
    assert (hi[0] - lo[0], hi[1] - lo[1], hi[2]) == pytest.approx((4.6, 3.2, 2.5)) and lo[2] == 0
