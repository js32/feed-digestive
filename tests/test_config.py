"""Einstellungen: Profile (PRESET), ARTICLES, Datenschutz-Voreinstellung."""
import pytest

from app.config import PRESETS, Settings


def test_defaults(settings):
    assert settings.prefilter == "none" and not settings.embeddings and settings.preset == ""


@pytest.mark.parametrize("name", list(PRESETS))
def test_presets_apply(env, name):
    env.setenv("PRESET", name)
    s = Settings.from_env()
    assert s.preset == name
    assert s.prefilter == PRESETS[name]["PREFILTER"]


def test_explicit_setting_beats_preset(env):
    env.setenv("PRESET", "laya")
    env.setenv("LAYA_MODEL", "auto")
    s = Settings.from_env()
    assert s.prefilter == "laya" and s.laya_model == "auto"


def test_preset_does_not_leak(env):
    env.setenv("PRESET", "api-only")
    Settings.from_env()
    env.delenv("PRESET")
    assert Settings.from_env().max_entries == 400


def test_unknown_preset(env):
    env.setenv("PRESET", "turbo")
    with pytest.raises(SystemExit, match="turbo"):
        Settings.from_env()


@pytest.mark.parametrize("value,top,min_items", [("8-10", 10, 7), ("10", 10, 9), ("3-5", 5, 3)])
def test_articles(env, value, top, min_items):
    env.setenv("ARTICLES", value)
    s = Settings.from_env()
    assert (s.top_n, s.min_items) == (top, min_items)


@pytest.mark.parametrize("value", ["10-8", "zehn", "0", "0-0"])
def test_articles_invalid(env, value):
    env.setenv("ARTICLES", value)
    with pytest.raises(SystemExit):
        Settings.from_env()


def test_privacy_strict_changes_defaults_only(env):
    env.setenv("PRIVACY", "strict")
    s = Settings.from_env()
    assert s.examples_in_prompt == 0 and s.summary_profile == "lean" and not s.use_starred
    env.setenv("EXAMPLES_IN_PROMPT", "20")
    assert Settings.from_env().examples_in_prompt == 20


def test_models_line(monkeypatch):
    from app.config import Settings
    s = Settings(scoring_provider="mistral", scoring_model="mistral-small-latest",
                 summary_provider="mistral", summary_model="mistral-large-2512")
    assert s.models_line() == ("Modelle: Bewertung mistral:mistral-small-latest, "
                               "Auszüge mistral:mistral-large-2512")
    s.scoring_provider = "none"
    assert "Bewertung Laya-Wert (kein LLM)" in s.models_line()


def test_stale_keys(env):
    from app.config import Settings, stale_keys
    assert stale_keys() == []
    env.setenv("LAYA_VERSION", "0.5.3")
    env.setenv("STAR_POLL_MINUTES", "5")
    env.setenv("TOP_N", "12")
    notes = stale_keys()
    assert any(n.startswith("LAYA_VERSION") for n in notes) and any(n.startswith("STAR_POLL_MINUTES") for n in notes)
    assert any(n.startswith("TOP_N gilt noch") for n in notes)
    assert Settings.from_env().top_n == 12  # ohne ARTICLES gilt TOP_N weiter
    env.setenv("ARTICLES", "5-8")
    assert Settings.from_env().top_n == 8
    assert any(n.startswith("TOP_N wird ignoriert") for n in stale_keys())


def test_summary_falls_back_to_scoring(env):
    from app.config import Settings
    env.delenv("SUMMARY_PROVIDER")
    env.delenv("SUMMARY_MODEL")
    s = Settings.from_env()
    assert (s.summary_provider, s.summary_model) == ("mistral", "small")
    env.setenv("SUMMARY_MODEL", "large")  # nur das Modell: Anbieter bleibt wie bisher (Standard anthropic)
    s = Settings.from_env()
    assert (s.summary_provider, s.summary_model) == ("anthropic", "large")


def test_embeddings_default_follows_image(env, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "_installed", lambda m: True)
    assert config.Settings.from_env().embeddings is True
    env.setenv("EMBEDDINGS", "false")
    assert config.Settings.from_env().embeddings is False
    monkeypatch.setattr(config, "_installed", lambda m: False)
    env.delenv("EMBEDDINGS")
    assert config.Settings.from_env().embeddings is False


def test_articles_zero_minimum_never_tops_up(env):
    from app.config import Settings
    env.setenv("ARTICLES", "0-10")
    s = Settings.from_env()
    assert (s.min_items, s.top_n) == (0, 10)
    env.setenv("ARTICLES", "6-10")  # entspricht den alten Standardwerten TOP_N=10, MIN_ITEMS=5
    s = Settings.from_env()
    assert (s.min_items, s.top_n) == (5, 10)
