"""Run every gate at once and print one line each: what must pass before a commit.

    python -m eda.gates
        One pytest process per test file, eda.check, eda.lc status, eda.step, eda.breakpoints --check, eda.contract, then eda.kicad build, as many at a time as the
        machine has processors (at most 4). Prints `<gate> | PASS|FAIL | <its closing line> | <seconds>`; a FAIL is
        followed by that gate's output. Exit code 1 when any gate fails. Nothing is skipped: the test files are found
        the way pytest finds them (testpaths in pyproject.toml), and a file that collects no test fails.
"""

import os
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor

from .part import ROOT

SLOW_FIRST = ("test_HighSideSwitchMonitor.py", "test_examples.py", "test_review.py", "test_kicad.py")
CHECKS = [("eda.check", ["-m", "eda.check"]), ("eda.lc status", ["-m", "eda.lc", "status"]), ("eda.step", ["-m", "eda.step"]),
          ("eda.breakpoints", ["-m", "eda.breakpoints", "--check"]), ("eda.contract", ["-m", "eda.contract"])]
WORKERS = min(4, os.cpu_count() or 1)


def test_files(root=ROOT):
    conf = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    found = {f for d in conf["testpaths"] for pat in ("test_*.py", "*_test.py") for f in (root / d).rglob(pat)}
    rank = {n: i for i, n in enumerate(SLOW_FIRST)}
    return sorted(found, key=lambda f: (rank.get(f.name, len(rank)), str(f)))


def run(name, args, root=ROOT):
    """(name, passed, closing line, seconds, output) of one gate."""
    t = time.time()
    p = subprocess.run([sys.executable, *args], cwd=root, capture_output=True, text=True)
    out = p.stdout + p.stderr
    last = next((ln for ln in reversed(out.splitlines()) if ln.strip()), "no output")
    return name, p.returncode == 0, last.strip("= "), time.time() - t, out


def main(argv=None, root=ROOT):
    if sys.argv[1:] if argv is None else argv:
        print(__doc__)
        return 2
    t = time.time()
    jobs = [(str(f.relative_to(root)), ["-m", "pytest", "-p", "no:cacheprovider", str(f)]) for f in test_files(root)]
    jobs[1:1] = CHECKS
    with ThreadPoolExecutor(WORKERS) as pool:
        done = list(pool.map(lambda j: run(*j, root=root), jobs))
    done.append(run("eda.kicad build", ["-m", "eda.kicad", "build"], root))  # alone: the tests read out/kicad
    for name, ok, last, secs, out in done:
        print(f"{name} | {'PASS' if ok else 'FAIL'} | {last[:120]} | {secs:.1f} s")
        if not ok:
            print("\n".join("    " + ln for ln in out.splitlines()[-60:]))
    bad = sum(not d[1] for d in done)
    print(f"{'FAIL' if bad else 'PASS'}: {len(done)} gates, {bad} failed, {time.time() - t:.0f} s")
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
