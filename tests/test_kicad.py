"""eda.kicad: reader/writer round trip and the library build."""

import hashlib
import shutil

import pytest

from eda import kicad
from eda.newpart import write_used
from eda.part import ROOT, variants_of


def _tree(d):
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*"))
            if p.is_file()}


@pytest.fixture
def lib(tmp_path):
    for m, v in (("Panasonic", "ERJ-3EKF"), ("TexasInstruments", "INA229AIDGS"), ("AnalogDevices", "LTC4364MS")):
        shutil.copytree(ROOT / "parts" / m / v, tmp_path / "parts" / m / v)
    write_used({"ERJ3EKF1002V": "Panasonic/ERJ-3EKF"}, tmp_path / "parts" / "series_used.toml")
    return tmp_path


def test_round_trip_keeps_every_atom():
    for f in sorted((ROOT / "parts").glob("*/*/*.kicad_sym")):
        n = kicad.parse(f.read_text())
        assert kicad.parse(kicad.dump(n)) == n


def test_build_fields_derived_symbols_and_determinism(lib):
    variants = sorted(variants_of(lib / "parts" / "AnalogDevices" / "LTC4364MS"))
    problems, counts = kicad.build(lib / "out", lib)
    assert problems == [] and counts["libraries"]["ICs"] == 2 + len(variants) and counts["libraries"]["Resistors"] == 1
    assert {k: v for k, v in counts.items() if k not in ("libraries", "no 3d model")} == {
        "symbols": 3 + len(variants), "footprints": 3, "3d models": 3}
    syms = {f[1]: f for g in kicad.GROUPS for f in kicad.read(lib / "out" / f"AgentEDA_{g}.kicad_sym")
            if isinstance(f, list) and f[0] == "symbol"}
    assert set(syms) == {"ERJ3EKF1002V", "INA229AIDGS", "LTC4364MS", *variants}
    assert all(syms[v][2] == ["extends", "LTC4364MS"] for v in variants)
    props = {p[1]: p[2] for p in syms["ERJ3EKF1002V"] if isinstance(p, list) and p[0] == "property"}
    assert not any(c[:1] == ["extends"] for c in syms["ERJ3EKF1002V"] if isinstance(c, list))  # standalone: no series symbol
    assert "ERJ-3EKF" not in syms and "ERJ3EKF1002V_1_1" in [u[1] for u in syms["ERJ3EKF1002V"] if isinstance(u, list) and u[:1] == ["symbol"]]
    assert props["MPN"] == "ERJ3EKF1002V" and props["Value"] == "10 kohm"
    assert props["Footprint"] == "AgentEDA:ERJ-3EKF" and props["Role"] == ""
    assert {"Manufacturer", "Datasheet", "PartRev", "Lifecycle"} <= set(props)
    assert "Manufacturer_Part_Number" not in props
    ina = {p[1]: p[2] for p in syms["INA229AIDGS"] if isinstance(p, list) and p[0] == "property"}
    assert ina["MPN"] == "INA229AIDGSR" and ina["Datasheet"].startswith("https://")
    fp = (lib / "out" / "AgentEDA.pretty" / "INA229AIDGS.kicad_mod").read_text()
    assert '(model "${AGENTEDA_KICAD}/AgentEDA.3dshapes/INA229AIDGS.step"' in fp
    assert "${AGENTEDA_KICAD}/AgentEDA_ICs.kicad_sym" in (lib / "out" / "sym-lib-table").read_text()
    first = _tree(lib / "out")
    kicad.build(lib / "out", lib)
    assert _tree(lib / "out") == first


def test_build_fails_on_pin_mismatch_and_writes_nothing(lib):
    toml = lib / "parts" / "TexasInstruments" / "INA229AIDGS" / "component.toml"
    toml.write_text(toml.read_text().replace('number   = "10"', 'number   = "11"', 1))
    problems, _ = kicad.build(lib / "out", lib)
    assert any("INA229AIDGS" in p and "11" in p for p in problems)
    assert not (lib / "out").exists()


def test_group_of_category():
    cases = {"mosfet": "MOSFETs", "current_sense_resistor": "Resistors", "resistor_thin_film": "Resistors",
             "capacitor_mlcc": "Capacitors", "current_sense_amplifier": "ICs", "microcontroller": "ICs",
             "high_side_driver": "ICs", "surge_stopper": "ICs", "power_inductor": "Inductors",
             "connector_header": "Connectors", "tvs_diode": "Diodes", "led": "Diodes", "misc_crystal": "Misc", "crystal": "Misc", "": "Misc"}
    assert {c: kicad.group_of(c) for c in cases} == cases


def test_every_real_part_lands_in_a_named_group_not_misc():
    from eda.part import part_dirs, read_toml
    cats = {d.name: read_toml(d / "component.toml")["part"].get("category", "") for d in part_dirs(ROOT)}
    assert [n for n, c in cats.items() if kicad.group_of(c) == "Misc" and not c.startswith("misc_")] == []


def test_a_misc_category_stays_in_misc_whatever_word_follows():
    assert kicad.group_of("misc_tactile_switch") == "Misc" and kicad.group_of("load_switch") == "ICs"


def test_a_drawn_3d_model_is_exported_from_the_rows_not_from_the_stored_file(tmp_path):
    folder = tmp_path / "parts/Murata/GCM31C"
    shutil.copytree(ROOT / "parts/Murata/GCM31C", folder)
    write_used({}, tmp_path / "parts" / "series_used.toml")
    want = (folder / "GCM31C.step").read_text()
    (folder / "GCM31C.step").write_text("an older drawing")
    problems, counts = kicad.build(tmp_path / "out", tmp_path)
    assert not problems and counts["no 3d model"] == []
    assert (tmp_path / "out/AgentEDA.3dshapes/GCM31C.step").read_text() == want
    assert "AgentEDA.3dshapes/GCM31C.step" in (tmp_path / "out/AgentEDA.pretty/GCM31C.kicad_mod").read_text()
    toml = folder / "component.toml"
    was = toml.read_text()
    toml.write_text(was.replace("[param.dim_e]", "[param.dim_x]"))
    assert "GCM31C: 3D model cannot be drawn" in " ".join(kicad.build(tmp_path / "out", tmp_path)[0])
    toml.write_text(was.replace('draw = "chip_capacitor"', "").replace('"GCM31C.step"', '"none"'))
    assert kicad.build(tmp_path / "out", tmp_path)[1]["no 3d model"] == ["GCM31C"]
