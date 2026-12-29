"""READER_PROXY: Artikel mit <base> durchreichen, damit relative Links in der Leseansicht stimmen."""
import dataclasses
import json
import threading
from http.server import ThreadingHTTPServer

import httpx
import pytest

from app import proxy
from app.__main__ import _make_handler

UA = {"User-Agent": "Mozilla/5.0 (iPhone)"}
ok_host = lambda url: None  # noqa: E731 – im Test kein DNS


def _client(routes):
    def handler(req):
        return routes[str(req.url)]()
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def test_inject_base_after_head():
    out = proxy.inject_base(b'<html><HEAD lang="en"><title>x</title>', 'https://a.org/p?x=1&y="')
    assert out.startswith(b'<html><HEAD lang="en"><base href="https://a.org/p?x=1&amp;y=&quot;">')


def test_inject_base_without_head():
    assert proxy.inject_base(b"<p>hi</p>", "https://a.org/").startswith(b'<base href="https://a.org/">')


def test_fetch_follows_redirects_and_uses_final_url():
    c = _client({
        "https://short.example/x": lambda: httpx.Response(301, headers={"location": "https://blog.example/post"}),
        "https://blog.example/post": lambda: httpx.Response(
            200, headers={"content-type": "text/html; charset=utf-8"},
            content=b'<head></head><a href="/blog/other">x</a>'),
    })
    body, ctype, final = proxy.fetch("https://short.example/x", "UA", None, client=c, check_host=ok_host)
    assert final == "https://blog.example/post"
    assert b'<head><base href="https://blog.example/post"></head>' in body
    assert ctype.startswith("text/html")


@pytest.mark.parametrize("resp", [
    lambda: httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF"),
    lambda: httpx.Response(403, headers={"content-type": "text/html"}, content=b"no"),
    lambda: httpx.Response(302, headers={"location": "javascript:alert(1)"}),
])
def test_fetch_skips(resp):
    c = _client({"https://a.example/": resp})
    with pytest.raises(proxy.Skip):
        proxy.fetch("https://a.example/", None, None, client=c, check_host=ok_host)


def test_fetch_refuses_internal_addresses():
    for url in ("http://127.0.0.1/", "http://10.0.0.1/", "http://[::1]/", "http://169.254.169.254/"):
        with pytest.raises(proxy.Skip, match="nicht öffentlich"):
            proxy.fetch(url, None, None, client=_client({}))


def test_fetch_checks_every_hop():
    c = _client({"https://a.example/": lambda: httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})})
    with pytest.raises(proxy.Skip, match="nicht öffentlich"):
        proxy.fetch("https://a.example/", None, None, client=c,
                    check_host=lambda u: proxy._public_host(u) if "127.0.0.1" in u else None)


@pytest.fixture
def server(settings, monkeypatch):
    s = dataclasses.replace(settings, reader_proxy=True)
    d = s.data_dir
    (d / "digests.json").write_text(json.dumps([{"id": "d1", "items": [
        {"entry_id": "a1", "title": "T", "url": "https://example.org/a"}]}]))
    (d / "feed.xml").write_text("<feed/>")
    monkeypatch.setattr(proxy, "fetch", lambda url, ua, lang: (
        b'<head><base href="https://example.org/a"></head>', "text/html; charset=utf-8", "https://example.org/a"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(s))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    with httpx.Client(base_url=f"http://127.0.0.1:{httpd.server_port}", follow_redirects=False) as c:
        yield c, d
    httpd.shutdown()


def test_reader_view_gets_page_with_base_and_counts_click(server):
    c, d = server
    r = c.get("/tok/r/a1", headers=UA)
    assert r.status_code == 200 and b'<base href="https://example.org/a">' in r.content
    assert r.headers["content-security-policy"].startswith("sandbox")
    assert r.headers["content-location"] == "https://example.org/a"
    assert [json.loads(x)["kind"] for x in (d / "feedback.jsonl").read_text().splitlines()] == ["click"]


def test_browser_still_gets_redirect(server):
    c, _ = server
    r = c.get("/tok/r/a1", headers={**UA, "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate"})
    assert r.status_code == 302 and r.headers["location"] == "https://example.org/a"


def test_falls_back_to_redirect_when_fetch_fails(server, monkeypatch):
    c, _ = server
    def fail(*a):
        raise proxy.Skip("kaputt")
    monkeypatch.setattr(proxy, "fetch", fail)
    r = c.get("/tok/r/a1", headers=UA)
    assert r.status_code == 302 and r.headers["location"] == "https://example.org/a"


def test_head_does_not_fetch(server):
    c, _ = server
    assert c.head("/tok/r/a1", headers=UA).status_code == 302
