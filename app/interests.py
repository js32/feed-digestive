"""Interessenprofil in der Status-Seite bearbeiten.

config/ ist im Container schreibgeschützt eingebunden – daran ändert der Editor nichts. Er schreibt
data/interests.md, und die hat Vorrang (Settings.interests_file). „Zurücksetzen“ löscht die Fassung
aus data/, dann gilt wieder config/interests.md.

Jede ersetzte Fassung wandert vorher nach data/interests.history/ (die letzten KEEP_VERSIONS), damit sich
ein Fehlgriff zurückholen lässt. Gespeichert wird nur, wenn die Seite die Fassung kannte, die gerade gilt
(base) – sonst würde eine Änderung per Shell oder aus einem zweiten Tab still überschrieben.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings

MAX_BYTES = 64_000
KEEP_VERSIONS = 30
HISTORY = "interests.history"
VERSION_RE = re.compile(r"^\d{8}T\d{6}(?:\.\d{1,6})?Z\.md$")
_OPEN, _CLOSE = "<!-- local-only -->", "<!-- /local-only -->"


class Invalid(ValueError):
    pass


class Conflict(Exception):
    """Die Datei hat sich geändert, seit die Seite sie geladen hat."""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _edited(s: Settings) -> Path:
    return s.data_dir / "interests.md"


def _hist(s: Settings) -> Path:
    return s.data_dir / HISTORY


def current(s: Settings) -> tuple[str, str]:
    """(Text, Quelle) – Quelle ist "editor", "config" oder "missing"."""
    path = s.interests_file
    if path == _edited(s):
        return _read(path), "editor"
    return _read(path), "config" if path.exists() else "missing"


def check(text: str, prefilter: str = "none") -> list[str]:
    """Hinweise, keine Sperren: Das Profil ist Freitext, nur ein paar Dinge gehen oft schief."""
    from .embed_filter import parse_interests
    notes = []
    topics, negatives = parse_interests(text)
    if not topics:
        notes.append("Keine Themen gefunden: Stichpunkte („- Thema: …“) unter „## Hohe Priorität“ oder "
                     "„## Mittlere Priorität“ fehlen." + (" Der Embeddings-Vorfilter braucht sie."
                                                          if prefilter == "embeddings" else ""))
    opens, closes = text.count(_OPEN), text.count(_CLOSE)
    if opens != closes or any(text.find(_CLOSE, i) == -1 for i in _positions(text, _OPEN)):
        notes.append(f"local-only-Markierungen passen nicht zusammen ({opens}× Anfang, {closes}× Ende). "
                     "Ohne passendes Ende geht der Text an den Cloud-Anbieter.")
    if prefilter == "laya":
        notes.append("Laya liest nicht dieses Profil, sondern laya_questions.json. Bei neuen Themen den Katalog neu "
                     "erzeugen: python -m app laya-questions")
    return notes


def _positions(text: str, needle: str) -> list[int]:
    out, i = [], text.find(needle)
    while i != -1:
        out.append(i + len(needle))
        i = text.find(needle, i + 1)
    return out


def _clean(text) -> str:
    if not isinstance(text, str):
        raise Invalid("Text erwartet")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if "\x00" in text or re.search(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", text):
        raise Invalid("Steuerzeichen im Text")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise Invalid(f"Profil zu lang (höchstens {MAX_BYTES // 1000} kB)")
    if not text.strip():
        raise Invalid("Ein leeres Profil speichere ich nicht – zum Zurücksetzen auf config/ den Knopf nehmen")
    return text.rstrip("\n") + "\n"


def _backup(s: Settings, text: str) -> None:
    if not text.strip():
        return
    d = _hist(s)
    d.mkdir(exist_ok=True)
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ.md")
    (d / name).write_text(text, encoding="utf-8")
    for old in sorted(p for p in d.iterdir() if VERSION_RE.match(p.name))[:-KEEP_VERSIONS]:
        old.unlink(missing_ok=True)


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _guard(s: Settings, base: str | None) -> str:
    text, _ = current(s)
    if base != _sha(text):
        raise Conflict
    return text


def save(s: Settings, text, base: str | None) -> None:
    new = _clean(text)
    old = _guard(s, base)
    if new == old and _edited(s).exists():
        return
    _backup(s, old)
    _write(_edited(s), new)


def reset(s: Settings, base: str | None) -> None:
    """Fassung aus dem Editor verwerfen – dann gilt wieder config/interests.md."""
    old = _guard(s, base)
    if _edited(s).exists():
        _backup(s, old)
        _edited(s).unlink()


def version(s: Settings, name: str) -> str:
    if not isinstance(name, str) or not VERSION_RE.match(name):
        raise Invalid("unbekannte Fassung")
    path = _hist(s) / name
    if not path.is_file():
        raise Invalid("unbekannte Fassung")
    return _read(path)


def versions(s: Settings) -> list[dict]:
    d = _hist(s)
    if not d.is_dir():
        return []
    out = []
    for p in sorted((p for p in d.iterdir() if VERSION_RE.match(p.name)), reverse=True):
        ts = datetime.strptime(p.name.split(".")[0], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
        out.append({"name": p.name, "t": ts.isoformat(), "bytes": p.stat().st_size})
    return out


def describe(s: Settings) -> dict:
    text, source = current(s)
    suggested = s.data_dir / "interests.suggested.md"
    sug = None
    if suggested.exists():
        sug = {"text": _read(suggested)[:MAX_BYTES],
               "t": datetime.fromtimestamp(suggested.stat().st_mtime, timezone.utc).isoformat()}
    path = s.interests_file
    return {
        "text": text, "base": _sha(text), "source": source,
        "updated": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat() if path.exists() else None,
        "config_exists": (s.config_dir / "interests.md").exists(),
        "notes": check(text, s.prefilter) if text else [],
        "versions": versions(s), "suggestion": sug, "max_bytes": MAX_BYTES,
    }
