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
    assert problems == [] and counts == {"symbols": 4 + len(variants), "footprints": 3, "3d models": 2}
    syms = {s[1]: s for s in kicad.read(lib / "out" / "AgentEDA.kicad_sym") if isinstance(s, list) and s[0] == "symbol"}
    assert set(syms) == {"ERJ-3EKF", "ERJ3EKF1002V", "INA229AIDGS", "LTC4364MS", *variants}
    assert all(syms[v][2] == ["extends", "LTC4364MS"] for v in variants)
    props = {p[1]: p[2] for p in syms["ERJ3EKF1002V"] if isinstance(p, list) and p[0] == "property"}
    assert syms["ERJ3EKF1002V"][2] == ["extends", "ERJ-3EKF"]
    assert props["MPN"] == "ERJ3EKF1002V" and props["Value"] == "10 kohm"
    assert props["Footprint"] == "AgentEDA:ERJ-3EKF" and props["Role"] == ""
    assert {"Manufacturer", "Datasheet", "PartRev", "Lifecycle"} <= set(props)
    assert "Manufacturer_Part_Number" not in props
    ina = {p[1]: p[2] for p in syms["INA229AIDGS"] if isinstance(p, list) and p[0] == "property"}
    assert ina["MPN"] == "INA229AIDGSR" and ina["Datasheet"].startswith("https://")
    fp = (lib / "out" / "AgentEDA.pretty" / "INA229AIDGS.kicad_mod").read_text()
    assert '(model "${AGENTEDA_KICAD}/AgentEDA.3dshapes/INA229AIDGS.step"' in fp
    assert "${AGENTEDA_KICAD}/AgentEDA.kicad_sym" in (lib / "out" / "sym-lib-table").read_text()
    first = _tree(lib / "out")
    kicad.build(lib / "out", lib)
    assert _tree(lib / "out") == first


def test_build_fails_on_pin_mismatch_and_writes_nothing(lib):
    toml = lib / "parts" / "TexasInstruments" / "INA229AIDGS" / "component.toml"
    toml.write_text(toml.read_text().replace('number   = "10"', 'number   = "11"', 1))
    problems, _ = kicad.build(lib / "out", lib)
    assert any("INA229AIDGS" in p and "11" in p for p in problems)
    assert not (lib / "out").exists()
