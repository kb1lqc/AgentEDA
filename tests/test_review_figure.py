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
