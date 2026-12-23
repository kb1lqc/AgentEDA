"""HighSideSwitchMonitor: every requirement has a function, and every margin is >= 0."""

import pytest

from eda import report

from . import analysis as A

HERE = A.HERE
RESULTS = {r["id"]: r for r in report.evaluate(HERE)}


@pytest.mark.parametrize("rid", sorted(RESULTS))
def test_margin(rid):
    assert RESULTS[rid]["margin"].min >= 0, f"{rid}: {RESULTS[rid]['statement']}"


def test_every_requirement_has_a_function():
    assert all(hasattr(A, report.fn_name(r["id"])) for r in report.requirements(HERE))
