"""Ein ganzer Lauf mit nachgebauter Quelle und nachgebautem LLM (ohne lokale Modelle, ohne Netz):
Digest, Gründe, Themenfeeds und Benachrichtigung greifen ineinander."""
import json
from datetime import datetime, timezone

import pytest

from app import digest as D
from app.config import Settings

TOPIC_OF = {"KI": "Künstliche Intelligenz", "Phil": "Philosophie"}


class FakeSource:
    name = "Test"

    def fetch_unread(self, limit):
        now = datetime.now(timezone.utc).isoformat()
        return [{"id": i, "title": f"{kind} Artikel Nummer {i}", "url": f"https://example.org/{i}", "feed_id": i,
                 "feed_title": f"Feed {i}", "published_at": now, "content": "<p>" + "Text " * 80 + "</p>"}
                for i, kind in enumerate(["KI", "KI", "KI", "KI", "Phil", "Phil", "Rest"], 1)]

    def starred(self, limit=300):
        return []

    def digest_reads(self, feed_path, limit=300):
        return None


class FakeLLM:
    is_local = False

    def __init__(self, provider, model):
        self.model = model

    def __repr__(self):
        return f"fake:{self.model}"

    def complete_json(self, system, user, max_tokens=0, purpose=""):
        if purpose == "Bewertung":
            out = []
            for block in user.split("\n\n")[1:]:
                n = int(block.split("\n")[0].removeprefix("id: "))
                kind = block.split("titel: ")[1].split(" ")[0]
                out.append({"id": n, "score": {"KI": 8, "Phil": 7}.get(kind, 2), "why": f"Grund {kind}",
                            "topic": TOPIC_OF.get(kind, "Sonstiges")})
            return {"scores": out}
        if purpose == "Auszug":
            title = user.split("Originaltitel: ")[1].split("\n")[0]
            return {"title": "DE: " + title, "excerpt": "Du erfährst etwas.", "why": "Weil."}
        return {"topics": []}  # keine Rubriken


@pytest.fixture
def run_env(env, monkeypatch):
    env.setenv("SELECT_FROM", "unread")
    env.setenv("ARTICLES", "4-6")
    env.setenv("EXPLORE_SLOTS", "0")
    s = Settings.from_env()
    (s.config_dir / "interests.md").write_text(
        "## Hohe Priorität\n- Künstliche Intelligenz: Modelle\n- Philosophie\n")
    monkeypatch.setattr(D, "make_source", lambda s: FakeSource())
    monkeypatch.setattr(D, "LLM", FakeLLM)
    return s


def test_full_run(run_env):
    s = run_env
    digest = D.run(s)
    items = digest["items"]
    topics = [it["interest_topic"] for it in items]
    # MAX_PER_TOPIC=3: erst drei KI, dann das andere Thema; der vierte KI-Artikel füllt nur einen freien Platz
    ki, phil = "Künstliche Intelligenz", "Philosophie"
    assert topics == [ki, ki, ki, phil, phil, ki]
    first = items[0]
    assert first["digest_title"].startswith("DE: ")
    reasons = {r["label"]: r["text"] for r in first["reasons"]}
    assert reasons["Auswahl"].startswith("Regulär") and reasons["Note"] == "8/10 – Grund KI"
    assert reasons["Thema"] == "Künstliche Intelligenz"

    saved = json.loads((s.data_dir / "digests.json").read_text())
    assert saved[0]["items"][0]["reasons"] == first["reasons"]
    assert (s.data_dir / "feed.xml").exists()
    assert sorted(p.name for p in (s.data_dir / "topics").glob("*.xml")) == [
        "kuenstliche-intelligenz.xml", "philosophie.xml"]

    from app import status
    snap = status.snapshot(s)
    assert snap["latest"]["items"][0]["reasons"] == first["reasons"]
    assert {t["topic"]: t["url"] for t in snap["topic_feeds"]}["Philosophie"] == \
        "https://digest.example.org/tok/topic/philosophie.xml"


def test_second_run_shows_nothing_twice(run_env):
    s = run_env
    first = {it["entry_id"] for it in D.run(s)["items"]}
    second = D.run(s)
    assert second is None or not first & {it["entry_id"] for it in second["items"]}


def test_run_notifies(run_env, env, monkeypatch):
    env.setenv("NTFY_URL", "https://ntfy.sh/thema")
    s = Settings.from_env()
    sent = []
    from app import __main__ as M
    from app import notify
    monkeypatch.setattr(notify, "send", lambda s, title, message, **k: sent.append((title, message)) or {})
    assert M._run_safely(s, "Test") is True
    assert sent and sent[0][0].endswith("6 Artikel")
    monkeypatch.setattr(M, "run", lambda s: (_ for _ in ()).throw(RuntimeError("kaputt")))
    assert M._run_safely(s, "Test") is False
    assert sent[-1][0] == "Digest-Lauf fehlgeschlagen"


def test_same_article_from_another_feed_is_not_shown_again(run_env, monkeypatch):
    """Derselbe Artikel taucht später über einen zweiten Feed auf (andere Kennung): nicht noch einmal zeigen."""
    s = run_env
    first = D.run(s)
    shown = first["items"][0]

    class Again(FakeSource):
        def fetch_unread(self, limit):
            now = datetime.now(timezone.utc).isoformat()
            def e(i, title, url):
                return {"id": i, "title": title, "url": url, "feed_id": 99, "feed_title": "Aggregator",
                        "published_at": now, "content": "<p>" + "Text " * 80 + "</p>"}
            return [e(101, "Anderer Titel beim Aggregator", shown["url"] + "?utm_source=hn"),   # gleiche Adresse
                    e(102, shown["title"].upper() + "!", "https://mirror.example/x"),         # gleicher Titel
                    e(103, "KI Artikel ganz neu", "https://example.org/neu")]

    monkeypatch.setattr(D, "make_source", lambda s: Again())
    second = D.run(s)
    assert [str(it["entry_id"]) for it in second["items"]] == ["103"]


def test_recurring_titles_are_only_blocked_for_two_weeks(settings):
    import json as _json
    from datetime import timedelta
    old = (datetime.now(timezone.utc) - timedelta(days=D.SAME_TITLE_DAYS + 1)).isoformat()
    new = datetime.now(timezone.utc).isoformat()
    rows = [{"entry_id": "1", "ts": old, "shown": True, "title": "Links der Woche im Überblick", "url": "https://a.example/1"},
            {"entry_id": "2", "ts": new, "shown": True, "title": "Ein ganz neuer Artikeltitel", "url": "https://a.example/2"},
            {"entry_id": "3", "ts": new, "shown": True, "title": "Kurz", "url": ""},
            {"entry_id": "4", "ts": new, "shown": False, "title": "Nie gezeigter Artikel hier", "url": "https://a.example/4"}]
    (settings.data_dir / "history.jsonl").write_text("".join(_json.dumps(r) + "\n" for r in rows))
    urls, titles = D.already_shown(settings.data_dir)
    assert urls == {D._norm_url("https://a.example/1"), D._norm_url("https://a.example/2")}
    assert titles == {D._title_key("Ein ganz neuer Artikeltitel")}


def test_scheduled_run_happens_in_a_child_process(settings, monkeypatch):
    """Der Webserver-Prozess lädt nie selbst Laya/PyTorch – sonst bliebe der Speicher belegt."""
    from app import __main__ as M
    from app import notify
    seen, sent = [], []
    monkeypatch.setattr(M.subprocess, "run", lambda cmd, env, cwd: (seen.append((cmd, env)),
                                                                    type("R", (), {"returncode": 0}))[1])
    monkeypatch.setattr(notify, "run_failed", lambda s, e: sent.append(str(e)))
    assert M._run_in_child(settings, "Zeitplan") is True
    cmd, env = seen[0]
    assert cmd[1:] == ["-m", "app", "run"] and env["DIGEST_RUN_SOURCE"] == "Zeitplan"
    assert sent == []
    monkeypatch.setattr(M.subprocess, "run", lambda cmd, env, cwd: type("R", (), {"returncode": -9}))
    assert M._run_in_child(settings) is False
    assert "zu wenig Speicher" in sent[0]                         # vom OOM-Killer beendet: Nachricht
    monkeypatch.setattr(M.subprocess, "run", lambda cmd, env, cwd: type("R", (), {"returncode": 1}))
    sent.clear()
    assert M._run_in_child(settings) is False and sent == []      # normaler Fehler: meldet der Lauf selbst


def test_child_reports_its_source(settings, monkeypatch, env):
    from app import __main__ as M
    from app import status as S
    env.setenv("DIGEST_RUN_SOURCE", "Zeitplan")
    monkeypatch.setattr(M, "run", lambda s: None)
    monkeypatch.setattr(M.sys, "argv", ["app", "run"])
    M.main()
    assert S._load(settings.data_dir / "status" / "run.json", {})["last"]["source"] == "Zeitplan"


@pytest.fixture
def fake_embeddings(env, monkeypatch):
    """Embeddings ohne Modell: Artikel mit demselben Wort "Story-x" im Titel erzählen dieselbe Geschichte."""
    import re
    import sys
    import types

    class Vec(frozenset):
        def __matmul__(self, other):
            return 1.0 if self & other else 0.0

    class Embedder:
        def __init__(self, model, data_dir):
            pass

        def embed(self, items):
            for it in items:
                it["_vec"] = Vec(re.findall(r"Story-\w+", it["title"]))

        def save(self):
            pass

    monkeypatch.setitem(sys.modules, "app.embed", types.SimpleNamespace(
        Embedder=Embedder, similarity=lambda a, b: a["_vec"] @ b["_vec"], nearest=lambda it, o: (0.0, None)))
    env.setenv("EMBEDDINGS", "true")


def _source(*rows):
    class Src(FakeSource):
        def fetch_unread(self, limit):
            now = datetime.now(timezone.utc).isoformat()
            return [{"id": i, "title": t, "url": f"https://f{feed}.example/{i}", "feed_id": feed,
                     "feed_title": f"Feed {feed}", "published_at": now, "content": "<p>" + "Text " * 80 + "</p>"}
                    for i, t, feed in rows]
    return lambda s: Src()


def _ids(digest):
    return sorted(str(it["entry_id"]) for it in digest["items"]) if digest else []


def test_same_story_does_not_come_back_later(fake_embeddings, run_env, env, monkeypatch):
    s = Settings.from_env()
    a, b = (1, "KI Story-a beim Blog", 1), (2, "KI Story-a in der Zeitung", 2)
    monkeypatch.setattr(D, "make_source", _source(a, b))
    first = _ids(D.run(s))
    assert len(first) == 1                                   # nur einer der Zwillinge
    from app import status
    assert status.snapshot(s)["scores"]["near_misses"] == []  # der andere gilt nicht als "knapp verpasst"
    c, series = (3, "KI Story-a im Magazin", 3), (4, "KI Story-a Folge zwei", int(first[0]))
    monkeypatch.setattr(D, "make_source", _source(a, b, c, (5, "KI Story-b ist neu", 5), series))
    assert _ids(D.run(s)) == ["4", "5"]                      # derselbe Feed (Reihe) darf, andere nicht
    env.setenv("DEDUP_DAYS", "0")                            # Frist vorbei: gemerkte Zwillinge bleiben draußen
    assert _ids(D.run(Settings.from_env())) == []


def test_addresses_without_tracking_are_equal():
    n = D._norm_url
    assert n("https://www.Example.org/a/?b=1&a=2&fbclid=x") == n("http://m.example.org/a?a=2&b=1&source=rss----1")
    assert n("https://example.org/a/amp/") == n("https://example.org/a")
    assert n("https://example.org/?p=1") != n("https://example.org/?p=2")
    assert n("https://m.de/a") == "m.de/a?"
