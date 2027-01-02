"""MIX_TOPICS: Artikel reihum über die Themen statt Rubrik für Rubrik."""
import xml.etree.ElementTree as ET

from app.digest import OTHER_TOPICS, mix_topics
from app.feed import write_feed

ATOM = "{http://www.w3.org/2005/Atom}"


def _it(n, topic, score, **kw):
    return {"id": n, "entry_id": str(n), "title": f"T{n}", "url": f"https://example.org/{n}",
            "feed": "Blog", "score": score, "topic": topic, **kw}


def test_round_robin_strongest_topic_first_explore_last():
    chosen = [_it(1, "KI", 9), _it(2, "KI", 8), _it(3, "KI", 7), _it(4, "Wald", 8), _it(5, "Wald", 6),
              _it(6, "Retro", 7), _it(9, "", 5, explore=True)]
    out = [it["id"] for it in mix_topics(chosen)]
    assert out == [1, 4, 6, 2, 5, 3, 9]


def test_other_topics_fall_back_to_interest_topic_or_stand_alone():
    chosen = [_it(1, OTHER_TOPICS, 9, interest_topic="KI"), _it(2, "KI", 8),
              _it(3, OTHER_TOPICS, 7), _it(4, None, 6)]
    out = [it["id"] for it in mix_topics(chosen)]
    # 1 und 2 sind beide KI → nicht nebeneinander; 3 und 4 ohne Thema zählen je für sich
    assert out == [1, 3, 4, 2]


def test_mixed_daily_digest_has_no_section_headers(settings):
    d = {"id": "d1", "date": "02.01.2027", "generated_at": "2027-01-02T05:00:00+00:00", "mixed": True,
         "items": [_it(1, "KI", 9), _it(2, "Wald", 8), _it(3, "KI", 7)]}
    write_feed(settings, [d])
    html = ET.parse(settings.data_dir / "feed.xml").getroot().find(f"{ATOM}entry/{ATOM}content").text
    assert "<h2>" not in html and "<ol>" in html
    assert html.count("Thema: KI") == 2 and "Thema: Wald" in html


def test_grouped_daily_digest_keeps_sections(settings):
    d = {"id": "d1", "date": "02.01.2027", "generated_at": "2027-01-02T05:00:00+00:00",
         "items": [_it(1, "KI", 9), _it(3, "KI", 7), _it(2, "Wald", 8)]}
    write_feed(settings, [d])
    html = ET.parse(settings.data_dir / "feed.xml").getroot().find(f"{ATOM}entry/{ATOM}content").text
    assert html.count("<h2>") == 2 and "Thema:" not in html


def test_setting_in_ui(env):
    from app import overrides
    from app.config import Settings
    assert overrides.FIELDS["MIX_TOPICS"].kind == "bool"
    assert Settings.from_env().mix_topics is False
    env.setenv("MIX_TOPICS", "true")
    assert Settings.from_env().mix_topics is True
