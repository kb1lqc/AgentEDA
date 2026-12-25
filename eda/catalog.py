"""Add rows of a Murata product-list export to a capacitor series' catalog.csv.

    python -m eda.catalog add <export.csv> <Series> <dielectric> ...    e.g. ... GCM32D X7S
    python -m eda.catalog compare <export.csv> [<Series> ...]           catalog rows that differ from the export (writes nothing)

The export is the CSV download of Murata's product search; it is not committed (docs/vendor/ is git-ignored). `add` takes every
part number of the series (GCM32D...) with one of the dielectrics, and copies capacitance, tolerance, rated voltage and thickness as
printed. It writes nothing when a part is not "In Production", when its operating temperature is not the -55 to 125 degC the
op_temp rows hold, or when a row the catalog already has says something else. The dielectric also needs a tc_param entry, its rows
in component.toml, and for X7R and X7S the DC bias curves (eda.simsurfing fetch).
"""

import csv
import sys
from pathlib import Path

from .part import ROOT, find
from .series import CATALOG_COLUMNS, read_catalog

FIELDS = {"dielectric": "Temperature characteristics", "capacitance": "Capacitance", "tolerance": "Tolerance of capacitance",
          "rated_voltage": "Rated Voltage DC", "thickness": "Thickness"}
SHOWN = ("dielectric", "capacitance", "tolerance", "rated_voltage", "thickness")
OP_TEMP = "-55～125℃"


def read_export(path):
    """{part number without its package mark: row} of the export. ValueError when a column is missing or a part is there twice."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = [c for c in ("Part Number", "Product Status", "Operating Temperature", *FIELDS.values()) if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{Path(path).name}: no column {', '.join(missing)}")
        out = {}
        for r in reader:
            pn = r["Part Number"].strip().removesuffix("#")
            if pn in out:
                raise ValueError(f"{Path(path).name}: {pn} appears twice")
            out[pn] = r
    return out


def catalog_row(pn, r):
    return {"value": pn, **{k: r[c].strip() for k, c in FIELDS.items()},
            "source": f"Murata product list export series-product-list.csv, row {pn}#"}


def differences(rows, export):
    """What the catalog rows say differently from the export; a row the export does not list is not a difference."""
    out = []
    for r in rows:
        if r.value in export:
            new = catalog_row(r.value, export[r.value])
            out += [f"{r.value}: {k} is '{getattr(r, k)}', the export says '{new[k]}'" for k in SHOWN if getattr(r, k) != new[k]]
    return out


def add(export_csv, folder, dielectrics):
    """Part numbers added to folder/catalog.csv, which is kept sorted by part number. ValueError, writing nothing, on any problem."""
    export, path = read_export(export_csv), Path(folder) / "catalog.csv"
    rows = read_catalog(path)
    have = {r.value for r in rows}
    found = {pn: r for pn, r in export.items() if pn.startswith(Path(folder).name) and r[FIELDS["dielectric"]].strip() in dielectrics}
    bad = differences(rows, export)
    bad += [f"{d}: no {Path(folder).name} part in the export" for d in dielectrics if d not in {r[FIELDS["dielectric"]].strip() for r in found.values()}]
    for pn, r in found.items():
        if r["Product Status"].strip() != "In Production":
            bad.append(f"{pn}: status '{r['Product Status']}'")
        if r["Operating Temperature"].strip() != OP_TEMP:
            bad.append(f"{pn}: operating temperature '{r['Operating Temperature']}', not {OP_TEMP}")
    if bad:
        raise ValueError("\n".join(bad))
    new = [pn for pn in sorted(found) if pn not in have]
    text = path.read_text(encoding="utf-8")
    table = [dict(zip(CATALOG_COLUMNS, (getattr(r, c) for c in CATALOG_COLUMNS))) for r in rows] + [catalog_row(pn, found[pn]) for pn in new]
    if new:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, CATALOG_COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerows(sorted(table, key=lambda r: r["value"]))
        try:
            read_catalog(path)
        except ValueError:
            path.write_text(text, encoding="utf-8")
            raise
    return new


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if args[:1] == ["add"] and len(args) >= 4:
            new = add(args[1], find(args[2])[0], args[3:])
            for pn in new:
                print(f"{pn} | added")
            print(f"PASS: {len(new)} rows added to {args[2]}/catalog.csv")
            return 0
        if args[:1] == ["compare"] and len(args) >= 2:
            export = read_export(args[1])
            folders = [find(n)[0] for n in args[2:]] or sorted(p.parent for p in (ROOT / "parts" / "Murata").glob("*/catalog.csv"))
            bad = n = gone = 0
            for d in folders:
                rows = read_catalog(d / "catalog.csv")
                out = differences(rows, export)
                lost = [r.value for r in rows if r.value not in export]
                for line in out:
                    print(line)
                for pn in lost:
                    print(f"{pn}: not in the export")
                bad, n, gone = bad + len(out), n + len(rows), gone + len(lost)
            print(f"{'FAIL' if bad else 'PASS'}: {n} catalog rows, {bad} differences, {gone} not in the export")
            return 1 if bad else 0
    except (ValueError, KeyError, OSError) as e:
        print(f"FAIL: {e}")
        return 1
    print(__doc__.strip())
    return 2


if __name__ == "__main__":
    sys.exit(main())
