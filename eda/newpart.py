"""Start a new part, or record a series part number.

    python -m eda.newpart part <Mfr> <Value> [--datasheet-url <url>] [--datasheet-pdf <pdf>]   (at least one)
        Creates parts/<Mfr>/<Value>/ from the vendor files in docs/vendor/<Value>/ (exactly one .kicad_sym; one
        .kicad_mod, or the one ending -N among several; zero or one .step). component.toml is a template with empty
        values and the [[pin]] skeleton read from the symbol (eda.extract.pins_from_sym: number, name, vendor type;
        function and cite left empty), so `python -m eda.check` rejects it until it is filled from the datasheet.
        With --datasheet-pdf (any path: dragged into Claude Code, in ~/Downloads, or under the repo) the PDF is copied
        to docs/datasheets/<name>.pdf (unsafe characters in the name become "_"; an existing different file of that
        name is a FAIL), indexed (eda.extract.ds_index into out/ds/<Value>/), and every pin name and number is checked
        against the datasheet's Pin Functions table so a pin can be OK instead of UNSURE; datasheet_file records the
        copy. A PDF that is missing or not a PDF is a FAIL; one with no usable text layer is UNSURE (pins unchecked).
        Without --datasheet-url, datasheet_url stays empty (an open item for eda.check).
    python -m eda.newpart std <Series> [<Series> ...]
        Adds the standard set of each series to parts/series_used.toml: every E96 value of a resistor series, and
        for a capacitor series each E12 capacitance that has a C0G +/-5 % and an X7R +/-10 % row at 50 Vdc in its
        catalog.csv. A name that is no such series is a FAIL and nothing is written.
    python -m eda.newpart pn <PN> [<PN> ...]
        Decodes each orderable PN of a series in the library (eda.series.decode) and adds it to
        parts/series_used.toml, the list the KiCad library builds one derived symbol for.

Output: one `item | status | reason` line each, then a summary; exit 1 on any FAIL (then nothing is written). pn and std
add a WARNING line for a part number whose series has a [part] production_status (NRFND: not recommended for new designs).
"""

import contextlib
import io
import re
import shutil
import sys
from pathlib import Path

from . import series
from .extract import ds_index, pins_from_sym
from .part import ROOT, production_warning, read_toml

TEMPLATE = '''# {value}: every value below is EMPTY until filled from the datasheet page images. Never guess a number.

[part]
value           = "{value}"
mpn             = ""   # exact orderable number
manufacturer    = ""   # as printed in the datasheet
description     = ""   # one line
category        = ""   # snake_case kind; must contain a library group word: ic kinds (amplifier, controller, driver, monitor, regulator, ...), mosfet, resistor, capacitor, inductor, connector, diode, or misc_<kind>
package         = ""   # package name and drawing code as printed
datasheet_url   = "{url}"   # recorded, not fetched
datasheet_file  = "{pdf}"   # git-ignored PDF
datasheet_rev   = ""   # document number / revision as printed
datasheet_date  = ""   # YYYY-MM as printed
# production_status = "NRFND" and production_status_cite = "DS p.<n>, ...": only when the datasheet prints it
kicad_symbol    = "{value}.kicad_sym"
kicad_footprint = "{value}.kicad_mod"
step            = "{step}"

# One [[pin]] per package pin, matching the symbol; fill function and cite from the DS pin table.
{pins}
# One [param.<key>] table per datasheet row: name, kind (abs_max|rec_op|electrical|thermal|mechanical),
# scope (25C|full|partial|na), unit, conditions, cite ("DS p.<n>, <table>, <row>"), and min/typ/max or text.
'''
USED = ROOT / "parts" / "series_used.toml"


def new_part(mfr, value, url=None, root=ROOT, pdf=None):
    """(exit code, lines). Copies the vendor files and writes the template; writes nothing on any FAIL
    (the datasheet copy in docs/datasheets/ and the index in out/ are git-ignored and may remain).
    pdf: the datasheet PDF, any path (relative paths are relative to root); it is copied to docs/datasheets/,
    indexed and used to check the pins. url: optional when a PDF is given."""
    items, copies = [], []
    root = Path(root)
    pdf_path = local = None
    if pdf:
        pdf_path = Path(pdf).expanduser()
        pdf_path = pdf_path if pdf_path.is_absolute() else root / pdf_path
        err = ds_index.check_file(str(pdf_path))
        if err:
            items.append(("datasheet", "FAIL", f"{pdf}: {err}"))
        else:
            name = re.sub(r"[^A-Za-z0-9_.+-]", "_", pdf_path.name)
            name = name if name.lower().endswith(".pdf") else name + ".pdf"
            local = root / "docs" / "datasheets" / name
            if local.exists() and local.resolve() != pdf_path.resolve() and local.read_bytes() != pdf_path.read_bytes():
                items.append(("datasheet", "FAIL", f"docs/datasheets/{name} already exists with different content"))
    if not url and not pdf:
        items.append(("datasheet_url", "FAIL", "give --datasheet-url or --datasheet-pdf"))
    elif url and (not re.match(r"^https?://\S+$", url) or '"' in url):
        items.append(("datasheet_url", "FAIL", "not http(s)"))
    url = url or ""
    if any(not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.+-]*$", n) for n in (mfr, value)):
        items.append(("name", "FAIL", f"not plain directory names: {mfr!r}, {value!r}"))
    dest, vend = root / "parts" / mfr / value, root / "docs" / "vendor" / value
    if dest.exists():
        items.append(("directory", "FAIL", f"{dest.relative_to(root)} already exists"))
    if not vend.is_dir():
        items.append(("vendor", "FAIL", f"missing: docs/vendor/{value}/ (put the vendor .kicad_sym, .kicad_mod and .step there first)"))
    files = [] if items else sorted(p for p in vend.rglob("*") if p.is_file())
    for kind, suffixes, dst in (("symbol", (".kicad_sym",), ".kicad_sym"), ("footprint", (".kicad_mod",), ".kicad_mod"),
                                ("step", (".step", ".stp"), ".step")) if files else ():
        found = [p for p in files if p.suffix.lower() in suffixes]
        if kind == "footprint" and len(found) > 1:
            found = [p for p in found if p.stem.endswith("-N")] or found
        if len(found) == 1:
            items.append((kind, "OK", f"{found[0].relative_to(root)} -> {value}{dst}"))
            copies.append((found[0], value + dst))
        elif not found and kind == "step":
            items.append((kind, "UNSURE", 'no STEP: step = "none"; eda.intake fill draws one from the datasheet sizes'))
        else:
            items.append((kind, "FAIL", "ambiguous: " + ", ".join(p.name for p in found) if found else "missing"))
    if vend.is_dir() and not files and not items:
        items.append(("vendor", "FAIL", f"docs/vendor/{value}/ is empty"))
    pins = ""
    sym = next((src for src, dst in copies if dst.endswith(".kicad_sym")), None)
    if sym and not any(s == "FAIL" for _, s, _ in items):
        index = None
        if pdf_path:
            copied = local.resolve() != pdf_path.resolve()
            if copied:
                local.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(pdf_path, local)
            pdf_path = local
            out_dir = root / "out" / "ds" / value
            with contextlib.redirect_stdout(io.StringIO()) as log:
                rc = ds_index.main([str(pdf_path), "--out", str(out_dir)])
            summary = [ln for ln in log.getvalue().splitlines() if ln.startswith(("summary:", "DOCUMENT:"))]
            index = str(out_dir / "index.json") if rc == 0 else None
            items.append(("datasheet", "OK" if rc == 0 else "UNSURE",
                          f"{'copied and ' if copied else ''}indexed {local.relative_to(root).as_posix()}: "
                          f"{summary[-1] if summary else 'no summary'}" if rc == 0 else
                          f"not indexed ({summary[0] if summary else 'failed'}); pins unchecked"))
        found, head, fatal = pins_from_sym.run(str(sym), index, pdf=str(pdf_path) if index else None)
        pins, c = pins_from_sym.render(found, head, fatal)
        status = "FAIL" if c.get("FAIL") else "UNSURE" if c.get("UNSURE") else "OK"
        items.append(("pins", status, f"{c.get('OK', 0)} OK, {c.get('UNSURE', 0)} UNSURE, {c.get('FAIL', 0)} FAIL "
                                      "from the symbol; fill function and cite from the DS pin table"))
    if not any(s == "FAIL" for _, s, _ in items):
        dest.mkdir(parents=True)
        step = f"{value}.step" if any(d.endswith(".step") for _, d in copies) else "none"
        shown = local.relative_to(root).as_posix() if local else "docs/datasheets/<file>.pdf"
        (dest / "component.toml").write_text(TEMPLATE.format(value=value, url=url, step=step, pins=pins, pdf=shown))
        for src, name in copies:
            shutil.copyfile(src, dest / name)
        from .lc import Item, start
        start(Item(dest), reason="python -m eda.newpart")
        items.append(("component.toml", "OK", "template written; eda.check rejects it until filled"))
        items.append(("lifecycle.toml", "OK", "rev 1 Draft"))
    fails = sum(s == "FAIL" for _, s, _ in items)
    lines = [f"{i} | {s} | {r}" for i, s, r in sorted(items)]
    return int(bool(fails)), lines + [f"{'FAIL' if fails else 'PASS'}: newpart {mfr}/{value}, {fails} FAIL"]


def read_used(path=USED):
    """{pn: "<Mfr>/<Series>"} from parts/series_used.toml."""
    return {e["pn"]: e["series"] for e in read_toml(path).get("part", [])} if path.exists() else {}


def write_used(used, path=USED):
    body = "".join(f'\n[[part]]\npn = "{pn}"\nseries = "{s}"\n' for pn, s in sorted(used.items()))
    path.write_text("# Series part numbers used in designs; the KiCad library builds one derived symbol each.\n"
                    "# Written by `python -m eda.newpart pn <PN>`.\n" + body)


def _warning(item, info):
    text = production_warning(info)
    return [f"{item} | WARNING | {text}"] if text else []


def add_pns(pns, root=ROOT):
    """(exit code, lines): decode every PN, then add them all (none on any FAIL)."""
    used, lines, warnings, fails = read_used(root / "parts" / "series_used.toml"), [], [], 0
    for pn in pns:
        try:
            d = series.decode(pn, root)
        except ValueError as e:
            lines.append(f"{pn} | FAIL | {e}")
            fails += 1
            continue
        if d.row is None:
            what = f"{d.value:g} ohm" + (f", tolerance code {d.code}" if d.code else "")
        else:
            what = f"{d.row.capacitance} {d.row.tolerance} {d.row.rated_voltage} {d.row.dielectric}"
        lines.append(f"{d.pn} | OK | {d.folder.parent.name}/{d.series}: {what}")
        used[d.pn] = f"{d.folder.parent.name}/{d.series}"
        warnings += _warning(d.pn, read_toml(d.folder / "component.toml").get("part", {}))
    if not fails:
        write_used(used, root / "parts" / "series_used.toml")
        lines += warnings
    return int(bool(fails)), lines + [f"{'FAIL' if fails else 'PASS'}: {len(pns)} part numbers, {fails} FAIL"]


def std_pns(series_names, root=ROOT):
    """(exit code, lines): the standard set of each named series (E96 resistors; E12 C0G and X7R capacitors) added to
    parts/series_used.toml. A name that is not a resistor or capacitor series is a FAIL and nothing is written."""
    from .part import part_dirs
    dirs = {d.name: d for d in part_dirs(root)}
    new, lines, warnings, fails = {}, [], [], 0
    for name in series_names:
        d = dirs.get(name)
        info = read_toml(d / "component.toml").get("part", {}) if d else {}
        try:
            pns = series.standard_pns(d, info) if d else None
            if pns is None:
                raise ValueError(f"{name}: no such series in parts/")
        except ValueError as e:
            lines.append(f"{name} | FAIL | {e}")
            fails += 1
            continue
        for pn in pns:
            new[pn] = f"{d.parent.name}/{d.name}"
        lines.append(f"{name} | OK | {len(pns)} part numbers")
        warnings += _warning(name, info)
    path = root / "parts" / "series_used.toml"
    used = read_used(path)
    added = sum(pn not in used for pn in new)
    if not fails:
        write_used({**used, **new}, path)
        lines += warnings
    return int(bool(fails)), lines + [f"{'FAIL' if fails else 'PASS'}: std {len(series_names)} series, "
                                      f"{added} part numbers added, {len(new) - added} already listed"]


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["pn"] and len(args) > 1:
        rc, lines = add_pns(args[1:])
    elif args[:1] == ["std"] and len(args) > 1:
        rc, lines = std_pns(args[1:])
    elif args[:1] == ["part"] and len(args) >= 5 and len(args) % 2 == 1 and all(
            args[i] in ("--datasheet-url", "--datasheet-pdf") for i in range(3, len(args), 2)) and len(
            {args[i] for i in range(3, len(args), 2)}) == (len(args) - 3) // 2:
        opts = {args[i]: args[i + 1] for i in range(3, len(args), 2)}
        rc, lines = new_part(args[1], args[2], opts.get("--datasheet-url"), pdf=opts.get("--datasheet-pdf"))
    else:
        print(__doc__)
        return 2
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    sys.exit(main())
