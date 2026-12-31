"""Laya-Fragen im Dashboard: Fassung in data/, Wortlaut-Änderung meldet Neubewertung, Konflikt, zurücksetzen."""
import json

import pytest

from app import auth, laya_catalog
from tests.test_settings_ui import _login, web  # noqa: F401 – Fixture

SPEC = {"topics": {"ai": {"label": "KI", "weight": 1.0, "question": "Is it about AI?"},
                   "lead": {"label": "Leadership", "weight": 0.6, "question": "Is it about leading?"}},
        "depth": {"question": "How deep?", "levels": ["shallow", "deep"]},
        "penalties": {"news": {"label": "Tagesnachricht", "question": "Is it news?"}}}


@pytest.fixture
def spec_file(settings):
    p = settings.config_dir / "laya_questions.json"
    p.write_text(json.dumps(SPEC))
    return p


def test_weight_change_keeps_answers_question_change_rerates(settings, spec_file):
    d = laya_catalog.describe(settings)
    assert d["source"] == "config" and [t["label"] for t in d["topics"]] == ["KI", "Leadership"]
    assert laya_catalog.save(settings, {"topics": [{"key": "lead", "label": "Führung", "question": "Is it about leading?",
                                                    "weight": "0.9"}]}, d["base"]) is False
    assert settings.laya_questions_file == settings.data_dir / "laya_questions.json"
    saved = json.loads(settings.laya_questions_file.read_text())
    assert saved["topics"]["lead"] == {"label": "Führung", "weight": 0.9, "question": "Is it about leading?"}
    assert saved["depth"] == SPEC["depth"]                       # Rest bleibt unangetastet
    assert json.loads(spec_file.read_text()) == SPEC             # config/ bleibt unberührt
    d = laya_catalog.describe(settings)
    assert laya_catalog.save(settings, {"penalties": [{"key": "news", "label": "Tagesnachricht",
                                                       "question": "Is it a news report?"}]}, d["base"]) is True
    assert len(list((settings.data_dir / laya_catalog.HISTORY).iterdir())) == 2


def test_conflict_and_validation(settings, spec_file):
    with pytest.raises(laya_catalog.Conflict):
        laya_catalog.save(settings, {}, "veraltet")
    base = laya_catalog.describe(settings)["base"]
    for bad in ({"key": "nope", "label": "x", "question": "y"}, {"key": "ai", "label": "", "question": "y"},
                {"key": "ai", "label": "KI", "question": "y", "weight": 9}):
        with pytest.raises(laya_catalog.Invalid):
            laya_catalog.save(settings, {"topics": [bad]}, base)


def test_reset_back_to_config(settings, spec_file):
    d = laya_catalog.describe(settings)
    laya_catalog.save(settings, {"topics": [{"key": "ai", "label": "AI", "question": "Is it about AI?"}]}, d["base"])
    laya_catalog.reset(settings, laya_catalog.describe(settings)["base"])
    assert laya_catalog.describe(settings)["source"] == "config"


def test_endpoint_requires_login_and_csrf(web, spec_file):  # noqa: F811
    c, s = web
    assert c.get("/tok/status/laya-questions.json").status_code == 401
    _login(c, s)
    data = c.get("/tok/status/laya-questions.json").json()
    assert data["editable"] and data["source"] == "config"
    body = {"action": "save", "base": data["base"],
            "changes": {"topics": [{"key": "ai", "label": "KI", "question": "Is it mainly about AI?", "weight": 1}]}}
    assert c.post("/tok/status/laya-questions", json=body).status_code == 403  # ohne CSRF
    r = c.post("/tok/status/laya-questions", json=body, headers={"X-CSRF-Token": data["csrf"]})
    assert r.status_code == 200 and r.json()["rerate"] is True and r.json()["source"] == "editor"
