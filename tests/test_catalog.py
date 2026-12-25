"""eda.catalog on a made-up export: what is added, and what stops it with nothing written."""

import csv

import pytest

from eda import catalog as C
from eda.series import CATALOG_COLUMNS, read_catalog

HEAD = ["Part Number", "Product Status", "Operating Temperature", *C.FIELDS.values()]
OLD = ["GCM32DR72E104KWB1#", "In Production", C.OP_TEMP, "X7R", "0.1μF", "±10%", "250Vdc", "2mm"]
NEW = ["GCM32DC72A475KE02#", "In Production", C.OP_TEMP, "X7S", "4.7μF", "±10%", "100Vdc", "2mm"]


@pytest.fixture
def lib(tmp_path):
    """(series folder with one X7R row, function that writes an export)."""
    d = tmp_path / "GCM32D"
    d.mkdir()
    row = C.catalog_row("GCM32DR72E104KWB1", dict(zip(HEAD, OLD)))
    (d / "catalog.csv").write_text(",".join(CATALOG_COLUMNS) + "\n" + ",".join(f'"{row[c]}"' for c in CATALOG_COLUMNS) + "\n", encoding="utf-8")

    def export(*rows):
        with open(tmp_path / "e.csv", "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows([HEAD, *rows])
        return tmp_path / "e.csv"
    return d, export


def test_adds_the_series_rows_of_the_dielectric_sorted_and_once(lib):
    d, export = lib
    other = ["GCM32EC72A106KE05#", *NEW[1:]]
    e = export(OLD, NEW, other)
    assert C.add(e, d, ["X7S"]) == ["GCM32DC72A475KE02"]
    rows = read_catalog(d / "catalog.csv")
    assert [r.value for r in rows] == ["GCM32DC72A475KE02", "GCM32DR72E104KWB1"]
    assert (rows[0].dielectric, rows[0].v) == ("X7S", 100.0) and rows[0].c == pytest.approx(4.7e-6)
    assert C.add(e, d, ["X7S"]) == []


@pytest.mark.parametrize("bad, why", [
    ([OLD, [NEW[0], "NRND", *NEW[2:]]], "status 'NRND'"),
    ([OLD, [*NEW[:2], "-55～150℃", *NEW[3:]]], "operating temperature"),
    ([OLD], "no GCM32D part"),
    ([[*OLD[:6], "100Vdc", OLD[7]], NEW], "rated_voltage is '250Vdc'"),
    ([OLD, NEW, NEW], "appears twice"),
])
def test_writes_nothing_on_a_problem(lib, bad, why):
    d, export = lib
    before = (d / "catalog.csv").read_bytes()
    with pytest.raises(ValueError, match=why):
        C.add(export(*bad), d, ["X7S"])
    assert (d / "catalog.csv").read_bytes() == before
