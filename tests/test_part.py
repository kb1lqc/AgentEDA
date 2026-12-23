"""Loader, review marks and series part numbers."""

import shutil

import pytest

from eda.part import ROOT, load, mark_state, read_toml, review_rows, row_hash, set_mark
from eda.series import decode

INA = ROOT / "parts" / "TexasInstruments" / "INA229AIDGS"


def test_row_hash_unchanged_from_stamp_ledger():
    # AgentEDA-Parts review/TexasInstruments/INA229AIDGS/review.toml [row.vs_abs] hash
    row = read_toml(INA / "component.toml")["param"]["vs_abs"]
    assert row_hash(row) == "c121af98dcd38bd3391ab4a8305d8a9999bdf471908674f466e1283a7241a70e"
    assert row_hash({**row, "reviewed": "x 2026-01-01 000000000000"}) == row_hash(row)


def test_mark_states():
    assert mark_state("kb1lqc 2026-11-20 0123456789ab", "0123456789ab" + "0" * 52) == "reviewed"
    assert mark_state("kb1lqc 2026-11-20 0123456789ab", "f" * 64) == "stale"
    assert mark_state(None, "f" * 64) == "unreviewed"
    assert mark_state("garbage", "f" * 64) == "unreviewed"


def test_migrated_marks_are_current():
    rows = review_rows(INA)
    assert rows["pins"]["state"] == "reviewed"
    # every mark the part carries is current (none stale); more get added as the engineer reviews
    assert sum(r["state"] == "reviewed" for r in rows.values()) >= 39
    # the footprint's mark went stale on 2026-12-23, when its 3D model was turned flat (the engineer's decision): until it
    # is reviewed again it may be stale, nothing else may
    assert {k for k, r in rows.items() if r["state"] == "stale"} <= {"footprint"}


def test_edit_makes_mark_stale_and_set_mark_round_trip(tmp_path):
    d = tmp_path / "INA229AIDGS"
    shutil.copytree(INA, d)
    toml = d / "component.toml"
    toml.write_text(toml.read_text().replace('[param.vs_abs]\n', '[param.vs_abs]\nedited = true\n', 1))
    assert review_rows(d)["vs_abs"]["state"] == "stale"
    h = review_rows(d)["vs_abs"]["hash"][:12]
    set_mark(d, "vs_abs", f"tester 2026-12-07 {h}")
    assert review_rows(d)["vs_abs"]["state"] == "reviewed"
    set_mark(d, "footprint", f"tester 2026-12-07 {review_rows(d)['footprint']['hash'][:12]}")
    assert review_rows(d)["footprint"]["state"] == "reviewed"
    with pytest.raises(KeyError):
        set_mark(d, "no_such_row", "tester 2026-12-07 000000000000")


def test_param_carries_ref_and_review():
    p = load("INA229AIDGS").param("vs_abs")
    assert p.ref == "INA229AIDGS:vs_abs" and p.review in ("reviewed", "unreviewed", "stale")


def test_family_needs_variant():
    with pytest.raises(ValueError, match="family"):
        load("AnalogDevices/LTC4364MS")


@pytest.mark.parametrize("pn, series, value, code", [
    ("ERJ3EKF1002V", "ERJ-3EKF", 10e3, None),
    ("ERJ3EKF49R9V", "ERJ-3EKF", 49.9, None),
    ("WSK2512R0250DEA", "WSK2512", 0.025, "D"),
    ("ERA3AEB1051V", "ERA-3AEB", 1050.0, None),
])
def test_resistor_pn_round_trip(pn, series, value, code):
    d = decode(pn)
    assert (d.series, d.code) == (series, code) and d.value == pytest.approx(value)
    assert load(series).mpn(d.value, d.code) == pn


def test_capacitor_pn_and_select():
    d = decode("GCM188R71H104KA57D")
    assert d.series == "GCM188" and d.row.dielectric == "X7R"
    sel = load("Murata/GCM188").select(100e-9, 50, "X7R")
    assert sel.mpn == "GCM188R71H104KA57D"
    assert sel.part.param("capacitance").ref == "GCM188[GCM188R71H104KA57]:capacitance"


def test_unknown_pn():
    with pytest.raises(ValueError, match="no series"):
        decode("NOTAPART123")


def test_set_marks_writes_all_or_nothing(tmp_path):
    from eda.part import set_marks
    d = tmp_path / "INA229AIDGS"
    shutil.copytree(INA, d)
    rows = review_rows(d)
    before = (d / "component.toml").read_text()
    with pytest.raises(KeyError):
        set_marks(d, {"vs_abs": f"t 2026-12-17 {rows['vs_abs']['hash'][:12]}", "no_such_row": "t 2026-12-17 0"})
    assert (d / "component.toml").read_text() == before
    keys = [k for k, r in rows.items() if r["kind"] == "row" and r["state"] != "reviewed"][:5]
    set_marks(d, {k: f"t 2026-12-17 {rows[k]['hash'][:12]}" for k in keys})
    after = review_rows(d)
    assert all(after[k]["state"] == "reviewed" for k in keys)
    assert all(after[k]["state"] == r["state"] for k, r in rows.items() if k not in keys)


def test_read_toml_sees_an_edit_and_hands_out_copies(tmp_path):
    from eda.part import read_toml
    f = tmp_path / "a.toml"
    f.write_text("[x]\ny = 1\n")
    read_toml(f)["x"]["y"] = 99  # a caller changing its copy
    assert read_toml(f)["x"]["y"] == 1
    f.write_text("[x]\ny = 2\n")
    assert read_toml(f)["x"]["y"] == 2
