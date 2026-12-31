"""Laya-Fragenkatalog im Dashboard ansehen und bearbeiten.

config/ ist im Container schreibgeschützt; wie beim Interessenprofil schreibt das Dashboard nach
data/laya_questions.json, und diese Fassung gilt dann statt config/laya_questions.json. Jede ersetzte
Fassung wandert vorher nach data/laya_questions.history/. Gespeichert wird nur, wenn die Seite die
gerade gültige Fassung kannte (base) – sonst überschriebe sie still eine Änderung per Shell.

Bearbeitbar sind Bezeichnung, Frage und Gewicht der Themen sowie Bezeichnung und Frage der Abzüge.
Neue oder gelöschte Einträge und die Tiefe bleiben Sache der Datei.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

from .config import Settings
from .laya_filter import questions_version

KEEP_VERSIONS = 30
HISTORY = "laya_questions.history"
MAX_LABEL, MAX_QUESTION = 60, 400


class Invalid(ValueError):
    pass


class Conflict(Exception):
    pass


def _edited(s: Settings):
    return s.data_dir / "laya_questions.json"


def _load(s: Settings) -> tuple[dict | None, str]:
    path = s.laya_questions_file
    if not path.exists():
        return None, "missing"
    return json.loads(path.read_text(encoding="utf-8")), "editor" if path == _edited(s) else "config"


def _sha(spec: dict | None) -> str:
    raw = json.dumps(spec, sort_keys=True, ensure_ascii=False) if spec else ""
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def describe(s: Settings) -> dict:
    spec, source = _load(s)
    if spec is None:
        return {"source": "missing"}
    entry = lambda k, v, weight: {"key": k, "label": v.get("label", k), "question": v.get("question", ""),  # noqa: E731
                                  **({"weight": v.get("weight", 1.0)} if weight else {})}
    return {
        "source": source, "base": _sha(spec), "version": questions_version(spec),
        "config_exists": (s.config_dir / "laya_questions.json").exists(),
        "topics": [entry(k, v, True) for k, v in spec.get("topics", {}).items()],
        "penalties": [entry(k, v, False) for k, v in spec.get("penalties", {}).items()],
        "depth": spec.get("depth", {}).get("question", ""),
    }


def _text(v, what: str, limit: int) -> str:
    if not isinstance(v, str) or not v.strip():
        raise Invalid(f"{what} fehlt")
    v = " ".join(v.split())
    if len(v) > limit:
        raise Invalid(f"{what} ist zu lang (höchstens {limit} Zeichen)")
    return v


def apply(spec: dict, changes: dict) -> dict:
    """Änderungen aus dem Dashboard auf eine Kopie des Katalogs anwenden."""
    new = json.loads(json.dumps(spec))
    for section, weighted in (("topics", True), ("penalties", False)):
        for c in changes.get(section) or []:
            key = c.get("key") if isinstance(c, dict) else None
            if key not in new.get(section, {}):
                raise Invalid(f"unbekannter Eintrag: {key}")
            e = new[section][key]
            e["label"] = _text(c.get("label"), "Bezeichnung", MAX_LABEL)
            e["question"] = _text(c.get("question"), f"Frage zu „{e['label']}“", MAX_QUESTION)
            if weighted and "weight" in c:
                try:
                    w = float(c["weight"])
                except (TypeError, ValueError):
                    raise Invalid(f"Gewicht zu „{e['label']}“ ist keine Zahl") from None
                if not 0 <= w <= 3:
                    raise Invalid(f"Gewicht zu „{e['label']}“ muss zwischen 0 und 3 liegen")
                e["weight"] = round(w, 2)
    return new


def _backup(s: Settings, spec: dict) -> None:
    d = s.data_dir / HISTORY
    d.mkdir(exist_ok=True)
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ.json")
    (d / name).write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for old in sorted(p for p in d.iterdir() if p.suffix == ".json")[:-KEEP_VERSIONS]:
        old.unlink(missing_ok=True)


def _write(path, spec: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def save(s: Settings, changes: dict, base: str | None) -> bool:
    """→ True, wenn sich der Wortlaut einer Frage geändert hat (Laya bewertet dann alles neu)."""
    spec, _ = _load(s)
    if spec is None:
        raise Invalid("Kein Fragenkatalog vorhanden – erst config/laya_questions.json anlegen.")
    if base != _sha(spec):
        raise Conflict
    new = apply(spec, changes)
    if new == spec:
        return False
    _backup(s, spec)
    _write(_edited(s), new)
    return questions_version(new) != questions_version(spec)


def reset(s: Settings, base: str | None) -> None:
    """Fassung aus dem Dashboard verwerfen – dann gilt wieder config/laya_questions.json."""
    spec, source = _load(s)
    if base != _sha(spec):
        raise Conflict
    if source == "editor":
        _backup(s, spec)
        _edited(s).unlink()
