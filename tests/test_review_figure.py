"""Curve rows: the review sheet shows the cited figure, found by its label as a whole word."""
from eda import review as R


def _line(text, y0=100.0):
    x, words = 50.0, []
    for w in text.split():
        words.append((x, y0, x + 6 * len(w), y0 + 10, w))
        x += 6 * len(w) + 4
    return {"words": words, "y0": y0, "y1": y0 + 10}


def test_figure_title_from_cite():
    assert R.figure_title("DS p.9, Diagram 9 Typ. drain-source on resistance (figure), curve") == "Diagram 9"
    assert R.figure_title("DS p.12, Figure 6-3. Efficiency") == "Figure 6-3"
    assert R.figure_title("DS p.3, Table 2, RDS(on)") is None


def test_figure_line_whole_word():
    lines = [_line("Diagram 90: Other"), _line("Diagram 9: Typ. drain-source on resistance Diagram 10: Normalized", 200)]
    assert R.figure_line(lines, "Diagram 9") == 1
    assert R.figure_line(lines, "Diagram 10") == 1
    assert R.figure_line(lines, "Diagram 11") is None


def test_row_match_figure_is_by_eye():
    assert R.row_match({"typ": 6.86}, {"found": "figure", "more": False, "text": "Diagram 9", "differs": []}) == "BY EYE: curve reading"


def test_curve_x_is_last_condition_number():
    assert R.curve_x("ID = f(VDS), TC = 125 degC, D = 0; tp = 100 ms; VDS = 12 V") == 12.0
    assert R.curve_x("RDS(on) = f(VGS), ID = 50 A; parameter Tj = 175 degC; VGS = 8.24 V") == 8.24
    assert R.curve_x("no numbers") is None


def test_circle_draws_ring_only():
    from eda import sheet as S
    img = S.blank(40, 40)
    S.circle(img, 20, 20, 9, t=2)
    w, _, px = img
    at = lambda x, y: bytes(px[(y * w + x) * 3:(y * w + x) * 3 + 3])  # noqa: E731
    assert at(20, 20) == bytes(S.WHITE) and at(29, 20) == bytes(S.RED) and at(20, 11) == bytes(S.RED)


def test_row_named_by_part_number_in_cite():
    lines = [_line("SMBJ8.5A SMBJ8.5CA KT AT 8.5 9.44 10.40 1 14.4 41.7 20 0.066 X"),
             _line("SMBJ43A SMBJ43CA MT CT 43.0 47.80 52.80 1 69.4 8.7 1 0.100 X", 200)]
    row = {"symbol": "aT", "max": 0.100, "cite": "DS p.2, Electrical Characteristics, SMBJ43A row, Maximum Temperature coefficient"}
    assert [i for i, _ in R.find_row_lines(lines, row)] == [1]
