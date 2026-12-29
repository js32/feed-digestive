"""Artikel über den eigenen Server durchreichen (READER_PROXY, Test).

Reeder & Co. laden für die Leseansicht den Zähl-Link /<token>/r/<id>, folgen der Weiterleitung, lösen
relative Links im Artikel aber gegen rss.js32.de statt gegen die Originaladresse auf – sie zeigen dann ins
Leere. Hier holt der Server den Artikel selbst und setzt <base href="Originaladresse"> in den Kopf.

Schutz: nur öffentliche Adressen (kein Zugriff aufs eigene Netz über einen untergeschobenen Feed-Link),
höchstens 5 Weiterleitungen und 5 MB, keine Cookies; die Seite läuft mit CSP "sandbox" ohne Skripte und in
einem eigenen, leeren Ursprung – fremdes JavaScript kommt so nicht an Cookies der Status-Seite.
"""
from __future__ import annotations

import ipaddress
import logging
import re
import socket
from html import escape
from urllib.parse import urljoin, urlsplit

import httpx

from .feedback import safe_url

log = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024
MAX_HOPS = 5
TIMEOUT = 10.0
CSP = "sandbox; script-src 'none'; object-src 'none'; frame-ancestors 'none'"
_HEAD_RE = re.compile(rb"<head(?:\s[^>]*)?>", re.I)


class Skip(Exception):
    """Nicht durchreichen – stattdessen wie bisher weiterleiten."""


def is_browser_navigation(headers) -> bool:
    """Ein Browser, der die Seite öffnet, bekommt weiter die Weiterleitung: das Original mit Skripten,
    Anmeldung usw. Leseansichten von Readern schicken dieses Merkmal nicht."""
    return (headers.get("Sec-Fetch-Dest") or "").lower() == "document"


def _public_host(url: str) -> None:
    host = urlsplit(url).hostname
    if not host:
        raise Skip("keine Adresse")
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise Skip(f"DNS: {e}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise Skip(f"nicht öffentlich: {host} → {ip}")


def inject_base(body: bytes, url: str) -> bytes:
    tag = f'<base href="{escape(url, quote=True)}">'.encode()
    m = _HEAD_RE.search(body, 0, 65536)
    if m:
        return body[:m.end()] + tag + body[m.end():]
    return tag + body


def fetch(url: str, user_agent: str | None, accept_language: str | None,
          client: httpx.Client | None = None, check_host=_public_host) -> tuple[bytes, str, str]:
    """→ (HTML mit <base>, Content-Type, endgültige Adresse). Skip, wenn es nicht passt."""
    headers = {"User-Agent": user_agent or "Mozilla/5.0", "Accept": "text/html,application/xhtml+xml"}
    if accept_language:
        headers["Accept-Language"] = accept_language
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT, follow_redirects=False)
    try:
        for _ in range(MAX_HOPS + 1):
            if not safe_url(url):
                raise Skip("kein http(s)-Link")
            check_host(url)
            with client.stream("GET", url, headers=headers) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                if r.status_code != 200:
                    raise Skip(f"Status {r.status_code}")
                ctype = r.headers.get("content-type", "")
                if "html" not in ctype.lower():
                    raise Skip(f"kein HTML: {ctype or '?'}")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > MAX_BYTES:
                        raise Skip("zu groß")
                return inject_base(bytes(buf), url), ctype, url
        raise Skip("zu viele Weiterleitungen")
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise Skip(f"Abruf: {e.__class__.__name__}") from e
    finally:
        if own:
            client.close()
