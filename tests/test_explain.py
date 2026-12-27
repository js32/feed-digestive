"""„Warum steht das hier?“ und das Interessen-Thema für die Themenfeeds."""
from app.digest import explain, interest_topic, select


def _item(i, score, topic="x", feed=None, **extra):
    return {"id": str(i), "title": f"T{i}", "feed": feed or f"f{i}", "feed_id": feed or f"f{i}", "score": score,
            "score_topic": topic, "text": "x" * 100, **extra}


def test_select_records_how_an_item_got_in():
    items = [_item(i, 9, "ki") for i in range(4)] + [_item(10, 5, "philosophie"), _item(11, 4, "garten")]
    chosen = select(items, top_n=6, min_score=6, min_items=6, floor_score=3, max_per_topic=3)
    via = {it["id"]: it["selected_via"] for it in chosen}
    assert via["0"] == "score" and via["10"] == "variety" and via["11"] == "filler"


def test_explain_lists_reasons(settings):
    settings.prefilter = "laya"
    it = _item(1, 8, score_why="tiefe Analyse", prefilter=6.24, prefilter_via="topic:Philosophie",
               prefilter_why="Thema: Philosophie (0.70), Tiefe 0.62", selected_via="score",
               similar_to="Ein Stern-Titel", similar_sim=0.61)
    reasons = {r["label"]: r for r in explain(it, settings, "Philosophie")}
    assert list(reasons) == ["Auswahl", "Note", "Thema", "Vorauswahl (Laya)", "Stern-Ähnlichkeit"]
    assert reasons["Note"]["text"] == "8/10 – tiefe Analyse" and reasons["Note"]["value"] == 8.0
    assert "Mindestplatz für das Thema Philosophie" in reasons["Vorauswahl (Laya)"]["text"]
    assert reasons["Stern-Ähnlichkeit"]["value"] == 6.1


def test_explain_special_cases(settings):
    assert "Zufallsfund" in explain(_item(1, 3, explore=True), settings, None)[0]["text"]
    assert "Aufgefüllt" in explain(_item(1, 4, selected_via="filler"), settings, None)[0]["text"]
    assert "Themenvielfalt" in explain(_item(1, 5, selected_via="variety"), settings, None)[0]["text"]
    cached = {r["label"]: r["text"] for r in explain(_item(1, 7, cached_score=7), settings, None)}
    assert "früheren Lauf" in cached["Note"]


def test_interest_topic():
    labels = ["Künstliche Intelligenz", "Philosophie"]
    assert interest_topic({"score_topic": "philosophie"}, labels) == "Philosophie"
    assert interest_topic({"score_topic": "Sonstiges"}, labels) is None
    assert interest_topic({"score_topic": "Neues Thema"}, labels) == "Neues Thema"
    by_feature = {"topic_ki": "Künstliche Intelligenz", "topic_phil": "Philosophie"}
    feats = {"laya_features": {"topic_ki": 0.8, "topic_phil": 0.3, "depth": 0.9}}
    assert interest_topic(feats, labels, by_feature) == "Künstliche Intelligenz"
    assert interest_topic({"laya_features": {"topic_ki": 0.4}}, labels, by_feature) is None


def test_prefilter_records_how_an_item_got_through():
    """apply_prefilter mit nachgebautem Filter (ohne Laya): Themenplatz, Wert, Nachrücker, Kontrollprobe."""
    from app.laya_filter import apply_prefilter

    class FakeFilter:
        spec = {"topics": {"ki": {"label": "KI"}, "phil": {"label": "Philosophie"}}, "penalties": {}}

        def score(self, items, learner=None, distilled=None):
            pass  # Werte stehen schon in den Artikeln

    def it(i, value, ki=0.0, phil=0.0):
        return {"id": i, "prefilter": value, "laya_features": {"topic_ki": ki, "topic_phil": phil}}

    items = [it(1, 9.0, ki=0.9), it(2, 8.0, ki=0.8), it(3, 3.0, phil=0.9), it(4, 7.0), it(5, 1.0), it(6, 0.5)]
    kept = apply_prefilter(items, FakeFilter(), keep=5, min_value=5.0, min_keep=4, per_topic=1, explore=1)
    via = {x["id"]: x["prefilter_via"] for x in kept}
    assert via[3] == "topic:Philosophie"      # unter der Schwelle, aber das Thema bekommt seinen Platz
    assert via[1] == "topic:KI" and via[2] == "score" and via[4] == "score"
    assert sorted(via.values()).count("explore") == 1 and len(kept) == 5


def test_scored_articles_take_no_seat():
    """Schon benotete Artikel bleiben im Rennen, aber alle Plätze gehen an Artikel ohne Note."""
    from app.laya_filter import apply_prefilter

    class FakeFilter:
        spec = {"topics": {"ki": {"label": "KI"}}, "penalties": {}}

        def score(self, items, learner=None, distilled=None):
            pass

    def items():
        return [{"id": i, "prefilter": 9.0 - i / 10, "laya_features": {"topic_ki": 0.9},
                 "cached_score": 5 if i <= 6 else None} for i in range(1, 21)]

    kept = apply_prefilter(items(), FakeFilter(), keep=4, min_value=2.0, per_topic=1, explore=2, reuse_scores=True)
    new = [x["id"] for x in kept if x["cached_score"] is None]
    assert new[:4] == [7, 8, 9, 10] and len(new) == 6            # 4 Plätze + 2 zur Kontrolle, alle ohne Note
    assert {x["id"] for x in kept if x["prefilter_via"] == "scored"} == {1, 2, 3, 4, 5, 6}
    # ohne Bewertungs-LLM ist die "Note" nur der gerundete Vorfilter-Wert – dort zählt jeder Artikel
    assert [x["id"] for x in apply_prefilter(items(), FakeFilter(), keep=4, min_value=2.0)] == [1, 2, 3, 4]


def test_summarize_accepts_object_wrapped_in_list():
    from app.digest import summarize

    class FakeLLM:
        def __init__(self, answer):
            self.answer = answer

        def complete_json(self, *a, **k):
            return self.answer

    item = {"title": "Orig", "feed": "F", "url": "https://example.org", "text": "Text " * 200, "score_why": "Grund"}
    out = summarize(dict(item), FakeLLM([{"title": "Neu", "excerpt": "Du erfährst.", "why": "Weil."}]), "", "Deutsch")
    assert (out["digest_title"], out["excerpt"], out["why"]) == ("Neu", "Du erfährst.", "Weil.")
    for broken in (["nur", "wörter"], [], "text", None):
        out = summarize(dict(item), FakeLLM(broken), "", "Deutsch")  # fällt sauber auf den Originaltitel zurück
        assert out["digest_title"] == "Orig" and out["why"] == "Grund"


def test_summarize_backup_language_and_failure_label():
    from app.digest import summarize
    from app.feed import _item_html
    from app.llm import LLMError

    class Fails:
        def complete_json(self, *a, **k):
            raise LLMError("Zeitüberschreitung")

    class Works:
        def __init__(self, language):
            self.language = language

        def complete_json(self, *a, **k):
            return {"title": "Neu", "excerpt": "Du erfährst etwas.", "why": "Weil.", "language": self.language}

    item = {"title": "Will AI take all the jobs?", "feed": "Experimental History", "url": "https://example.org",
            "text": "Is AI going to take all the jobs, or what? " * 30, "score_why": "Grund"}
    out = summarize(dict(item), Fails(), "", "Deutsch", backup=Works("Englisch"))
    assert out["excerpt"] == "Du erfährst etwas." and out["language"] == "Englisch"
    html = _item_html(out)
    assert "Artikel auf Englisch" in html and "Originaltext" not in html
    # Artikel in der Ausgabesprache bekommen keinen Hinweis
    assert summarize(dict(item), Works("deutsch"), "", "Deutsch")["language"] is None
    # scheitern beide, steht der Originaltext da – aber gekennzeichnet
    out = summarize(dict(item), Fails(), "", "Deutsch", backup=Fails())
    assert out["excerpt_failed"] and "Anfang des Originaltexts" in _item_html(out)


def test_backup_summarizer_choice(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "x")
    from app.config import Settings
    from app.digest import backup_summarizer
    base = dict(scoring_provider="mistral", scoring_model="mistral-small-latest",
                summary_provider="mistral", summary_model="mistral-large-2512")
    s = Settings(**base)
    assert backup_summarizer(s).model == "mistral-small-latest"
    assert backup_summarizer(Settings(**{**base, "scoring_model": "mistral-large-2512"})) is None
    assert backup_summarizer(Settings(**{**base, "scoring_provider": "none"})) is None
    # lokales Auszugsmodell: kein Ausweichen in die Cloud
    assert backup_summarizer(Settings(**{**base, "summary_provider": "ollama", "summary_model": "qwen3:8b"})) is None
