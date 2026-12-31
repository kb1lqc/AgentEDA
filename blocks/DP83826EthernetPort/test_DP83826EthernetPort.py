"""DP83826EthernetPort: every requirement has a function and a margin >= 0, and the board rules hold in topology.toml and on the sheet."""

import re

import pytest

from eda import readme, report
from eda.part import read_toml

from . import analysis as A

RESULTS = {r["id"]: r for r in report.evaluate(A.HERE)}
TOPO = read_toml(A.HERE / "topology.toml")
NETS = {c["id"]: c.get("contains") or c["exact"] for c in TOPO["connect"]}
SHEET = (A.HERE / "DP83826EthernetPort.kicad_sch").read_text(encoding="utf-8")


@pytest.mark.parametrize("rid", sorted(RESULTS))
def test_margin(rid):
    assert RESULTS[rid]["margin"].min >= 0, f"{rid}: {RESULTS[rid]['statement']}"


def test_every_phy_pin_is_on_a_net_a_port_or_open():
    used = {t for terms in NETS.values() for t in terms} | set(TOPO["pinmap"]["ports"].values()) | set(TOPO["pinmap"]["open"])
    assert {f"U.{p['number']}" for p in A.phy.raw["pin"]} == {t for t in used if t.startswith("U.")}
    assert not set(TOPO["pinmap"]["open"]) & {t for terms in NETS.values() for t in terms}


def test_ports_match_the_mcu_block():
    mcu_ports = set(read_toml(A.HERE.parent / "STM32H723Core" / "topology.toml")["pinmap"]["RMII"])
    assert set(TOPO["pinmap"]["ports"]) == mcu_ports
    assert set(readme.ports(SHEET)) == mcu_ports | {"V3V3", "GND", "CHASSIS"}


def test_mode_resistors_pull_up_the_three_right_pins():
    """DP83826 DS p.49, Figure 8-13: Strap8 (RX_D2), Strap5 (TX_CLK) and Strap6 (RX_ER) high, every other strap at its default."""
    names = {p["number"]: p["name"] for p in A.phy.raw["pin"]}
    pins = [names[NETS[i][0].split(".")[1]] for i in ("STRAP-RMII", "STRAP-FOLLOW", "STRAP-LED1")]
    assert pins == ["RX_D2", "TX_CLK", "RX_ER"]
    assert {"R_ST_RMII.1", "R_ST_FOLLOW.1", "R_ST_LED1.1", "J.11"} <= set(NETS["V3V3"]) and "J.10" in NETS["GND"]


def test_mdio_pull_ups_stay_inside_the_low_level_test_current():
    """Both chips can hold MDIO low: the PHY's row is at 2 mA (DS p.14, VOL), counting the internal pull-up as well."""
    assert "2" in A.phy.param("vol_3v3").conditions
    assert A.i_mdio(A.V3V3.max, A.r_factor(A.erj).min, A.phy.param("rpu").min) <= 2e-3


def test_each_chassis_resistor_stays_below_its_limiting_voltage():
    assert A.v_bleed() < A.bleed.param("v_limit").max


def test_second_case_minus_40_to_85_meets_every_requirement(capsys):
    """README: the same block with the board at -40 to 85 degC."""
    assert report.main([A.HERE.name, "--design", "ta_min_c=-40.0", "ta_max_c=85.0"]) == 0
    assert re.search(r"(\d+) of \1 requirements, (\d+) of \2 checks and (\d+) of \3 specifications met", capsys.readouterr().out)


def test_the_sheet_flags_the_jack_and_its_notes_match_the_analysis():
    """Engineer 2026-12-25: keep the jack, but flag it on the schematic."""
    assert SHEET.count('(text "J1 NOT SETTLED') == 2
    v, r = A.V3V3.max, A.r_factor(A.erj)
    for said, is_ in ((r"up to ([\d.]+) mA for this block", A.i_block(v, r.min) * 1e3), (r"At most ([\d.]+) mA each", A.i_led(v, r.min) * 1e3),
                      (r"discharge: about ([\d.]+) V", A.v_chassis()), (r"PHY junction: ([\d.]+) degC", A.tj(v, r.min, A.D["ta_max_c"])),
                      (r"Error ([\d.]+) ppm", A.PPM * 1e6), (r"High at reset: ([\d.]+) V", RESULTS["STRAP-HIGH"]["margin"].min + RESULTS["STRAP-HIGH"]["limit_si"])):
        text = re.search(said, SHEET)[1]
        assert float(text) == pytest.approx(is_, abs=0.51 * 10 ** -len(text.partition(".")[2])), said
