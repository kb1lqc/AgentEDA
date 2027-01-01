"""eda.trade: needs and choices are found by script, edges come from real runs, and what the analysis does not look at is said to be not judged."""

import json
import shutil

import pytest

from eda import trade

ROOT = trade.ROOT
BUCK = ROOT / "blocks" / "LM65635Buck3V3"


@pytest.fixture(scope="module")
def tables():
    return trade.compute("LM65635Buck3V3", quick=True)


def test_needs_and_choices_are_found_in_the_basis():
    assert {a["key"]: a["side"] for a in trade.needs(BUCK)} == {"vin_lo_v": "below", "vin_hi_v": "above", "iout_max_a": "above", "istep_max_a": "above", "ta_max_c": "above"}
    assert {c["key"] for c in trade.choices(BUCK)} == {"n_cin", "n_cinhf", "n_cout"}
    assert all(a["name"] != a["key"] for a in trade.needs(BUCK) + trade.assumed(BUCK))


def test_an_edge_passes_and_a_step_past_it_fails(tables):
    for a, e in zip(tables["axes"], tables["cases"][0]["edges"]):
        if e["factor"]:
            past = e["factor"] * (0.98 if a["side"] == "below" else 1.02)
            at = [trade.breakpoints.failed(trade.breakpoints.margins(BUCK, {a["key"]: repr(a["value"] * k)})) for k in (e["factor"], past)]
            assert not at[0] and set(e["fails"]) & set(at[1])


def test_an_edge_on_a_round_limit_is_that_number(tables):
    """3.5 A passes with no margin: the search must say 3.5 A, not stop just short of it."""
    at = {a["key"]: e for a, e in zip(tables["axes"], tables["cases"][0]["edges"])}
    assert at["iout_max_a"]["value"] == 3.5 and at["iout_max_a"]["fails"] == ["IOUT"]
    assert [trade._roundest(*p) for p in ((3.497, 3.502), (0.0751, 0.0748), (9.9, 10.2), (43.02, 43.11))] == [3.5, 0.075, 10.0, 43.1]


def test_a_row_that_does_not_read_the_count_is_named(tables):
    """CIN-EFF looks at one side of the regulator: one input capacitor less must not read as "nothing"."""
    for c in tables["cases"]:
        if {"n_cin", "n_cinhf"} & set(c["change"]):
            assert "CIN-EFF" in c["blind"]
        if "n_cout" in c["change"]:
            assert c["blind"] == []
    lines = [x for x in trade.markdown(tables).splitlines() if "input capacitors" in x]
    assert len(lines) == 4 and all("not judged by" in x and "nothing" not in x for x in lines)


def test_a_missing_part_gives_up_what_it_paid_for(tables):
    by = {json.dumps(c["change"]): c for c in tables["cases"]}
    assert by['{"n_cout": 4}']["fails"] == by['{"n_cout": 4}']["spare"] == ["COUT-EFF"]
    assert "VOUT-STEP-CORE" in by['{"n_cout": 3}']["fails"]
    assert "does not meet the requirements" in trade.markdown(tables)


def test_a_count_no_result_depends_on_is_not_judged(tmp_path):
    """Silence of the analysis must not read as "this part is free"."""
    d = tmp_path / "blocks" / "LM65635Buck3V3"
    shutil.copytree(BUCK, d)
    (tmp_path / "parts").symlink_to(ROOT / "parts")
    f = d / "topology.toml"
    f.write_text(f.read_text().replace("[design]\n", "[design]\nn_spare = 2\n", 1))
    (d / "trade.toml").write_text("")
    t = trade.compute("LM65635Buck3V3", quick=True, root=tmp_path)
    spare = [c for c in t["cases"] if "n_spare" in c["change"]]
    assert spare and not any(c["judged"] for c in spare)
    assert "not judged" in trade.markdown(t)


def test_the_page_holds_its_data_and_nothing_can_close_the_script(monkeypatch, tables):
    monkeypatch.setattr(trade, "GRID", 2)
    t = json.loads(json.dumps(tables)) | {"maps": [{"case": 0, "x": 0, "y": 1, "margins": [[1.0] * len(tables["rows"])] * 4}]}
    for a in t["axes"]:
        a["at"] = [a["value"], a["value"] * 2]
    t["axes"][0]["name"] = "</script>"
    text = trade.page(t)
    assert "/*DATA*/" not in text and "{{block}}" not in text and text.count("</script>") == 1
