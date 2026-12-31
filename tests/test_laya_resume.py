"""Neubewertung nach geändertem Fragenkatalog: Zwischenstände müssen die neue Fragen-Version tragen,
sonst bewertet Laya nach einem Abbruch – und nach jedem fertigen Lauf – dieselben Artikel noch einmal."""
import json

import pytest

from app import digest as D
from app.config import Settings
from tests.test_laya_versions import QUESTIONS, fake_laya  # noqa: F401
from tests.test_run import FakeLLM, FakeSource


@pytest.fixture
def laya_env(env, monkeypatch, fake_laya):  # noqa: F811
    for k, v in {"SELECT_FROM": "unread", "ARTICLES": "1-1", "EXPLORE_SLOTS": "0", "PREFILTER": "laya",
                 "PREFILTER_KEEP": "2", "PREFILTER_EXPLORE": "0", "LAYA_CHUNK": "2", "EMBEDDINGS": "false",
                 "LAYA_MODEL": "multilingual"}.items():
        env.setenv(k, v)
    s = Settings.from_env()
    (s.config_dir / "interests.md").write_text("## Hohe Priorität\n- Philosophie\n")
    monkeypatch.setattr(D, "make_source", lambda s: FakeSource())
    monkeypatch.setattr(D, "LLM", FakeLLM)
    return s, fake_laya[0]


def write_questions(s, wording):
    q = json.loads(json.dumps(QUESTIONS))
    q["topics"]["phil"]["question"] = wording
    (s.config_dir / "laya_questions.json").write_text(json.dumps(q))


def rated(calls, fn):
    """Wie viele Artikel hat Laya während fn() bewertet?"""
    before = len(calls["requests"])
    fn()
    return len(calls["requests"]) - before


def test_changed_questions_are_rated_once_not_every_run(laya_env):
    s, calls = laya_env
    write_questions(s, "Alter Wortlaut?")
    assert rated(calls, lambda: D.run(s)) == 7
    write_questions(s, "Neuer Wortlaut?")
    assert rated(calls, lambda: D.run(s)) >= 5   # einmal neu bewerten ...
    assert rated(calls, lambda: D.run(s)) == 0   # ... und dann nicht wieder


def test_aborted_run_keeps_finished_chunks(laya_env, monkeypatch):
    s, calls = laya_env
    write_questions(s, "Alter Wortlaut?")
    D.run(s)
    write_questions(s, "Neuer Wortlaut?")
    import sys
    router, real, n = sys.modules["laya"].Router, sys.modules["laya"].Router.predict_batch, {"calls": 0}

    def dies_in_third_chunk(self, requests, **kw):
        n["calls"] += 1
        if n["calls"] == 3:
            raise KeyboardInterrupt
        return real(self, requests, **kw)

    monkeypatch.setattr(router, "predict_batch", dies_in_third_chunk)
    before = len(calls["requests"])
    with pytest.raises(KeyboardInterrupt):
        D.run(s)
    done = len(calls["requests"]) - before
    assert done == 4                              # zwei Blöcke zu je zwei Artikeln
    monkeypatch.setattr(router, "predict_batch", real)
    rest = rated(calls, lambda: D.run(s))
    assert rest <= 6 - done                       # nur der Rest, nicht alles von vorn


def test_time_limit_stops_and_next_run_continues(laya_env, monkeypatch):
    s, calls = laya_env
    write_questions(s, "Alter Wortlaut?")
    D.run(s)
    write_questions(s, "Neuer Wortlaut?")
    import time as _time
    from app import laya_filter
    real_clock = _time.monotonic
    clock = {"t": 0.0}

    def tick():  # jeder Blick auf die Uhr: eine Stunde später
        clock["t"] += 3600
        return clock["t"]
    monkeypatch.setattr(laya_filter.time, "monotonic", tick)
    monkeypatch.setenv("LAYA_MAX_HOURS", "1.5")
    limited = Settings.from_env()
    first = rated(calls, lambda: D.run(limited))
    assert 0 < first < 6                         # nach der Zeitgrenze aufgehört ...
    monkeypatch.setattr(laya_filter.time, "monotonic", real_clock)
    rest = rated(calls, lambda: D.run(Settings.from_env()))
    assert 0 < rest <= 7 - first                 # ... und im nächsten Lauf nur der Rest
    assert rated(calls, lambda: D.run(Settings.from_env())) == 0
