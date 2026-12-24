"""eda.resistor on small made-up parts (their numbers are not datasheet numbers), and against the block's own factors."""

import pytest

from eda import check as eda_check
from eda import newpart, part, resistor, roles
from eda.report import load_analysis

CALC = "def resistance_worst(r0, tol, tcr, t_c, t_ref_c):\n    return r0 * (1.0 + tol) * (1.0 + tcr * (t_c - t_ref_c))\n"
ROWS = {  # key: (limit, unit, conditions)
    "tol": (2, "%", "Resistance measured at 30 degC (DS)"), "tcr_x": (1000, "ppm/degC", "T.C.R. test at +35 degC / +90 degC"),
    "perf_soldering_heat": (3, "%", "9 s"), "perf_endurance_60c": (5, "%", "60 degC, 500 h"),
    "perf_overload": (7, "%", ""), "perf_rapid_change": (11, "%", ""), "perf_high_temp_exposure": (13, "%", ""),
    "perf_damp_heat": (17, "%", ""), "perf_load_life_humidity": (19, "%", "")}


def made_up(root, name="ERA-3AEB", mfr="Panasonic", drop=(), more="", **change):
    """A series directory with ROWS; change: {key: a whole row, or the text that replaces it}."""
    d = root / "parts" / mfr / name
    d.mkdir(parents=True)
    out = [f'[part]\nvalue = "{name}"\nseries = "resistor"\n',
           '[param.category_temp]\nmin = -20\nmax = 90\nunit = "degC"\ncite = "DS p.1, T, R"\n']
    for key, row in {**ROWS, **change}.items():
        if key in drop:
            continue
        body = row if isinstance(row, str) else (f'min = {-row[0]}\nmax = {row[0]}\nunit = "{row[1]}"\n'
                                                 f'conditions = "{row[2]}"\ncite = "DS p.1, T, {key}"')
        out.append(f"[param.{key}]\n{body}\n")
    (d / "component.toml").write_text("\n".join(out) + more)
    (d / "calc.py").write_text(CALC)
    return part.load(d)


def test_each_stage_adds_its_term_once(tmp_path):
    p = made_up(tmp_path)
    # t_ref is 30 degC from the row, so 10 to 80 degC is -20 and +50 degC: worked by hand from ROWS
    want = {"new": (0.98 * 0.95, 1.02 * 1.05)}
    want["soldered"] = (want["new"][0] - 0.03, want["new"][1] + 0.03)
    want["aged"] = (want["soldered"][0] - 0.05, want["soldered"][1] + 0.05)
    terms = ["tol", "tcr_x", "perf_soldering_heat", "perf_endurance_60c"]
    for n, stage in enumerate(resistor.STAGES, 2):
        w = resistor.window(p, 10, 80, stage)
        assert (w.factor.min, w.factor.max) == pytest.approx(want[stage], abs=1e-12) and w.factor.typ == 1.0
        assert [t.key for t in w.terms] == terms[:n]
        assert set(w.factor.inputs) == {"t_c", *terms[:n]}
        assert [t.key for t in w.others] == list(resistor.OTHER_TESTS)
        # each term moves its side of the factor by its own size, no more
        nominal = {k: 0.0 for k in terms[:n]} | {"t_c": 30.0}
        for t in w.terms:
            at = {**nominal, t.key: t.param.max, "t_c": 80.0}
            assert w.factor.fn(**at) - 1 == pytest.approx(t.param.max * (50 if t.key == "tcr_x" else 1), abs=1e-12)
    t = w.terms[-1]
    assert (t.ref, t.review, t.cite) == ("ERA-3AEB:perf_endurance_60c", "unreviewed", "DS p.1, T, perf_endurance_60c")
    assert "500 h" in t.conditions


def test_only_the_rows_in_the_factor_count_as_read(tmp_path):
    p = made_up(tmp_path)
    part.reset_used()
    resistor.window(p, 10, 80, "soldered")
    assert set(part.USED) == {"ERA-3AEB:tol", "ERA-3AEB:tcr_x", "ERA-3AEB:perf_soldering_heat"}


@pytest.mark.parametrize("lo, hi", [(-21, 25), (0, 91), (50, 40), (float("nan"), 50), (0, float("nan"))])
def test_a_temperature_outside_the_category_range_is_refused(tmp_path, lo, hi):
    with pytest.raises(ValueError, match="category temperature"):
        resistor.window(made_up(tmp_path), lo, hi, "new")


@pytest.mark.parametrize("change, want", [
    ({"drop": ["perf_soldering_heat"]}, "perf_soldering_heat: no such row"),
    ({"drop": ["perf_damp_heat"]}, "perf_damp_heat: no such row"),
    ({"drop": ["perf_endurance_60c"]}, r"0 rows perf_endurance_\* \(none\)"),
    ({"tcr_y": ROWS["tcr_x"]}, r"2 rows tcr_\*"),
    ({"tol": (2, "", "")}, "tol: unit is '' in SI, need '1'"),
    ({"tcr_x": (1000, "%", "")}, "need '1/degC'"),
    ({"tol": (2, "%", "")}, "tol: conditions do not state"),
    ({"perf_endurance_60c": (5, "%", "60 degC")}, "do not state the hours"),
    ({"perf_endurance_60c": 'min = -5\nmax = 5\nunit = "%"\nconditions = 500\ncite = "DS p.1, T, R"'}, "do not state the hours"),
    ({"tol": 'min = -1\nmax = 2\nunit = "%"\ncite = "DS p.1, T, R"'}, "not symmetric"),
    ({"tol": 'max = 2\nunit = "%"\ncite = "DS p.1, T, R"'}, "needs min and max"),
    ({"tol": 'min = -2\nmax = 2\nunit = "%"'}, "no cite"),
])
def test_an_unusable_row_is_refused_and_found_by_check(tmp_path, change, want):
    p = made_up(tmp_path, **change)
    with pytest.raises(ValueError, match=want):
        resistor.window(p, 10, 80, "new")
    rc, lines = resistor.check(tmp_path)
    assert rc == 1 and lines[1].startswith("ERA-3AEB | FAIL | eda.resistor: ")
    assert lines[0] == "ERA-2AEB | FAIL | not in parts/" and lines[-1] == "FAIL: 7 series, 7 FAIL"


def test_wsk_unknown_parts_and_stages_are_refused(tmp_path):
    offset = 'min = -0.1\nmax = 0.1\nunit = "ohm"\ncite = "DS p.1, T, R"'
    with pytest.raises(ValueError, match=r"add a fixed resistance \(WSKX:perf_offset_ohm\)"):
        resistor.window(made_up(tmp_path, "WSKX", "Vishay", perf_offset_ohm=offset), 10, 80, "new")
    for name in ("WSK2512", "WSK2512-LOW", "WSK2512R0250D"):
        with pytest.raises(ValueError, match="add a fixed resistance"):
            resistor.window(name, 0, 70, "new")
    with pytest.raises(ValueError, match="not a series eda.resistor covers"):
        resistor.window("GCM188", 0, 70, "new")
    with pytest.raises(ValueError, match="no part or variant 'NOPE'"):
        resistor.window("NOPE", 0, 70, "new")
    with pytest.raises(ValueError, match="stage 'eol'"):
        resistor.window("ERA-3AEB", 0, 70, "eol")


def test_the_library_passes_and_the_block_uses_the_aged_factor():
    """By a second route: the printed limits (catalog pp.10, 11, 20, 21) typed here, 50 degC from the 20 degC measurement."""
    assert resistor.main(["check"]) == 0
    block = load_analysis(part.ROOT / "blocks" / "HighSideSwitchMonitor")
    for name, f, tol, tcr, solder, endurance in (("ERA-3AEB", block.RF_AGED, 0.001, 25e-6, 0.001, 0.001),
                                                 ("ERJ-3EKF", block.RJ_AGED, 0.01, 100e-6, 0.01, 0.02)):
        new = [(1 + s * tol) * (1 + s * tcr * 50) for s in (-1, 1)]
        for stage, add in (("new", 0), ("soldered", solder), ("aged", solder + endurance)):
            got = resistor.window(name, 0, 70, stage).factor
            assert (got.min, got.max) == pytest.approx((new[0] - add, new[1] + add), abs=1e-12)
        assert (f.min, f.max) == (got.min, got.max)


def test_the_multiplied_maximum_quoted_in_the_reference():
    w = resistor.window("ERJ-3EKF", 0, 70, "aged")
    high = resistor.window("ERJ-3EKF", 0, 70, "new").factor.max
    for t in w.terms[2:]:
        high *= 1 + t.param.max
    text = (part.ROOT / "docs" / "CLI.md").read_text(encoding="utf-8")
    assert f"aged: {high:.6f}, not {w.factor.max:.6f}" in text


def test_show(capsys):
    assert resistor.main(["show", "ERA3AEB103V", "0", "70"]) == 0
    out = capsys.readouterr().out
    assert "aged | 9957.512 to 10042.51 ohm | -0.4249 % to +0.4251 % | factor 0.995751 to 1.004251" in out
    assert "endurance test limit | +/-0.1 % | ERA-3AEB:perf_endurance_85c" in out and "1000 h" in out
    assert "WARNING" not in out
    assert resistor.main(["show", "ERJ8ENF1002V", "0", "70"]) == 0
    assert "ERJ8ENF1002V | WARNING | NRFND: not recommended for new designs (DS p.10" in capsys.readouterr().out
    for bad in (["WSK25125L000FEA", "0", "70"], ["ERA3AEB103V", "0", "156"], ["ERA3AEB103", "0", "70"], ["ERA3AEB103V", "a", "70"]):
        assert resistor.main(["show", *bad]) == 1
        assert capsys.readouterr().out.startswith("FAIL: ")


# ---------------------------------------------------------------- production status

def test_the_status_needs_a_known_word_and_a_cite():
    cite = "DS p.1, Table, row"
    assert eda_check.check_production({}) == []
    assert eda_check.check_production({"production_status": "NRFND", "production_status_cite": cite}) == []
    assert "not one of NRFND" in eda_check.check_production({"production_status": "active", "production_status_cite": cite})[0]
    assert "production_status_cite" in eda_check.check_production({"production_status": "NRFND"})[0]
    assert "production_status 'None'" in eda_check.check_production({"production_status_cite": cite})[0]


def test_a_family_warns_for_the_variant_that_has_it_and_for_a_role_that_names_none(tmp_path):
    d = tmp_path / "parts" / "Acme" / "FAM"
    d.mkdir(parents=True)
    part_table = '[part]\nvalue = "FAM"\n'
    mark = 'production_status = "NRFND"\nproduction_status_cite = "DS p.1, T, R"\n'
    topo = '[role.A]\npart = "FAM"\nmpn = "V1R"\n[role.B]\npart = "FAM"\nmpn = "V2R"\n[role.C]\npart = "FAM"\n'
    (tmp_path / "topology.toml").write_text(topo)
    for family, variant, want in (("", mark, "A"), (mark, "", "ABC")):
        (d / "component.toml").write_text(part_table + family)
        (d / "variants.toml").write_text(f'[variant.V1]\nmpn = "V1R"\n{variant}[variant.V2]\nmpn = "V2R"\n')
        assert "".join(w[5] for w in roles.production_warnings(tmp_path, tmp_path)) == want


def test_a_block_role_on_such_a_part_is_a_warning_not_an_error(tmp_path, monkeypatch, capsys):
    b = part.ROOT / "blocks" / "Made-Up"  # never written: only its name is printed
    topo = tmp_path / "topology.toml"
    topo.write_text('[role.R1]\npart = "ERJ-8ENF"\nmpn = "ERJ8ENF1002V"\n[role.R2]\npart = "ERJ-3EKF"\nmpn = "ERJ3EKF1002V"\n'
                    '[role.U1]\npart = "INA241DGK"\nmpn = "INA241A2IDGKR"\n[role.X]\npart = "NOPE"\n')
    found = roles.production_warnings(tmp_path)
    assert len(found) == 1 and found[0].startswith("role R1: ERJ8ENF1002V is NRFND: not recommended for new designs (DS p.10")
    monkeypatch.setattr(roles, "blocks", lambda: [b])
    monkeypatch.setattr(roles, "check", lambda _: ([], []))
    monkeypatch.setattr(roles, "production_warnings", lambda _: found)
    assert eda_check.main([]) == 0
    out = capsys.readouterr().out
    assert "WARNING: Made-Up: role R1: ERJ8ENF1002V is NRFND" in out and "0 errors, 1 warnings" in out.splitlines()[-1]


def test_newpart_warns_when_it_adds_such_a_number(tmp_path):
    import shutil
    for s in ("ERJ-8ENF", "ERJ-3EKF"):
        shutil.copytree(part.ROOT / "parts" / "Panasonic" / s, tmp_path / "parts" / "Panasonic" / s)
    rc, lines = newpart.add_pns(["ERJ8ENF1002V", "ERJ3EKF1002V"], tmp_path)
    assert rc == 0 and [ln.split(" | ")[:2] for ln in lines if "WARNING" in ln] == [["ERJ8ENF1002V", "WARNING"]]
    rc, lines = newpart.std_pns(["ERJ-8ENF", "ERJ-3EKF"], tmp_path)
    assert rc == 0 and [ln.split(" | ")[:2] for ln in lines if "WARNING" in ln] == [["ERJ-8ENF", "WARNING"]]
    rc, lines = newpart.add_pns(["ERJ8ENF1002V", "NOPE"], tmp_path)  # nothing written, so nothing to warn about
    assert rc == 1 and not any("WARNING" in ln for ln in lines)
