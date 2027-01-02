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
    feet = [b for k, *b in ov if k == "nominal"]
    assert len(feet) == len(pads) == 16 and sum(k == "largest" for k, *_ in ov) == 16 and [k for k, *_ in ov][-1] == "body"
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
    assert shapes and all({"nominal", "largest", "body"} <= {k for k, *_ in ov} for ov in shapes.values()), \
        [s for s, ov in shapes.items() if not ov]


def test_the_max_rows_make_a_larger_body_and_smb_keeps_its_worst_case():
    d, data = next(load(p.parent.parent.name, p.parent.name) for p in ROOT.glob("parts/*/GCM155/component.toml"))
    nom, big = outline.solids(d, data), outline.solids(d, data, "max")
    span = lambda parts: max(p[0] for _, ps in parts for p in ps) - min(p[0] for _, ps in parts for p in ps)  # noqa: E731
    assert span(big) > span(nom)
    d, data = load("Littelfuse", "SMBJ43A")
    fp = d / data["part"]["kicad_footprint"]
    assert review.part_overlay(d, data, fp) == review.smb_overlay(data)
