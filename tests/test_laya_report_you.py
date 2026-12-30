"""laya-report: sagen Laya und LLM deine Klicks voraus?"""
from app.laya_report import _auc, you_section


def test_auc():
    assert _auc([3, 4], [1, 2]) == 1.0
    assert _auc([1], [1]) == 0.5
    assert _auc([], [1]) is None


def _row(score, pre, pos, shown=True):
    return {"score": score, "prefilter": pre, "_pos": pos, "shown": shown}


def test_you_section_compares_llm_and_laya():
    rows = ([_row(8, 3, True) for _ in range(6)] + [_row(4, 5, False) for _ in range(6)]
            + [_row(1, 9, False, shown=False) for _ in range(50)])  # nie gezeigt: zählt nicht
    text = "\n".join(you_section(rows))
    assert "LLM-Bewertung: 1.00" in text and "Laya-Wert:     0.00" in text
    assert "6 angeklickt/gesternt, 6 gezeigt ohne Klick" in text
    assert "Laya ans LLM anzugleichen ist der richtige Weg" in text


def test_you_section_too_little_data():
    assert "zu wenig Daten" in "\n".join(you_section([_row(8, 3, True)]))
