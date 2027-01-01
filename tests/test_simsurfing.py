"""eda.simsurfing with made-up curves (none of Murata's data): parsing, header checks, not listed, resume, reduction
error, determinism, interpolation without extrapolation, the offline check, the accessor and the content hash."""

import csv
import json
import math
import shutil

import pytest

from eda import lc, part
from eda import simsurfing as S
from eda.part import ROOT

PN, PN2, GONE = "GCM188R71C105KA64", "GCM188R71H104KA57", "GCM188R71A225KE02"


def export(pn=PN, ac="0.01", cond=None, name="c_dcbias_capacitance", cols="DC Bias[V],Capacitance[F]", pts=None, status="In Production"):
    cond = cond or f"capacitance  25.0degC  AC{ac}Vrms"
    pts = pts or [(16 * i / 200, 1e-6 / (1 + (i / 60) ** 2)) for i in range(201)]
    head = [f"#{x},," for x in (pn, status, "2026/01/02", name, cond)]
    return "\r\n".join(head + [cols + ","] + [f"{x!r},{y!r}," for x, y in pts]) + "\r\n"


def curve_points(pn, rated, nominal):
    return [(rated * i / 200, nominal * (1 - 0.4 * i / 200)) for i in range(201)]


@pytest.fixture
def root(tmp_path):
    """A library whose GCM188 catalog has three X7R rows and one C0G row."""
    d = tmp_path / "parts" / "Murata" / "GCM188"
    shutil.copytree(ROOT / "parts" / "Murata" / "GCM188", d)
    (d / S.FILE).unlink(missing_ok=True)
    rows = (d / "catalog.csv").read_text(encoding="utf-8").splitlines()
    keep = [r for r in rows if r.split(",")[0] in ("value", PN, PN2, GONE, "GCM1885C1H101GA16")]
    (d / "catalog.csv").write_text("\n".join(keep) + "\n", encoding="utf-8")
    return tmp_path


class FakeSite:
    """Answers like eda/simsurfing_browser.js from made-up curves. `sticky`: exports that ignore the AC choice once."""

    listed, sticky, refuse, asked, broken = {PN, PN2}, 0, False, [], False

    def __init__(self):
        type(self).asked = []

    def close(self):
        pass

    def ask(self, c):
        self.asked.append(c)
        if self.refuse:
            return {"error": "x", "refused": "HTTP 429"}
        if c["cmd"] == "open":
            return {}
        if c["cmd"] == "select":
            self.pn = c["pn"]
            return {"listed": c["pn"] in self.listed}
        if self.broken:
            return {"error": "timeout"}
        ac = "0.01" if c["ac"] == "lowest" else "1"
        if ac == "0.01" and self.sticky:
            type(self).sticky -= 1
            ac = "1"
        rated, nominal = {PN: (16, 1e-6), PN2: (50, 1e-7)}[self.pn]
        if c["graph"] == "temp_rise":
            return {"none": "no data"}
        text = export(self.pn, ac, pts=curve_points(self.pn, rated, nominal))
        if c["graph"] == "temp":
            text = export(self.pn, name="c_temp_capacitance", cond=f"capacitance  DC{c['dc']:.1f}V  AC{ac}Vrms",
                          cols="Temperature[degC],Capacitance[F]", pts=[(-55 + i, nominal * (0.9 + i / 1800 * (1 + c['dc'] / 12))) for i in range(181)])
        with open(c["out"], "w", encoding="utf-8") as f:
            f.write(text)
        return {"levels": ["1", "0.01"], "shown": "0.01" if c["ac"] else "1"}


def site(**kw):
    return type("Site", (FakeSite,), kw)


def run(root, browser, names=(), curves=("dc",), dc=()):
    lines = []
    return S.fetch(names, curves, root, browser, 0, lines.append, dc), lines


# ---------------------------------------------------------------- parsing and header checks

def test_parse_reads_header_and_points():
    c, = S.parse(export())
    assert (c.pn, c.status, c.date, c.kind, c.temperature, c.ac) == (PN, "In Production", "2026-01-02", "dc_bias", 25, 0.01)
    assert len(c.points) == 201 and c.points[0] == (0, 1e-6) and c.points[-1][0] == 16


def test_parse_reads_curves_side_by_side():
    head = [",,".join(f"#{x}" for _ in range(2)) + ",," for x in (PN, "NRND", "2026/01/02", "temp_rise")] + ["#100kHz,,#1MHz,,"]
    text = "\n".join(head + ["Current[Arms],Temperature[degC],Current[Arms],Temperature[degC],"]
                     + [f"{i},{i * i},{2 * i},{i * i}," for i in range(1, 6)])
    a, b = S.parse(text)
    assert (a.characteristic, b.characteristic, a.status) == ("temp_rise_100kHz", "temp_rise_1MHz", "NRND")
    assert b.points[-1] == (10, 25)
    blank = "\n".join(head + ["Current[Arms],Temperature[degC],Current[Arms],Temperature[degC],"] + [f",,{i},{i * i}," for i in range(1, 6)])
    assert [c.freq for c in S.parse(blank)] == ["1MHz"]  # a frequency Murata leaves blank is left out


@pytest.mark.parametrize("text", [
    "", "<html>busy</html>\n" * 9, export(name="c_dcbias_cap_change"), export(cond="capacitance  AC0.01Vrms"),
    export(cols="DC Bias[V],Capacitance[uF]"), export(pts=[(0, 1e-6), (0, 1e-6), (1, 1e-6)]),
    export(pts=[(0, 1e-6), (1, math.nan), (2, 1e-6)])])
def test_parse_refuses_anything_else(text):
    with pytest.raises(ValueError):
        S.parse(text)


def test_verify_compares_the_header_with_the_request():
    assert S.verify(export(), PN, "dc_bias_lowest", 0.01)
    for text, pn, name, ac, why in [(export(ac="1"), PN, "dc_bias_lowest", 0.01, "1 Vrms, not 0.01"),
                                    (export(), PN2, "dc_bias_lowest", 0.01, f"for {PN}"),
                                    (export(), PN, "temp_lowest", 0.01, "dc_bias, not temp"),
                                    (export(cond="capacitance  85.0degC  AC0.01Vrms"), PN, "dc_bias_lowest", 0.01, "85 degC")]:
        with pytest.raises(ValueError, match=why):
            S.verify(text, pn, name, ac)


# ---------------------------------------------------------------- fetch

def test_fetch_records_not_listed_and_resumes(root):
    s = site()
    rc, lines = run(root, s)
    assert rc == 0 and lines[-1] == "PASS: 3 parts, curves dc: 1 NOT LISTED, 2 OK"
    assert any(ln.startswith(f"{GONE} | NOT LISTED | the part search finds no such part") for ln in lines)
    assert "dc_bias_default 1 Vrms, dc_bias_lowest 0.01 Vrms, In Production" in "\n".join(lines)
    again = site()
    rc, lines = run(root, again)
    assert rc == 0 and again.asked == [] and lines[-1] == "PASS: 3 parts, curves dc: 1 NOT LISTED, 2 SKIP"
    (S.raw_dir("GCM188", root) / f"{PN}.dc_bias_lowest.csv").write_text(export(ac="1"))  # a bad file is asked for again
    third = site()
    rc, lines = run(root, third)
    assert rc == 0 and [c["cmd"] for c in third.asked] == ["open", "select", "export"]


def test_fetch_retries_a_header_mismatch_once_then_reports(root):
    rc, lines = run(root, site(sticky=1), [PN])
    assert rc == 0 and lines[0].startswith(f"{PN} | OK")
    shutil.rmtree(S.raw_dir("GCM188", root))
    rc, lines = run(root, site(sticky=2), [PN])
    assert rc == 1 and "FAIL | dc_bias_lowest: the file is at 1 Vrms, not 0.01" in lines[0]
    assert not (S.raw_dir("GCM188", root) / f"{PN}.dc_bias_lowest.csv").exists()


def test_fetch_stops_when_the_site_refuses_or_keeps_failing(root):
    rc, lines = run(root, site(refuse=True))
    assert rc == 1 and lines[0] == "STOPPED: the site refused a request (HTTP 429)"
    rc, lines = run(root, site(broken=True, listed={PN, PN2, GONE}))
    assert rc == 1 and "STOPPED: 3 parts failed in a row" in lines
    with pytest.raises(ValueError, match="NOPE"):
        run(root, site(), ["NOPE"])


# ---------------------------------------------------------------- reduce

def test_thin_keeps_the_error_inside_the_limit_and_only_exported_points():
    raw = [(i / 10, 1 / (1 + math.exp(i - 50))) for i in range(101)]  # a step the fixed points miss
    fixed = [x / 2 for x in range(21)]
    kept, err = S.thin(raw, fixed, 0.01)
    assert err <= 0.01 and len(kept) > len(fixed)
    assert set(kept) <= {S._written(p) for p in raw}
    assert err == max(abs(S.interpolate(kept, x) - y) for x, y in raw)


def test_reduce_is_deterministic_sorted_and_passes_the_check(root):
    run(root, site(), curves=("dc", "temp"))
    d = root / "parts/Murata/GCM188"
    text, lines, problems = S.reduce(d, root)
    assert problems == [] and text == S.reduce(d, root)[0] and "worst interpolation error" in lines[0]
    rows = list(csv.DictReader(text.splitlines()))
    dc = [float(r["x"]) for r in rows if r["value"] == PN and r["characteristic"] == "dc_bias" and r["ac_vrms"] == "0.01"]
    assert dc == [0, 0.8, 1.6, 3.2, 4.8, 6.4, 8, 9.6, 11.2, 12.8, 14.4, 16]
    assert [r["production_status"] for r in rows if r["value"] == GONE] == ["NOT LISTED"]
    assert S.main(["reduce"], root) == 0 and (d / S.FILE).read_text() == text
    assert S.main(["check"], root) == 0


def test_an_export_of_zeros_is_no_data_not_zero_farad(root):
    run(root, site())
    d = root / "parts/Murata/GCM188"
    for name, ac in (("dc_bias_lowest", "0.01"), ("dc_bias_default", "1")):
        (S.raw_dir(d, root) / f"{PN}.{name}.csv").write_text(export(ac=ac, pts=[(i / 10, 0.0) for i in range(161)]))
    assert S.main(["reduce"], root) == 0 and S.check_folder(d) == []
    assert [r["characteristic"] for r in S.read(d) if r["value"] == PN] == ["no_data"]
    with pytest.raises(ValueError, match="zeros only"):
        S.capacitance_at(d, PN, 1)


def test_reduce_reports_a_part_that_was_not_fetched(root):
    run(root, site(), [PN])
    assert S.reduce(root / "parts/Murata/GCM188", root)[2] == [f"{GONE}: no DC bias export (run fetch)",
                                                             f"{PN2}: no DC bias export (run fetch)"]
    assert S.main(["reduce"], root) == 1 and not (root / "parts/Murata/GCM188" / S.FILE).exists()


# ---------------------------------------------------------------- check

def test_check_names_each_problem(root):
    d = root / "parts/Murata/GCM188"
    assert "missing" in S.check_folder(d)[0]
    run(root, site())
    S.main(["reduce"], root)
    good = (d / S.FILE).read_text()

    def problems(old, new):
        assert old in good
        (d / S.FILE).write_text(good.replace(old, new))
        return "\n".join(S.check_folder(d))
    assert "neither a DC bias curve nor a recorded reason" in problems(f"{GONE},not_listed,,,,,NOT LISTED", f"{PN},not_listed,,,,,NOT LISTED")
    assert "not an X7R or X7S row" in problems(f"{GONE},", "GCM188R71C105KA99,")
    assert "not a finite number" in problems(",0,1e-06,", ",0,nan,")
    assert "150 % of nominal" in problems(",0,1e-06,", ",0,1e-05,")
    assert "rated 16 V" in problems(f"{PN},dc_bias,25,0.01,16,", f"{PN},dc_bias,25,0.01,15.9,")
    assert "columns must be" in problems("value,characteristic", "value,kind")


def test_library_curves_pass_offline():
    assert [p for d in S.series_dirs() for p in S.check_folder(d)] == []


# ---------------------------------------------------------------- use

def test_capacitance_at_is_typical_interpolated_and_never_extrapolated(root):
    run(root, site())
    S.main(["reduce"], root)
    sel = part.load("GCM188", root).select("1μF", "16Vdc", "X7R", "±10%")
    assert sel.value == PN
    p = sel.capacitance_at(2.0)  # between the points at 1.6 and 3.2 V of a straight line
    assert p.typ == pytest.approx(1e-6 * (1 - 0.4 * 2 / 16)) and p.min is None and p.max is None
    assert "TYPICAL" in p.name and "0.01 Vrms" in p.cite and "SimSurfing" in p.cite and p.review == "unreviewed"
    assert sel.capacitance_at(16).typ == pytest.approx(0.6e-6) and "1 Vrms" in sel.capacitance_at(1, ac=1).cite
    for v in (16.01, -0.1):
        with pytest.raises(ValueError, match="outside the data"):
            sel.capacitance_at(v)
    with pytest.raises(ValueError, match="no curve at 0.5 Vrms"):
        sel.capacitance_at(1, ac=0.5)
    with pytest.raises(ValueError, match="does not list"):
        S.capacitance_at(root / "parts/Murata/GCM188", GONE, 1)
    assert sel.capacitance.typ == 1e-6  # the catalog row is untouched
    lines = S.show(PN + "D", 2.0, root=root)
    assert lines[1] == "2 V DC, 0.01 Vrms, 25 degC | TYPICAL 0.95 uF | -5.0% against nominal"


def test_temperature_ratio_is_relative_to_25_degc_and_never_extrapolated(root):
    run(root, site(), curves=("dc",))
    S.main(["reduce"], root)
    sel = part.load("GCM188", root).select("1μF", "16Vdc", "X7R", "±10%")
    with pytest.raises(ValueError, match="no temperature curve"):
        sel.temperature_ratio(85)
    run(root, site(), curves=("temp",))
    S.main(["reduce"], root)
    p = sel.temperature_ratio(85)  # the made-up curve is nominal x (0.9 + (T + 55) / 1800)
    assert p.typ == pytest.approx((0.9 + 140 / 1800) / (0.9 + 80 / 1800), rel=1e-4)
    assert p.min is None and p.max is None and "TYPICAL" in p.name and "0 V DC, 0.01 Vrms" in p.cite
    assert sel.temperature_ratio(25).typ == 1
    for t in (-56, 126):
        with pytest.raises(ValueError, match="outside the data"):
            sel.temperature_ratio(t)
    with pytest.raises(ValueError, match="does not list"):
        S.temperature_ratio(root / "parts/Murata/GCM188", GONE, 25)
    lines = S.show(PN, 2.0, 85, root)
    assert "against 25 degC" in lines[-2] and lines[-1].endswith("; tolerance not included")
    d = root / "parts/Murata/GCM188"
    text = (d / S.FILE).read_text()
    (d / S.FILE).write_text("\n".join(r for r in text.splitlines() if ",temp,,0.01,125," not in r) + "\n")
    assert any("not -55 to 125" in p for p in S.check_folder(d))


def test_temperature_curve_at_a_working_voltage(root):
    run(root, site(), curves=("dc", "temp"))
    s = site()
    rc, lines = run(root, s, [PN], ("temp",), (3.3, 12.0))
    assert rc == 0 and [c["dc"] for c in s.asked if c["cmd"] == "export"] == [3.3, 12.0]
    assert run(root, site(), [PN], ("temp",), (3.3,))[1][-1].endswith("1 SKIP")
    assert S.main(["reduce"], root) == 0 and S.main(["check"], root) == 0
    d = root / "parts/Murata/GCM188"
    p = S.temperature_ratio(d, PN, 85, 12.0)
    assert p.typ == pytest.approx((0.9 + 2 * 140 / 1800) / (0.9 + 2 * 80 / 1800), rel=1e-3) and "12 V DC" in p.cite
    assert S.temperature_ratio(d, PN, 85).typ < p.typ  # the 0 V curve is its own
    with pytest.raises(ValueError, match="no temperature curve at 5 V DC .*has 0 V, 3.3 V, 12 V"):
        S.temperature_ratio(d, PN, 85, 5.0)
    assert "curve at this voltage" in S.show(PN, 12.0, 85, root)[-2] and "approximate" in S.show(PN, 5.0, 85, root)[-2]
    with pytest.raises(ValueError, match="outside the rated voltage"):
        run(root, site(), [PN], ("temp",), (17.0,))
    with pytest.raises(ValueError, match="0 V DC, not 12"):
        S.verify(export(name="c_temp_capacitance", cond="capacitance  DC0.0V  AC0.01Vrms", cols="Temperature[degC],Capacitance[F]"), PN, "temp_dc12")


def test_c0g_has_no_curve():
    sel = part.load("GCM188").select(100e-12, 50, "C0G", "±5%")
    with pytest.raises(ValueError, match="no DC bias curve"):
        sel.capacitance_at(1)


def test_content_hash_covers_the_curves(root):
    it = lc.item("GCM188", root)
    before = lc.content_hash(it)
    run(root, site())
    S.main(["reduce"], root)
    assert lc.content_hash(it) != before
    assert json.loads((S.raw_dir("GCM188", root) / f"{GONE}.json").read_text())["listed"] is False


def test_an_x7s_row_needs_a_curve_too(root):
    f = root / "parts" / "Murata" / "GCM188" / "catalog.csv"
    f.write_text(f.read_text(encoding="utf-8").replace(f"{PN2},X7R", f"{PN2},X7S"), encoding="utf-8")
    assert {r.dielectric for _, r in S.choose([], root)} == {"X7R", "X7S"}


def test_reduce_keep_leaves_a_part_without_an_export_as_it_was(root):
    run(root, site())
    d = root / "parts" / "Murata" / "GCM188"
    text = S.reduce(d, root)[0]
    (d / S.FILE).write_text(text, encoding="utf-8")
    for f in S.raw_dir(d, root).glob(f"{PN2}.*"):
        f.unlink()
    assert S.reduce(d, root)[2]
    again, lines, problems = S.reduce(d, root, keep=True)
    assert again == text and not problems and "1 parts keep" in lines[-1]


def test_temperature_rise_at_a_held_frequency_only(tmp_path):
    d = tmp_path / "GCM188"
    d.mkdir()
    rows = [f"{PN},temp_rise_100kHz,,,{x},{y},In Production,2026-01-02" for x, y in ((1, 1), (2, 4))]
    (d / S.FILE).write_text("\n".join([",".join(S.COLUMNS), *rows]) + "\n")
    assert S.temperature_rise(d, PN, 1.5, 1e5).typ == pytest.approx(2.5)
    assert S.temperature_rise(d, PN, 0.5, 1e5).typ == pytest.approx(0.5)
    with pytest.raises(ValueError, match="outside the data"):
        S.temperature_rise(d, PN, 2.1, 1e5)
    with pytest.raises(ValueError, match="no temperature rise curve at 200000 Hz"):
        S.temperature_rise(d, PN, 1, 2e5)


def test_nominal_at_takes_out_where_the_typical_curve_starts():
    sel = part.load("GCM32E").select("47μF", "6.3Vdc", "X7R", "±10%")
    start = sel.capacitance_at(0, ac=0.5).typ
    assert start > 47e-6 and sel.nominal_at(0, ac=0.5).typ == pytest.approx(47e-6)
    assert sel.nominal_at(3.15).typ == pytest.approx(sel.capacitance_at(3.15).typ * 47e-6 / start)
