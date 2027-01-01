"""STM32H723Core: every requirement has a function and a margin >= 0, and the board rules hold in topology.toml."""

import re
from pathlib import Path

import pytest

from eda import kicad, readme, report
from eda.part import load, read_toml

from . import analysis as A

RESULTS = {r["id"]: r for r in report.evaluate(A.HERE)}
TOPO = read_toml(A.HERE / "topology.toml")
PINS = TOPO["pinmap"]


@pytest.mark.parametrize("rid", sorted(RESULTS))
def test_margin(rid):
    assert RESULTS[rid]["margin"].min >= 0, f"{rid}: {RESULTS[rid]['statement']}"


def test_driver_resistance_is_the_vol_row():
    assert A.D["r_drv_max_ohm"] == pytest.approx(A.mcu.param("io_vol_cmos_8ma").max / 8e-3)


def test_vcap_capacitors_are_bought_within_the_datasheet_variation():
    """The engineer's reading: the +/-20 % of cext_vcap is the tolerance of the part as bought."""
    row = A.mcu.raw["param"]["cext_vcap"]
    for role in ("C_VCAP1", "C_VCAP2"):
        mpn = TOPO["role"][role]["mpn"]
        c = next(r for r in load(TOPO["role"][role]["part"]).catalog() if mpn.startswith(r.value))
        assert c.c == pytest.approx(row["typ"] * 1e-6)
        assert row["tol_pct"][0] <= -100 * c.tol and 100 * c.tol <= row["tol_pct"][1]


def test_supply_pins_are_all_connected_and_decoupled():
    v3v3 = next(c["contains"] for c in TOPO["connect"] if c["id"] == "V3V3")
    gnd = next(c["contains"] for c in TOPO["connect"] if c["id"] == "GND")
    pins = {name: [p["number"] for p in A.mcu.raw["pin"] if p["name"] == name] for name in ("VDD", "VSS")}
    assert all(f"U.{n}" in v3v3 for n in pins["VDD"]) and all(f"U.{n}" in gnd for n in pins["VSS"])
    assert sum(t.startswith("C_VDD") and t[5].isdigit() for t in v3v3) == len(pins["VDD"])


def test_pinmap_uses_each_pin_once_and_only_real_pins():
    used = [p for group in PINS.values() if isinstance(group, dict) for p in group.values()]
    real = {p["name"].split("-")[0] for p in A.mcu.raw["pin"]}
    assert len(used) == len(set(used)) and set(used) | set(PINS["bootloader"]) | set(PINS["debug"]) <= real


def test_crystal_capacitors_are_the_design_value():
    for role in ("C_X1", "C_X2"):
        mpn = TOPO["role"][role]["mpn"]
        c = next(r for r in load(TOPO["role"][role]["part"]).catalog() if mpn.startswith(r.value))
        assert c.c == pytest.approx(A.D["cx_f"])


def test_crystal_is_across_the_oscillator_and_its_case_is_grounded():
    """The datasheet's top view: crystal on pads 1 and 3, ground on 2 and 4; pads 1 and 3 bottom left and top right."""
    nets = {c["id"]: c.get("contains") or c["exact"] for c in TOPO["connect"]}
    assert "Y1.1" in nets["XTAL-IN"] and "Y1.3" in nets["XTAL-OUT"] and {"Y1.2", "Y1.4"} <= set(nets["GND"])
    at = {n: (x, y) for n, x, y, _, _ in kicad.pads(A.xtal.path / "ABM8-25.000MHZ-10-D1G-T.kicad_mod")}  # y points down
    assert at["1"][0] < 0 < at["1"][1] and at["3"][1] < 0 < at["3"][0]
    assert at["2"][0] > 0 and at["2"][1] > 0 and at["4"][0] < 0 and at["4"][1] < 0


def test_the_readme_and_the_sheet_name_the_pins_that_may_drive_a_load_enable():
    """README I/O table: first row = ports outside the bootloader and debug lists, second row = the rest, third row =
    the analog Pxy_C pins (1 mA, DS p.89); the sheet's note lists every pin outside the first row."""
    here = Path(__file__).parent
    sheet = (here / "STM32H723Core.kicad_sch").read_text(encoding="utf-8")
    io = {p for p in readme.ports(sheet) if re.fullmatch(r"P[A-H]\d+(_C)?", p)}
    analog = {p for p in io if p.endswith("_C")}
    never = io & {*PINS["bootloader"], *PINS["debug"]}
    text = (here / "README.in.md").read_text(encoding="utf-8")
    rows = [set(re.findall(r"`(P[A-H]\d+(?:_C)?)`", next(ln for ln in text.splitlines() if ln.startswith(s))))
            for s in ("| Any signal", "| Anything but", "| Analog inputs")]
    assert rows == [io - never - analog, never, analog] and f"{len(io - analog)} free I/O pins" in text
    note = re.search(r'\(text "Never drive a load enable([^"]*)"', sheet)[1]
    assert set(re.findall(r"P[A-H]\d+(?:_C)?", note)) == never | analog


def test_io_16ch_limit_is_the_channels_times_their_signals():
    assert report.limit(A.HERE, "IO-16CH") == A.D["n_channels"] * A.D["n_channel_signals"]
