"""Rebuild Fixture.net and parts.lock: a real KiCad netlist export of a board with two HighSideSwitchMonitor instances, /SW1/ and /SW2/.

    .venv/bin/python tests/fixtures/netlist/make_fixture.py     needs kicad-cli; run it after a part or connection of the block changes

The board sheet exists only while this runs. References are 100 + n on /SW1/ and 200 + n on /SW2/. The ports are left open on
the board, so each instance keeps its own net names."""

import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from eda import netcheck  # noqa: E402
from eda.readme import ports  # noqa: E402

BLOCK = "HighSideSwitchMonitor"


def uid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"agenteda/fixture/{name}"))


def child(text, sheets):
    """The block sheet with a reference per instance instead of the ones of the standalone sheet."""
    def refs(m):
        letter, n = re.fullmatch(r"([A-Z]+)(\d+)", re.search(r'\(reference "([^"]+)"\)', m[0])[1]).groups()
        paths = "".join(f'(path "/{uid("root")}/{uid(s)}" (reference "{letter}{base + int(n)}") (unit 1))' for s, base in sheets.items())
        return f'(instances (project "Fixture" {paths}))'
    return re.sub(r"\(instances\s*\(project .*?\n\t\t\)", refs, text, flags=re.S)


def board(names, sheets):
    font = "(effects (font (size 1.27 1.27)))"
    out = []
    for k, s in enumerate(sheets):
        x, y, h = 50 + 80 * k, 50, 2.54 * (len(names) + 1)
        pins = "".join(f'(pin "{n}" bidirectional (at {x} {y + 2.54 * (i + 1):.2f} 180) {font} (uuid "{uid(s + n)}"))' for i, n in enumerate(names))
        out.append(f'(sheet (at {x} {y}) (size 40 {h:.2f}) (stroke (width 0.1524) (type solid)) (fill (color 0 0 0 0)) (uuid "{uid(s)}") '
                   f'(property "Sheetname" "{s}" (at {x} {y - 1} 0) {font}) (property "Sheetfile" "{BLOCK}.kicad_sch" (at {x} {y + h + 1:.2f} 0) {font}) '
                   f'{pins} (instances (project "Fixture" (path "/{uid("root")}" (page "{k + 2}")))))')
    return (f'(kicad_sch (version 20260306) (generator "make_fixture") (generator_version "10.0") (uuid "{uid("root")}") (paper "A3") '
            f'(title_block (title "Fixture")) (lib_symbols) {" ".join(out)} (sheet_instances (path "/" (page "1"))))\n')


def main():
    if not shutil.which("kicad-cli"):
        print("FAIL: needs kicad-cli")
        return 1
    text, sheets = (ROOT / "blocks" / BLOCK / f"{BLOCK}.kicad_sch").read_text(encoding="utf-8"), {"SW1": 100, "SW2": 200}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / f"{BLOCK}.kicad_sch").write_text(child(text, sheets), encoding="utf-8")
        (d / "Fixture.kicad_sch").write_text(board(ports(text), sheets), encoding="utf-8")
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "Fixture.kicad_sch", "-o", "Fixture.net"],
                       cwd=d, check=True, capture_output=True)
        net = (d / "Fixture.net").read_text(encoding="utf-8").replace(f"{tmp}/", "")
    (HERE / "Fixture.net").write_text(re.sub(r'\(date "\d{4}-\d\d-\d\dT[^"]*"\)', '(date "")', net, count=1), encoding="utf-8")
    return netcheck.main([str(HERE / "Fixture.net"), "--lock", str(HERE / "parts.lock")])


if __name__ == "__main__":
    sys.exit(main())
