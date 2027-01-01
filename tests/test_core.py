"""units, param, wca and sensitivity."""

import pytest

from eda.param import Param
from eda.units import eng, to_si
from eda.wca import sensitivity, wca


def test_units():
    assert to_si(5.49, "kohm") == (5490.0, "ohm")
    assert to_si(0.090, "in") == (0.002286, "m")
    assert to_si(0.5, "%") == (0.005, "1")
    assert to_si(2, "V/us") == (2e6, "V/s")
    assert eng(5490, "ohm") == "5.49 kohm"
    with pytest.raises(ValueError):
        to_si(1, "furlong")


def test_wca_corners():
    r = wca(lambda a, b: a / b, a=Param.tol(10, 0.1, "V"), b=Param(min=1, typ=2, max=4))
    assert (r.min, r.typ, r.max) == pytest.approx((9 / 4, 5, 11))


def test_wca_needs_bounds():
    with pytest.raises(ValueError, match="no max"):
        wca(lambda a: a, a=Param(min=1))


def test_sensitivity_ranks_inputs():
    s = sensitivity(lambda a, b, c: a + 10 * b + c, a=Param(min=0, typ=1, max=2), b=Param(min=0, typ=1, max=2), c=3.0)
    assert list(s) == ["b", "a", "c"]
    assert s == pytest.approx({"b": 20, "a": 2, "c": 0})


def test_sensitivity_bound_only_uses_midpoint():
    s = sensitivity(lambda a, b: a * b, a=Param(min=1, max=3), b=Param(min=-1, max=1))
    assert s["b"] == pytest.approx(4)  # a held at the midpoint 2
    assert s["a"] == pytest.approx(0)  # b held at the midpoint 0


def test_a_data_rate_takes_prefixes():
    from eda.units import eng, to_si
    assert to_si(100.0, "Mbit/s") == (1e8, "bit/s")
    assert eng(1e7, "bit/s") == "10 Mbit/s"
