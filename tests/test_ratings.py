"""eda.ratings: symbol fields from cited rows, with their review state."""

import shutil

import pytest

from eda import kicad, ratings, series
from eda.newpart import write_used
from eda.part import ROOT, review_rows


@pytest.fixture
def lib(tmp_path):
    for m, v in (("Panasonic", "ERJ-3EKF"), ("Murata", "GCM188"), ("Infineon", "ISC750P10LM")):
        shutil.copytree(ROOT / "parts" / m / v, tmp_path / "parts" / m / v)
    write_used({"ERJ3EKF1002V": "Panasonic/ERJ-3EKF", "GCM188R71H104KA57D": "Murata/GCM188"},
               tmp_path / "parts" / "series_used.toml")
    return tmp_path


def test_row_text_prints_the_row_as_the_datasheet_does():
    assert ratings.row_text({"max": 0.1, "unit": "W"}) == "0.1 W"
    assert ratings.row_text({"min": -1, "max": 1, "unit": "%"}) == "±1 %"
    assert ratings.row_text({"min": -55, "max": 155, "unit": "degC"}) == "-55 to 155 °C"
    assert ratings.row_text({"typ": 58, "max": 72, "unit": "nC"}) == "58 nC typ, 72 nC max"
    assert ratings.row_text({"typ": 3.4, "max": 4.0, "unit": "mohm"}, "max") == "4 mΩ"
    assert ratings.row_text({"max": 20, "sym": True, "unit": "V"}) == "±20 V"
    assert ratings.row_text({"text": "Grade 0", "unit": ""}) == "Grade 0"
    assert ratings.row_text({"unit": "V"}) == ""


def test_resistor_orderable_takes_its_tolerance_and_the_parts_rows_with_their_state(lib):
    d = series.decode("ERJ3EKF1002V", lib)
    found = {f: (text, state) for f, text, state, _ in ratings.fields(d.folder, d)}
    states = review_rows(d.folder)
    assert found["Tolerance"] == ("±1 %", states["tol"]["state"])
    assert found["Power"] == ("0.1 W", states["p70"]["state"])
    assert found["Voltage"][0] == "75 V" and found["TCR"][0] == "±100 ppm/°C"
    values = ratings.field_values(ratings.fields(d.folder, d))
    assert values["AEC-Q200"] == "Grade 0"  # no review state in a field: the Lifecycle field carries the part's state
    assert values["Ratings source"].startswith("Tolerance: DS PDF p.3")


def test_fields_keep_the_row_state_for_tools_but_show_only_the_printed_value(lib):
    toml = lib / "parts" / "Panasonic" / "ERJ-3EKF" / "component.toml"
    text = toml.read_text()
    toml.write_text(text.replace('symbol     = "P70"', 'symbol     = "P70 "', 1))
    d = series.decode("ERJ3EKF1002V", lib)
    assert review_rows(d.folder)["p70"]["state"] != "reviewed"
    found = {f: state for f, _, state, _ in ratings.fields(d.folder, d)}
    assert found["Power"] == review_rows(d.folder)["p70"]["state"]
    assert ratings.field_values(ratings.fields(d.folder, d))["Power"] == "0.1 W"


def test_capacitor_orderable_reads_its_catalog_row_unreviewed(lib):
    d = series.decode("GCM188R71H104KA57D", lib)
    found = {f: (text, state) for f, text, state, _ in ratings.fields(d.folder, d)}
    assert found["Capacitance"] == ("0.1μF", "unreviewed") and found["Voltage"] == ("50Vdc", "unreviewed")
    assert found["Dielectric"] == ("X7R", "unreviewed")
    assert found["TC"][0] == "±15 %" and found["Temperature"][0] == "-55 to 125 °C"


def test_check_names_bad_specs(lib):
    toml = lib / "parts" / "Infineon" / "ISC750P10LM" / "component.toml"
    assert ratings.check(toml.parent) == []
    toml.write_text(toml.read_text().replace('Qg = "qg_10v"', 'Qg = "qg"\nBad = "vgs.typ"'))
    assert ratings.check(toml.parent) == ["[ratings] Qg: no row 'qg'", "[ratings] Bad: row 'vgs' prints no typ"]


def test_keywords_give_the_short_forms_people_type():
    assert ratings.keywords(10000, "ohm") == "10k 10kohm 10kΩ"
    assert ratings.keywords(1e-7, "F") == "100n 100nF"
    assert ratings.keywords(100, "ohm") == "100R 100ohm 100Ω"


def test_build_writes_fields_description_and_keywords(lib):
    problems, _ = kicad.build(lib / "out", lib)
    assert problems == []
    syms = {f[1]: f for g in kicad.GROUPS for f in kicad.read(lib / "out" / f"AgentEDA_{g}.kicad_sym")
            if isinstance(f, list) and f[0] == "symbol"}
    r = {p[1]: p[2] for p in syms["ERJ3EKF1002V"] if isinstance(p, list) and p[0] == "property"}
    assert r["Power"] == "0.1 W" and r["Tolerance"] == "±1 %" and r["Description"].startswith("10 kohm: Tolerance ±1 %")
    assert {"10k", "0603", "ERJ3EKF1002V", "±1%", "75V"} <= set(r["ki_keywords"].split())
    c = {p[1]: p[2] for p in syms["GCM188R71H104KA57D"] if isinstance(p, list) and p[0] == "property"}
    assert c["Voltage"] == "50Vdc" and {"100n", "100nF", "0603"} <= set(c["ki_keywords"].split())
    m = {p[1]: p[2] for p in syms["ISC750P10LM"] if isinstance(p, list) and p[0] == "property"}
    assert m["RDS(on)"].startswith("75 mΩ") and m["VDS"].startswith("-100 V")


def test_family_field_reads_the_row_each_variant_carries(tmp_path):
    src = ROOT / "parts" / "Coilcraft" / "XAL6060"
    d = shutil.copytree(src, tmp_path / "XAL6060")
    assert ratings.check(d) == []
    shown = {f: t for f, t, _, _ in ratings.fields(d, variant="XAL6060-682ME")}
    assert shown["Inductance"] == "6.8 µH typ" and shown["DCR"] == "20.8 mΩ" and shown["Tolerance"] == "±20 %"
    assert "Inductance" not in {f for f, _, _, _ in ratings.fields(d)}
    f = d / "variants.toml"
    f.write_text(f.read_text().replace('[variant."XAL6060-333ME".param.l]', '[variant."XAL6060-333ME".param.other]'))
    assert ratings.check(d) == ["[ratings] Inductance: no row 'l'"]


def test_inductor_variant_gets_its_value_as_search_words():
    assert kicad._inductance_words({"param": {"l": {"typ": 6.8, "unit": "uH"}}}).split()[:2] == ["6.8u", "6.8uH"]
    assert kicad._inductance_words({"param": {}}) == ""
