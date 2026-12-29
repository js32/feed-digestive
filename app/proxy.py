"""Artikeltext aus dem Feedreader über /r/ ausliefern (READER_PROXY, Test).

Reeder & Co. laden für die Leseansicht den Zähl-Link /<token>/r/<id>, folgen der Weiterleitung, lösen
relative Links im Artikel aber gegen die Adresse des Digest-Servers auf statt gegen die Originaladresse –
sie zeigen dann ins Leere. Hier liefert /r/ den Text aus, den der Feedreader (Miniflux, FreshRSS …)
ohnehin schon hat, mit <base href="Originaladresse">. Der Server ruft dafür nichts aus dem Netz ab.

Hat der Reader nur einen Anriss (Feed ohne Volltext), bleibt es bei der Weiterleitung: sonst zeigte die
Leseansicht nur den Anriss statt des ganzen Artikels.
"""
from __future__ import annotations

import re
from html import escape, unescape

MIN_TEXT_CHARS = 1500
# Der Text stammt aus fremden Feeds: keine Skripte, eigener leerer Ursprung (kommt nicht an Cookies der
# Status-Seite), nicht einbettbar
CSP = "sandbox; script-src 'none'; object-src 'none'; frame-ancestors 'none'"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


class Skip(Exception):
    """Nicht ausliefern – stattdessen wie bisher weiterleiten."""


def is_browser_navigation(headers) -> bool:
    """Ein Browser, der die Seite öffnet, bekommt weiter die Weiterleitung aufs Original. Leseansichten
    von Readern schicken dieses Merkmal nicht."""
    return (headers.get("Sec-Fetch-Dest") or "").lower() == "document"


def text_length(html: str) -> int:
    return len(_WS_RE.sub(" ", unescape(_TAG_RE.sub(" ", html or ""))).strip())


def page(entry: dict | None, url: str) -> bytes:
    """HTML-Seite aus dem Eintrag des Feedreaders, mit <base> auf die Originaladresse."""
    if not entry:
        raise Skip("Eintrag nicht mehr im Reader")
    content = entry.get("content") or ""
    n = text_length(content)
    if n < MIN_TEXT_CHARS:
        raise Skip(f"nur {n} Zeichen Text im Reader (Anriss?)")
    title = escape(entry.get("title") or "")
    meta = [f'<meta name="author" content="{escape(entry["author"], quote=True)}">'] if entry.get("author") else []
    return ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">"
            f'<base href="{escape(url, quote=True)}">'
            f'<link rel="canonical" href="{escape(url, quote=True)}">'
            f"{''.join(meta)}<title>{title}</title></head>"
            f"<body><article><h1>{title}</h1>\n{content}\n</article></body></html>").encode()
