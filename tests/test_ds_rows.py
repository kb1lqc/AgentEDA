"""eda.extract.ds_rows: column-position parsing, row matching with a mocked model, the join. No PDF or model needed."""
import json

import pytest

from eda import local
from eda.extract import ds_rows as X

# `pdftotext -layout` lines in the shape TI prints them: merged symbols, wrapped cells, max-only and typ-only rows
TABLE = """
6.5 Electrical Characteristics
4.8 V ≤ VGVDD ≤ 20 V (unless otherwise noted)
                      PARAMETER                                       TEST CONDITIONS                     MIN       TYP       MAX     UNIT
 POWER SUPPLIES (GVDD, BSTx)
                  GVDD standby mode current                 INHx = INLX = 0; VBSTx = VGVDD                400       800       1500     µA
 IGVDD                                                     INHx = INLX = Switching @20kHz; VBSTx
                  GVDD active mode current                                                                400       825       1500     µA
                                                           = VGVDD; NO FETs connected
 LOGIC-LEVEL INPUTS (INHx, INLx, MODE)
 VIL              Input logic low voltage                  INLx, INHx pins                                                      0.8    V
 VHYS             Input hysteresis                         INLx, INHx pins                                 40       100        260     mV
                                                           VPIN (Pin Voltage) = 0 V; INLx in non-
 IIL_INLx         INLx Input logic low current                                                              -1        0          1     µA
                                                           inverting mode
                  Low-side gate drive high level voltage IGHx = 100 mA; VGVDD = 12V; No FETs
 VGLx_HI                                                                                                   0.3       0.6        1.2    V
                  (VGVDD - VGHx)                         connected
 tPD_match        Matching delay                                                                           -30         ±4          30      ns
 BOOTSTRAP
                                                           IBOOT = 100 µA                                 0.45         0.7        0.85      V
 VBOOTD           Bootstrap diode forward voltage
                                                           IBOOT = 100 mA                                     2        2.3         3.1      V
                  Gate Driver Supply undervoltage          Supply rising                                  4.45         4.6         4.7      V
 VGVDDUV
                  lockout (GVDDUV)                         Supply falling                                   4.2       4.35         4.4      V
 VBSTUV_HYS       Bootstrap UV hysteresis                  Rising to falling threshold                                 200                 mV

Copyright © 2025 Texas Instruments Incorporated                                                             Submit Document Feedback         7
 VNOT             After the table                          x                                                1          2          3    V
"""
HEAD = "     PARAMETER           TEST CONDITIONS       MIN     TYP     MAX   UNIT\n"


@pytest.fixture(scope="module")
def rows():
    got, problems = X.parse(TABLE)
    assert [p for p in problems if "cut by position" not in p] == []
    return got


def row(rows, sym, n=0):
    return [r for r in rows if r["symbol"] == sym][n]


def nums(r):
    return r["min"], r["typ"], r["max"], r["unit"]


def test_rows_are_frozen_and_numbered(rows):
    assert [r["row_id"] for r in rows] == list(range(1, 13))
    assert all(tuple(r) == ("row_id", "raw_label", "symbol", "conditions", "min", "typ", "max", "unit") for r in rows)
    with pytest.raises(TypeError):
        rows[0]["min"] = "1"


def test_single_value_rows_keep_their_column(rows):
    assert nums(row(rows, "VIL")) == (None, None, "0.8", "V")
    assert nums(row(rows, "VBSTUV_HYS")) == (None, "200", None, "mV")


def test_full_rows_and_printed_text(rows):
    assert nums(row(rows, "VHYS")) == ("40", "100", "260", "mV")
    assert nums(row(rows, "tPD_match")) == ("-30", "±4", "30", "ns")


def test_wrapped_conditions_join_their_own_row(rows):
    assert row(rows, "IIL_INLx")["conditions"] == "VPIN (Pin Voltage) = 0 V; INLx in non-inverting mode"
    assert row(rows, "IGVDD", 0)["conditions"] == "INHx = INLX = 0; VBSTx = VGVDD"
    assert row(rows, "IGVDD", 1)["conditions"] == "INHx = INLX = Switching @20kHz; VBSTx = VGVDD; NO FETs connected"


def test_label_one_space_from_conditions_is_cut_and_reported(rows):
    r = row(rows, "VGLx_HI")
    assert r["raw_label"] == "Low-side gate drive high level voltage (VGVDD - VGHx)"
    assert r["conditions"] == "IGHx = 100 mA; VGVDD = 12V; No FETs connected"
    assert any(f"row {r['row_id']} | label and conditions cut by position" in p for p in X.parse(TABLE)[1])


def test_merged_symbol_and_label_cover_both_rows(rows):
    assert [(r["raw_label"], r["conditions"], r["min"]) for r in rows if r["symbol"] == "VBOOTD"] == [
        ("Bootstrap diode forward voltage", "IBOOT = 100 µA", "0.45"),
        ("Bootstrap diode forward voltage", "IBOOT = 100 mA", "2")]
    assert {r["raw_label"] for r in rows if r["symbol"] == "VGVDDUV"} == {
        "Gate Driver Supply undervoltage lockout (GVDDUV)"}


def test_symbol_merged_over_four_rows():
    text = HEAD + """                         DT open                1       2       3    ns
                         DT low                 4       5       6    ns
 tDEAD   Dead time
                         DT 40k                 7       8       9    ns
                         DT 400k               10      11      12    ns
 tPW     Pulse width     none                   1       2       3    ns
"""
    got, _ = X.parse(text)
    assert [r["symbol"] for r in got] == ["tDEAD"] * 4 + ["tPW"]
    assert [r["raw_label"] for r in got] == ["Dead time"] * 4 + ["Pulse width"]


def test_one_word_section_title_is_not_a_symbol():
    row = " {:<7} Some name       at 1 V                 1       2       3    V\n"
    got, _ = X.parse(HEAD + row.format("VA") + " OUTPUT\n" + row.format("") + row.format("VB"))
    assert [r["symbol"] for r in got] == ["VA", "", "VB"]


def test_no_typ_column_and_text_limits():
    text = """                                                        MIN             MAX      UNIT
    Logic pin voltage           INHx, INLx              -0.3      VGVDD+0.3          V
    Gate pin voltage            GHx                      -22               55         V
    Slew rate on SHx pin        SHx                                         2         V/ns
"""
    got, problems = X.parse(text)
    assert [nums(r) for r in got] == [("-0.3", None, "VGVDD+0.3", "V"), ("-22", None, "55", "V"), (None, None, "2", "V/ns")]
    assert {r["symbol"] for r in got} == {""} and problems == []


def test_uncertain_lines_are_left_out_not_guessed():
    text = HEAD + """ VA   First one           at 1 V                 1       2       3   V
 VB   Second one          at 2 V                     15             V
 VC   No unit             at 3 V                 4       5       6
"""
    got, problems = X.parse(text)
    assert [r["symbol"] for r in got] == ["VA"]
    assert [p.split(" | ")[1] for p in problems] == ["cell '15' sits between MIN and TYP", "no unit on the value line"]


@pytest.mark.parametrize("text", ["", "  ", None, "blank", "BLANK", "-", "–", "—"])
def test_empty_cells_are_none(text):
    assert X.cell(text) is None


def test_zero_and_signs_are_values():
    assert [X.cell(t) for t in ("0", "-1", "±4", " 0.8 ")] == ["0", "-1", "±4", "0.8"]


# ---- stages 2 and 3 ----

TARGETS = [{"target_id": 1, "label": "logic low threshold", "symbol": "VIL", "unit": "V"},
           {"target_id": 2, "label": "logic high threshold", "symbol": "VIH", "unit": "V"},
           {"target_id": 3, "label": "bootstrap UVLO hysteresis", "symbol": "V_BSTUV_HYS", "unit": "mV"}]


def run(monkeypatch, rows, reply):
    """(joined results, the mocked call's arguments) with the model answering `reply`."""
    seen = {}

    def chat(user, **kw):
        seen.update(kw, user=user)
        return (reply if isinstance(reply, str) else json.dumps(reply)), {}
    monkeypatch.setattr(local, "chat", chat)
    return X.join_rows(rows, TARGETS, X.match(rows, TARGETS)), seen


def test_exact_match_null_control_and_join(monkeypatch, rows):
    vil, hys = row(rows, "VIL"), row(rows, "VBSTUV_HYS")
    got, _ = run(monkeypatch, rows, [{"target_id": 1, "row_id": vil["row_id"]}, {"target_id": 2, "row_id": None},
                                     {"target_id": 3, "row_id": hys["row_id"]}])
    assert got[0] == {"target_id": 1, "status": "found", "symbol_match": True, "unit_match": True, **vil}
    assert got[1] == {"target_id": 2, "status": "not_found"}
    assert nums(got[2]) == (None, "200", None, "mV") and got[2]["symbol_match"]


def test_request_holds_no_values(monkeypatch, rows):
    _, seen = run(monkeypatch, rows, [])
    assert seen["temperature"] == 0.0 and seen["schema"] == X.SCHEMA
    sent = [json.loads(ln) for ln in seen["user"].splitlines() if ln.startswith("{")]
    assert len(sent) == len(rows) + len(TARGETS)
    assert all(set(d) == set(X.META) for d in sent[:len(rows)])
    assert not {"min", "typ", "max"} & set(X.META)


def test_string_ids_are_accepted(monkeypatch, rows):
    n = row(rows, "VIL")["row_id"]
    got, _ = run(monkeypatch, rows, [{"target_id": "1", "row_id": str(n)}])
    assert got[0]["status"] == "found" and got[0]["row_id"] == n


@pytest.mark.parametrize("bad", [999, 0, -1, "abc", "", True, 1.5, [1], {"a": 1}, "null"])
def test_invalid_row_id_is_not_found(monkeypatch, rows, bad):
    got, _ = run(monkeypatch, rows, [{"target_id": 1, "row_id": bad}])
    assert got == [{"target_id": i, "status": "not_found"} for i in (1, 2, 3)]


def test_missing_keys_and_conflicting_answers_are_not_found(monkeypatch, rows):
    got, _ = run(monkeypatch, rows, [{"target_id": 1}, "junk", {"row_id": 1}, {"target_id": 3, "row_id": 1},
                                     {"target_id": 3, "row_id": 2}])
    assert {g["status"] for g in got} == {"not_found"}


def test_wrong_symbol_or_unit_is_flagged(monkeypatch, rows):
    got, _ = run(monkeypatch, rows, [{"target_id": 2, "row_id": row(rows, "VHYS")["row_id"]}])
    assert (got[1]["symbol_match"], got[1]["unit_match"]) == (False, False)


def test_also_lists_rows_with_the_same_symbol_and_unit(monkeypatch, rows):
    rising, falling = [r["row_id"] for r in rows if r["symbol"] == "VGVDDUV"]
    got, seen = run(monkeypatch, rows, [{"target_id": 1, "row_id": rising}, {"target_id": 2, "row_id": falling},
                                        {"target_id": 3, "row_id": row(rows, "VBSTUV_HYS")["row_id"]}])
    assert (got[0]["row_id"], got[0]["also"]) == (rising, [falling])
    assert (got[1]["row_id"], got[1]["also"]) == (falling, [rising])
    assert "also" not in got[2]  # no other row has its symbol and unit
    assert "also" not in seen["user"] + json.dumps(seen["schema"])  # the script's work, never the model's


def test_also_needs_both_symbol_and_unit():
    rows = [{"row_id": i, "symbol": s, "unit": u} for i, (s, u) in enumerate(
        [("IQ", "µA"), ("IQ", "mA"), ("I_Q", "μA"), ("IB", "µA")], 1)]
    got = X.join_rows(rows, [{"target_id": 1}, {"target_id": 2}], {1: 1, 2: 2})
    assert got[0]["also"] == [3] and "also" not in got[1]


def test_reply_that_is_not_json_raises(monkeypatch, rows):
    for reply in ("I cannot do that", '[{"target_id": 1, "row_id": 2}, {"tar]'):
        with pytest.raises(ValueError, match="not a JSON array"):
            run(monkeypatch, rows, reply)


def test_units_keep_case_but_not_code_point():
    assert X.same_unit("µA", "μA") and X.same_unit("k\u2126", "kΩ") and not X.same_unit("mV", "MV")


def test_main_writes_out_but_never_under_parts(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(X, "page_text", lambda pdf, a, b: TABLE)
    out = tmp_path / "r.json"
    assert X.main(["rows", "x.pdf", "--pages", "7-8", "--out", str(out)]) == 0
    assert len(json.loads(out.read_text())) == 12
    inside = X.ROOT / "parts" / "ds_rows_test.json"
    assert X.main(["rows", "x.pdf", "--pages", "7", "--out", str(inside)]) == 1 and not inside.exists()
    assert "inside parts/" in capsys.readouterr().err


def test_main_fails_on_bad_targets_and_no_table(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(X, "page_text", lambda pdf, a, b: "no table here")
    assert X.main(["rows", "x.pdf", "--pages", "1"]) == 1
    t = tmp_path / "t.json"
    t.write_text(json.dumps([TARGETS[0], TARGETS[0]]))
    assert X.main(["match", "x.pdf", "--pages", "1", "--targets", str(t)]) == 1
    err = capsys.readouterr().err
    assert "no MIN/TYP/MAX table row" in err and "own whole-number target_id" in err
