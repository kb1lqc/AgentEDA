"""The programs AgentEDA's scripts start, whether each is here, and how to get it.

    python -m eda.setup
        One line per program: `ok`, `MISSING` (needed: the scripts named fail without it) or `absent` (optional), what uses
        it and, when it is not here, how to install it. Exits 1 when a needed program is missing.
    python -m eda.setup --install
        On a Linux machine with apt-get, run as root (a cloud session's container), installs the missing needed programs'
        packages, then checks again. KiCad is left out (its PPA download is large: /setup does it); nothing is installed on a Mac.

The list is every program a script in eda/ starts (tests/test_setup.py fails when a script starts one it does not name).
"""

import platform
import re
import shutil
import subprocess
import sys

# (program, needed, apt package, brew package, what uses it)
TOOLS = (
    ("pdftotext", True, "poppler-utils", "poppler", "datasheet text: eda.extract.*, eda.review, eda.intake"),
    ("pdftoppm", True, "poppler-utils", "poppler", "page images: review sheets, eda.extract.*"),
    ("pdftocairo", True, "poppler-utils", "poppler", "vector drawings: eda.extract.curves, eda.extract.landdraw"),
    ("pdfinfo", True, "poppler-utils", "poppler", "page counts and sizes: eda.extract.ds_index, table_xcheck"),
    ("tesseract", True, "tesseract-ocr", "tesseract", "land drawings that are pictures: eda.extract.drawing_ocr, footprint sheets"),
    ("git", True, "git", "git", "eda.lc, eda.board"),
    ("kicad-cli", False, None, None, "KiCad 10: block figures, netlists, the library load check (/setup installs it)"),
    ("gh", False, "gh", "gh", "a board's own repository: eda.board repo"),
    ("node", False, "nodejs", "node", "Murata SimSurfing download, only when the engineer asks: eda.simsurfing fetch (with playwright)"),
)


def check(which=shutil.which):
    """[(program, needed, path or None, note)]: kicad-cli's note says when it is not KiCad 10."""
    out = []
    for name, needed, *_ in TOOLS:
        path = which(name)
        note = ""
        if path and name == "kicad-cli":
            try:
                r = subprocess.run([path, "version"], capture_output=True, text=True, timeout=60)
            except (OSError, subprocess.TimeoutExpired) as e:
                out.append((name, needed, path, f"does not run ({e.__class__.__name__})"))
                continue
            v = re.search(r"(\d+)\.\d+", r.stdout or "")
            note = "" if v and int(v[1]) >= 10 else f"not KiCad 10 ({(r.stdout or r.stderr).strip()[:40]})"
        out.append((name, needed, path, note))
    return out


def how(name):
    t = next(t for t in TOOLS if t[0] == name)
    if name == "kicad-cli":
        return "cloud: /setup step 5 (kicad PPA); a Mac: install KiCad 10"
    return f"cloud: apt-get install -y {t[2]}; a Mac: brew install {t[3]}"


def report(rows):
    missing = 0
    for name, needed, path, note in rows:
        what = next(t[4] for t in TOOLS if t[0] == name)
        if path and not note:
            print(f"ok | {name} | {path} | {what}")
        else:
            state = "MISSING" if needed else "absent"
            missing += needed
            print(f"{state} | {name} | {note or 'not found'} | {what} | {how(name)}")
    print(("PASS" if not missing else "FAIL") + f": {sum(1 for r in rows if r[2] and not r[3])} of {len(rows)} programs here, {missing} needed missing")
    return 1 if missing else 0


def install(rows):
    """apt-get install the packages of the missing needed programs; (ok, message)."""
    packages = sorted({t[2] for t in TOOLS for name, needed, path, _ in rows if t[0] == name and needed and not path and t[2]})
    if not packages:
        return True, "nothing to install"
    if platform.system() != "Linux" or not shutil.which("apt-get"):
        return False, "not a Linux machine with apt-get: install " + ", ".join(packages) + " yourself"
    cmd = ["apt-get", "install", "-y", "-q", "--no-install-recommends", *packages]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:                                  # a fresh container has no package lists yet
        subprocess.run(["apt-get", "update", "-q"], capture_output=True)
        r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0, ("installed " if r.returncode == 0 else "apt-get failed for ") + ", ".join(packages)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv != ["--install"]:
        print(__doc__)
        return 2
    if argv == ["--install"]:
        ok, msg = install(check())
        print(("PASS: " if ok else "FAIL: ") + msg)
    return report(check())


if __name__ == "__main__":
    sys.exit(main())
