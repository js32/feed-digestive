"""READER_PROXY: Text aus dem Feedreader mit <base> ausliefern, damit relative Links in der Leseansicht stimmen."""
import dataclasses
import json
import threading
from http.server import ThreadingHTTPServer

import httpx
import pytest

import app.__main__ as main
from app import proxy

UA = {"User-Agent": "Mozilla/5.0 (iPhone)"}
LONG = "<p>" + "Wort " * 400 + '<a href="/blog/other">LifeOS</a></p>'


def test_page_has_base_and_content():
    body = proxy.page({"title": "T <b>", "content": LONG, "author": "Daniel"}, 'https://a.org/p?x=1&y="')
    assert b'<base href="https://a.org/p?x=1&amp;y=&quot;">' in body
    assert b'<a href="/blog/other">LifeOS</a>' in body
    assert b"<title>T &lt;b&gt;</title>" in body
    assert body.index(b"<base") < body.index(b"<body>")


@pytest.mark.parametrize("entry", [None, {"title": "T", "content": "<p>Nur ein Anriss …</p>"}, {"title": "T"}])
def test_page_skips_missing_or_teaser(entry):
    with pytest.raises(proxy.Skip):
        proxy.page(entry, "https://a.org/")


def test_text_length_ignores_tags():
    assert proxy.text_length("<p>a&amp;b</p>\n<img src=x>  <b>c</b>") == len("a&b c")


class FakeSource:
    def __init__(self, entry=None, exc=None):
        self._entry, self._exc, self.calls = entry, exc, []

    def entry(self, entry_id):
        self.calls.append(entry_id)
        if self._exc:
            raise self._exc
        return self._entry


@pytest.fixture
def server(settings, monkeypatch):
    s = dataclasses.replace(settings, reader_proxy=True)
    d = s.data_dir
    (d / "digests.json").write_text(json.dumps([{"id": "d1", "items": [
        {"entry_id": "315444", "title": "T", "url": "https://example.org/a"}]}]))
    (d / "feed.xml").write_text("<feed/>")
    src = FakeSource({"title": "T", "content": LONG})
    monkeypatch.setattr(main, "make_source", lambda _s: src)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), main._make_handler(s))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_port}", follow_redirects=False) as c:
        yield c, d, src
    httpd.shutdown()


def test_reader_view_gets_text_with_base_and_counts_click(server):
    c, d, src = server
    r = c.get("/tok/r/315444", headers=UA)
    assert r.status_code == 200 and b'<base href="https://example.org/a">' in r.content
    assert r.headers["content-security-policy"].startswith("sandbox")
    assert r.headers["content-location"] == "https://example.org/a"
    assert src.calls == ["315444"]
    assert [json.loads(x)["kind"] for x in (d / "feedback.jsonl").read_text().splitlines()] == ["click"]


def test_browser_still_gets_redirect(server):
    c, _, src = server
    r = c.get("/tok/r/315444", headers={**UA, "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate"})
    assert r.status_code == 302 and r.headers["location"] == "https://example.org/a"
    assert src.calls == []


@pytest.mark.parametrize("src", [FakeSource({"title": "T", "content": "<p>Anriss</p>"}),
                                 FakeSource(None), FakeSource(exc=httpx.ConnectError("weg"))])
def test_falls_back_to_redirect(server, monkeypatch, src):
    c, _, _ = server
    monkeypatch.setattr(main, "make_source", lambda _s: src)
    r = c.get("/tok/r/315444", headers=UA)
    assert r.status_code == 302 and r.headers["location"] == "https://example.org/a"


def test_head_does_not_ask_reader(server):
    c, _, src = server
    assert c.head("/tok/r/315444", headers=UA).status_code == 302
    assert src.calls == []
