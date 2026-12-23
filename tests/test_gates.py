"""eda.gates runs what pytest and the four gates run, and a failure is not lost."""

from eda import gates, step
from eda.part import ROOT


def test_every_test_file_is_a_gate():
    names = {f.relative_to(ROOT).as_posix() for f in gates.test_files()}
    want = {f.relative_to(ROOT).as_posix() for d in ("tests", "blocks") for f in (ROOT / d).rglob("test_*.py")}
    assert names == want and "tests/test_gates.py" in names


def test_a_failing_gate_fails_with_its_output():
    name, ok, last, _, out = gates.run("x", ["-c", "print('why'); print('FAIL: x'); raise SystemExit(1)"])
    assert not ok and last == "FAIL: x" and "why" in out
    assert gates.run("y", ["-c", "print('PASS')"])[1]


def test_the_3d_models_are_a_gate(monkeypatch, capsys):
    assert ("eda.step", ["-m", "eda.step"]) in gates.CHECKS
    monkeypatch.setattr(step, "check", lambda d: ("DIFF", None, ["height"]))
    assert step.main([]) == 1 and "FAIL: 0 OK" in capsys.readouterr().out
