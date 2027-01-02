"""eda.outline: the part's own terminals and outline over its footprint, from its drawn 3D model."""
import tomllib
from pathlib import Path

from eda import kicad, outline, review

ROOT = Path(__file__).resolve().parents[1]


def load(mfr, value):
    d = ROOT / "parts" / mfr / value
    return d, tomllib.loads((d / "component.toml").read_text())


def test_every_terminal_of_a_gullwing_stands_on_its_pad():
    d, data = \
        next(load(p.parent.parent.name, p.parent.name) for p in ROOT.glob("parts/*/LTC4364MS/component.toml"))
    pads = kicad.pads(d / data["part"]["kicad_footprint"])
    ov = outline.overlay(d, data)
    feet = [b[:4] for k, *b in ov if k == "nominal"]
    assert len(feet) == len(pads) == 16 and sum(k == "reach" for k, *_ in ov) == 16 and [k for k, *_ in ov][-1] == "body"
    for x, y, w, h in feet:
        assert any(abs(x - px) < pw / 2 and abs(y - py) < ph / 2 for _, px, py, pw, ph in pads), (x, y)


def test_every_drawn_model_gives_an_overlay():
    """Each [model] draw shape runs with the corner-keeping writer, at the nominal rows and at every row's max."""
    shapes = {}
    for f in sorted(ROOT.glob("parts/*/*/component.toml")):
        data = tomllib.loads(f.read_text())
        s = (data.get("model") or {}).get("draw")
        if s and s not in shapes:
            shapes[s] = outline.overlay(f.parent, data)
    assert shapes and all({"nominal", "reach", "body"} <= {k for k, *_ in ov} for ov in shapes.values()), \
        [s for s, ov in shapes.items() if not ov]


def test_the_envelope_stacks_every_row_of_an_smb_lead():
    """SMBJ43A: furthest reach = heel at G min with E max, toe at G max, width A max; always = heel at G max with E min, toe at
    G min, width A min (DS p.5 rows)."""
    d, data = load("Littelfuse", "SMBJ43A")
    box = {k: (round(x - w / 2, 3), round(x + w / 2, 3), round(h / 2, 3)) for k, x, y, w, h, *_ in outline.overlay(d, data) if x > 0}
    assert box["nominal"] == (1.56, 2.7, 1.032)
    assert box["reach"] == (1.085, 2.795, 1.1)
    assert box["always"] == (2.035, 2.605, 0.965)
    fp = d / data["part"]["kicad_footprint"]
    assert review.part_overlay(d, data, fp) == outline.overlay(d, data)


def test_a_gullwing_foot_is_cut_at_the_gage_plane():
    """TPS48000 (DGX0019A, p.35): the foot is measured at the 0.25 mm gage plane, so the drawn foot is about foot_l long (0.4 to 0.7,
    nominal 0.55) and stops short of the shoulder: at every row's worst case it stays on the pad."""
    d, data = next(load(p.parent.parent.name, p.parent.name) for p in ROOT.glob("parts/*/TPS48000QDGXQ1/component.toml"))
    pad = next(q for q in kicad.pads(d / data["part"]["kicad_footprint"]) if q[0] == "1")
    box = {k: (x - w / 2, x + w / 2) for k, x, y, w, h, *_ in outline.overlay(d, data) if abs(y - pad[2]) < 0.2 and x < 0}
    assert 0.5 < box["nominal"][1] - box["nominal"][0] < 0.6
    assert pad[1] - pad[3] / 2 < box["reach"][0] and box["reach"][1] < pad[1] + pad[3] / 2


def test_a_slotted_terminal_is_drawn_as_its_prongs():
    """WSK2512 (DS p.2, every row +/-0.254): each end's metal is a force prong and a sense finger parted by a slot of width B, joined
    inside it; each prong gets its own envelope. The force prong's slot edge is at W/2 - A - B: W max, A min and B min move it
    0.127 + 0.254 + 0.254 toward the slot."""
    d, data = load("Vishay", "WSK2512")
    ov = [o for o in outline.overlay(d, data) if o[1] < 0]
    whole = [o for o in ov if o[0] == "nominal"]
    assert len(whole) == 1 and len(whole[0][5]) == 8                     # one slotted end, drawn as its own outline
    assert round(max(y for x, y in whole[0][5] if y < 0.5), 6) == 0.32              # the force prong's slot edge, W/2 - A - B nominal
    boxes = [(k, round(x - w / 2, 3), round(x + w / 2, 3), round(y - h / 2, 3), round(y + h / 2, 3)) for k, x, y, w, h, *_ in ov]
    assert ("reach", -3.302, -2.47, -1.717, 0.955) in boxes
