"""eda.extract.curves on a drawn graph with known curves."""

import math

import pytest

from eda.extract import curves
from eda.sheet import _pdf

X0, Y0, W, H = 100, 100, 200, 150  # the frame, PDF points from the bottom left


def graph(tmp_path, log_y, labels, curve):
    ops = ["0.7 G 0.5 w"]
    ops += [f"{X0 + W * i / 5:.3f} {Y0} m {X0 + W * i / 5:.3f} {Y0 + H} l S" for i in range(6)]
    marks = [(d, k) for d in range(3) for k in range(1, 10)] + [(3, 1)] if log_y else [(i, 1) for i in range(4)]
    ys = [H * (d + math.log10(k)) / 3 for d, k in marks]
    ops += [f"{X0} {Y0 + y:.3f} m {X0 + W} {Y0 + y:.3f} l S" for y in ys]
    ops.append("0 g BT /F1 8 Tf 1 0 0 1 100 300 Tm (Diagram 1: test) Tj ET")
    for i in range(6):
        ops.append(f"BT /F1 8 Tf 1 0 0 1 {X0 + W * i / 5 - (4.45 if i else 2.22):.2f} {Y0 - 12} Tm ({i * 10}) Tj ET")
    for i, t in enumerate(labels):
        y = Y0 + H * i / 3 - 3
        if log_y:  # 10 and a raised exponent
            ops.append(f"BT /F1 8 Tf 1 0 0 1 {X0 - 20} {y:.2f} Tm (10) Tj ET BT /F1 5 Tf 1 0 0 1 {X0 - 10.5} {y + 5:.2f} Tm ({t}) Tj ET")
        else:
            ops.append(f"BT /F1 8 Tf 1 0 0 1 {X0 - 16} {y:.2f} Tm ({t}) Tj ET")
    pts = [(X0 + W * i / 40, Y0 + H * curve(50 * i / 40)) for i in range(41)]
    ops.append("0 G 1.5 w " + " ".join(f"{x:.3f} {y:.3f} {'l' if i else 'm'}" for i, (x, y) in enumerate(pts)) + " S")
    f = tmp_path / "g.pdf"
    f.write_bytes(_pdf(400, 400, "\n".join(ops).encode()))
    return curves.graphs(str(f), 1)


def test_a_linear_graph(tmp_path):
    (g,) = graph(tmp_path, False, ["0", "20", "40", "60"], lambda x: x / 60)  # y = x
    assert g["why"] == "" and g["caption"].startswith("Diagram 1") and len(g["curves"]) == 1
    for x in (5, 25, 33.3):
        assert curves.at(g, g["curves"][0], x) == [pytest.approx(x, abs=0.05)]
    assert curves.at(g, g["curves"][0], 60) == []


def test_exponents_that_lost_their_minus_are_put_right_by_the_scale(tmp_path):
    (g,) = graph(tmp_path, True, ["2", "1", "0", "1"], lambda x: x / 50)  # printed 10^-2, 10^-1, 10^0, 10^1
    assert g["why"] == "" and g["y"][2]
    assert curves.at(g, g["curves"][0], 25) == [pytest.approx(10**-0.5, rel=0.005)]


def test_labels_on_no_scale_are_not_read(tmp_path):
    (g,) = graph(tmp_path, False, ["0", "20", "45", "60"], lambda x: x / 60)
    assert "y axis" in g["why"]
