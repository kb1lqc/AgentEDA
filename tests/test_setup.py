"""eda.setup: every program a script starts is listed, and a missing needed one fails the check."""

import re
from pathlib import Path

from eda import setup

ROOT = Path(__file__).resolve().parent.parent
STARTS = re.compile(r'(?:subprocess\.(?:run|Popen|check_output|call)|\brun|shutil\.which)\(\[?\s*"([a-z][a-z0-9_-]*)"')


def test_every_program_a_script_starts_is_listed():
    started = {m for f in (ROOT / "eda").rglob("*.py") if f.name != "setup.py" for m in STARTS.findall(f.read_text())}  # setup starts apt-get to install them
    listed = {t[0] for t in setup.TOOLS}
    assert started, "the pattern found no program: it no longer matches how scripts start them"
    assert started <= listed, f"not in eda.setup.TOOLS: {sorted(started - listed)}"


def test_a_missing_needed_program_fails(capsys):
    rows = setup.check(which=lambda name: None if name in ("tesseract", "gh") else f"/usr/bin/{name}")
    rows = [(n, needed, p, "" if n != "kicad-cli" else "") for n, needed, p, _ in rows]
    assert setup.report(rows) == 1
    out = capsys.readouterr().out
    assert "MISSING | tesseract | not found" in out and "apt-get install -y tesseract-ocr" in out
    assert "absent | gh |" in out                     # optional: listed, not a failure
    assert "FAIL: 7 of 9 programs here, 1 needed missing" in out
