"""HighSideSwitchMonitor: every requirement has a function, and every margin is >= 0 except the open items
listed in OPEN (strict xfails: a fix shows as an unexpected pass)."""

import pytest

from eda import report

from . import analysis as A

HERE = A.HERE
RESULTS = {r["id"]: r for r in report.evaluate(HERE)}
OPEN = {  # known FAILs, each an open item
    "GATE-OVERLAP": "OI-GGOOD: V(G_GOOD) max 0.24 V above V(BST-SRC) ON min, accepted residual risk",
}


@pytest.mark.parametrize("rid", [pytest.param(r, marks=pytest.mark.xfail(reason=OPEN[r], strict=True)) if r in OPEN
                                 else r for r in sorted(RESULTS)])
def test_margin(rid):
    assert RESULTS[rid]["margin"].min >= 0, f"{rid}: {RESULTS[rid]['statement']}"


def test_every_requirement_has_a_function():
    assert all(hasattr(A, report.fn_name(r["id"])) for r in report.requirements(HERE))
