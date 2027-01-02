"""Einstellungen aus der Status-Seite: eine feste Positivliste, gespeichert in data/settings.json.

Was hier steht, gilt vor der .env – aber nur für die Schlüssel in FIELDS. Bewusst nicht dabei:
  - Schlüssel, Tokens, Passwörter – die Seite zeigt sie weder an noch nimmt sie sie an
  - Adressen und Anbieter (MINIFLUX_URL, CUSTOM_BASE_URL, *_PROVIDER, …) – wer sie umbiegt, bekäme beim
    nächsten Lauf deine API-Schlüssel und Artikel geschickt, ohne je einen Schlüssel gesehen zu haben
  - alles, was den Datenschutz herabstufen würde (PRIVACY, PREFILTER, EXAMPLES_IN_PROMPT, NOTIFY_DETAILS, …)
  - Container-Werte (Speicher, CPU, WITH_LAYA) – die wirken erst nach einem Neubau
Die .env selbst wird nie geschrieben; der Container braucht dafür keinen Schreibzugriff.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

FILE = "settings.json"
LOG = "settings_log.jsonl"
MAX_BODY = 16_384


@dataclass(frozen=True)
class Field:
    group: str
    label: str
    help: str
    kind: str                 # int | float | bool | choice | text | time | range
    lo: float | None = None
    hi: float | None = None
    choices: tuple[str, ...] = ()
    pattern: str | None = None
    max_len: int = 0
    default: str = ""         # Standardwert im Code, nur zur Anzeige
    presets: tuple[tuple[str, str], ...] = ()  # (Wert, Beschriftung) – die Seite zeigt eine Auswahl statt eines Felds
    basic: bool = False       # oben auf der Karte; alles andere steht unter „Für Fortgeschrittene“


FIELDS: dict[str, Field] = {
    # Das Wichtigste: vier Alltagsfragen, als Auswahl
    "DIGEST_TIME": Field("Das Wichtigste", "Wann kommt der Digest?", "Uhrzeit des täglichen Laufs. Wirkt sofort, "
                         "ohne Neustart.", "time", default="06:30", basic=True),
    "ARTICLES": Field("Das Wichtigste", "Wie viele Artikel?", "Pro Digest, Zufallsfund eingerechnet. Gibt es nicht "
                      "genug gute, wird es auch mal weniger.", "range", lo=0, hi=50, default="6-10", basic=True,
                      presets=(("3-5", "wenige (3–5)"), ("5-8", "mittel (5–8)"), ("8-10", "normal (8–10)"),
                               ("12-15", "viele (12–15)"))),
    "MIN_SCORE": Field("Das Wichtigste", "Wie wählerisch?", "Ab welcher Bewertung (0–10) ein Artikel in Frage kommt. "
                       "Wählerischer = weniger, aber bessere.", "int", 0, 10, default="6", basic=True,
                       presets=(("5", "großzügig (ab 5)"), ("6", "normal (ab 6)"), ("7", "wählerisch (ab 7)"),
                                ("8", "sehr wählerisch (ab 8)"))),
    "MAX_PER_TOPIC": Field("Das Wichtigste", "Wie abwechslungsreich?", "Höchstens so viele Artikel zum selben Thema, "
                           "solange andere Themen mithalten.", "int", 1, 20, default="3", basic=True,
                           presets=(("1", "sehr bunt (1 je Thema)"), ("2", "bunt (2 je Thema)"),
                                    ("3", "normal (3 je Thema)"), ("5", "egal (5 je Thema)"))),
    # Für Fortgeschrittene
    "FLOOR_SCORE": Field("Auswahl", "Untergrenze für Auffüller", "Kommen nicht genug Artikel zusammen, wird bis zu "
                         "dieser Bewertung aufgefüllt.", "int", 0, 10, default="3"),
    "EXPLORE_SLOTS": Field("Auswahl", "Zufallsfunde", "Plätze für einen zufälligen Artikel gegen die Filterblase.",
                           "int", 0, 3, default="1"),
    "GROUP_TOPICS": Field("Auswahl", "Nach Themen gruppieren", "Digest in Rubriken gliedern.", "bool",
                          default="an"),
    "MIX_TOPICS": Field("Auswahl", "Themen mischen", "Artikel abwechselnd aus verschiedenen Themen statt "
                        "Rubrik für Rubrik; das Thema steht dann am Artikel.", "bool", default="aus"),
    # Welche Artikel
    "SELECT_FROM": Field("Quelle", "Kandidaten", "„unread“ = alle ungelesenen, „new“ = nur neue seit dem letzten Lauf.",
                         "choice", choices=("unread", "new"), default="unread"),
    "UNREAD_MAX_AGE_DAYS": Field("Quelle", "Ungelesene höchstens (Tage)", "Ältere ungelesene Artikel bleiben außen vor.",
                                 "int", 1, 365, default="30"),
    "LOOKBACK_HOURS": Field("Quelle", "Rückblick bei „new“ (Stunden)", "", "int", 1, 168, default="24"),
    "MAX_ENTRIES": Field("Quelle", "Höchstens Artikel holen", "Obergrenze pro Lauf aus dem Reader.", "int", 10, 2000,
                         default="400"),
    # Vorfilter
    "PREFILTER_KEEP": Field("Vorfilter", "Ans LLM weitergeben", "So viele neue Artikel bewertet das Cloud-Modell "
                            "höchstens. Mehr = mehr Daten an den Anbieter.", "int", 5, 200, default="40"),
    "PREFILTER_MIN": Field("Vorfilter", "Mindestwert des Vorfilters", "", "float", 0, 10, default="2.0"),
    "PREFILTER_PER_TOPIC": Field("Vorfilter", "Mindestplätze je Thema", "", "int", 0, 10, default="2"),
    "PREFILTER_EXPLORE": Field("Vorfilter", "Stichprobe unter der Schwelle", "Zur Kontrolle ans LLM.", "int", 0, 30,
                               default="5"),
    # Lernen
    "LEARN": Field("Lernen", "Aus Klicks und Sternen lernen", "", "bool", default="an"),
    "SIGNAL_HALF_LIFE_DAYS": Field("Lernen", "Halbwertszeit der Signale (Tage)", "Nach so vielen Tagen zählt ein Klick "
                                   "oder Stern noch halb. 0 = verblasst nie.", "float", 0, 365, default="30"),
    "LEARN_MAX_SHARE": Field("Lernen", "Höchstanteil der Signale", "Anteil von Klicks/Sternen am Vorfilter-Wert (0–1).",
                             "float", 0, 1, default="0.3"),
    "READ_SIGNAL": Field("Lernen", "Lesestatus als Signal", "Angelesenes im Reader zählt mit.", "bool",
                         default="aus"),
    # Ausgabe
    "OUTPUT_LANGUAGE": Field("Ausgabe", "Sprache der Auszüge", "z. B. Deutsch, English.", "text",
                             pattern=r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ ()-]*", max_len=30, default="Deutsch"),
    "FEED_MODE": Field("Ausgabe", "Feed-Form", "„daily“ = ein Eintrag pro Tag, „items“ = ein Eintrag pro Artikel. "
                       "Der Feed wird beim nächsten Lauf neu geschrieben.", "choice", choices=("daily", "items"),
                       default="daily"),
    "FEED_TITLE": Field("Ausgabe", "Titel des Feeds", "", "text", pattern=r"[^\x00-\x1f<>]+", max_len=80,
                        default="Mein Tages-Digest"),
    "KEEP_DAYS": Field("Ausgabe", "Digests aufbewahren (Tage)", "", "int", 1, 365, default="30"),
}


class Invalid(ValueError):
    pass


def _path(data_dir: Path) -> Path:
    return data_dir / FILE


def load(data_dir: Path) -> dict[str, str]:
    """Gespeicherte Werte – nur bekannte Schlüssel, die die Prüfung bestehen. Alles andere wird ignoriert,
    damit eine von Hand verbogene Datei nichts außerhalb der Liste setzen kann."""
    try:
        raw = json.loads(_path(data_dir).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, OSError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        if k in FIELDS:
            try:
                out[k] = normalize(k, v)
            except Invalid:
                pass
    return out


def mtime(data_dir: Path) -> float:
    try:
        return _path(data_dir).stat().st_mtime
    except FileNotFoundError:
        return 0.0


def normalize(key: str, value) -> str:
    """Prüft einen Wert und gibt ihn so zurück, wie ihn config.py aus der .env lesen würde."""
    f = FIELDS.get(key)
    if f is None:
        raise Invalid(f"{key} lässt sich hier nicht ändern")
    if isinstance(value, bool):
        value = "true" if value else "false"
    if not isinstance(value, (str, int, float)):
        raise Invalid(f"{f.label}: ungültiger Wert")
    v = str(value).strip()
    if f.kind == "bool":
        low = v.lower()
        if low in ("1", "true", "yes", "ja", "on", "an"):
            return "true"
        if low in ("0", "false", "no", "nein", "off", "aus"):
            return "false"
        raise Invalid(f"{f.label}: an oder aus")
    if f.kind == "int":
        if not re.fullmatch(r"-?\d{1,6}", v):
            raise Invalid(f"{f.label}: ganze Zahl erwartet")
        n = int(v)
        if not f.lo <= n <= f.hi:
            raise Invalid(f"{f.label}: zwischen {f.lo:g} und {f.hi:g}")
        return str(n)
    if f.kind == "float":
        v = v.replace(",", ".")
        if not re.fullmatch(r"-?\d{1,6}(\.\d{1,4})?", v):
            raise Invalid(f"{f.label}: Zahl erwartet")
        x = float(v)
        if not f.lo <= x <= f.hi:
            raise Invalid(f"{f.label}: zwischen {f.lo:g} und {f.hi:g}")
        return f"{x:g}"
    if f.kind == "choice":
        if v.lower() not in f.choices:
            raise Invalid(f"{f.label}: {' oder '.join(f.choices)}")
        return v.lower()
    if f.kind == "time":
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", v)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise Invalid(f"{f.label}: Uhrzeit als HH:MM, z. B. 06:30")
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    if f.kind == "range":
        v = v.replace(" ", "")
        m = re.fullmatch(r"(\d{1,2})(?:-(\d{1,2}))?", v)
        if not m:
            raise Invalid(f"{f.label}: Zahl oder Bereich, z. B. 8-10")
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        if not f.lo <= lo <= hi <= f.hi or hi < 1:
            raise Invalid(f"{f.label}: erst die kleinere, dann die größere Zahl, höchstens {f.hi:g}")
        return f"{lo}-{hi}" if lo != hi else str(lo)
    if f.kind == "text":
        if not v or len(v) > f.max_len or (f.pattern and not re.fullmatch(f.pattern, v)):
            raise Invalid(f"{f.label}: höchstens {f.max_len} Zeichen, keine Sonderzeichen wie < >")
        return v
    raise Invalid(f"{f.label}: unbekannter Typ")


def describe(data_dir: Path) -> dict:
    """Für die Seite: jedes Feld mit seinem Wert aus der .env, dem Wert aus der Seite und dem, was gilt."""
    saved = load(data_dir)
    fields = []
    for key, f in FIELDS.items():
        env = (os.environ.get(key) or "").strip()
        fields.append({"key": key, "group": f.group, "basic": f.basic,
                       "presets": [{"value": v, "label": lab} for v, lab in f.presets], "label": f.label, "help": f.help, "kind": f.kind,
                       "min": f.lo, "max": f.hi, "choices": list(f.choices), "max_len": f.max_len or None,
                       "env": env or None, "default": f.default, "override": saved.get(key)})
    return {"fields": fields, "log": history(data_dir, 20)}


def apply(data_dir: Path, changes: dict, who: str = "Status-Seite") -> dict[str, str]:
    """Übernimmt Änderungen. None oder "" bei einem Schlüssel = wieder der Wert aus der .env.
    Erst alles prüfen, dann schreiben – ein ungültiger Wert ändert nichts."""
    if not isinstance(changes, dict) or len(changes) > len(FIELDS):
        raise Invalid("ungültige Anfrage")
    current = load(data_dir)
    new = dict(current)
    for k, v in changes.items():
        if k not in FIELDS:
            raise Invalid(f"{k} lässt sich hier nicht ändern")
        if v is None or (isinstance(v, str) and v.strip() == ""):
            new.pop(k, None)
        else:
            new[k] = normalize(k, v)
    _check_combination(new)
    if new == current:
        return new
    path = _path(data_dir)
    tmp = path.with_name(f".{FILE}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(new, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)
    now = datetime.now(timezone.utc).isoformat()
    with open(data_dir / LOG, "a", encoding="utf-8") as fh:
        for k in sorted(set(current) | set(new)):
            if current.get(k) != new.get(k):
                fh.write(json.dumps({"t": now, "key": k, "old": current.get(k), "new": new.get(k), "by": who},
                                    ensure_ascii=False) + "\n")
    return new


def _check_combination(values: dict[str, str]) -> None:
    def num(k, fallback):
        return float(values.get(k) or os.environ.get(k) or fallback)
    if num("FLOOR_SCORE", 3) > num("MIN_SCORE", 6):
        raise Invalid("Untergrenze für Auffüller darf nicht über dem Mindest-Score liegen")


def history(data_dir: Path, n: int = 20) -> list[dict]:
    try:
        lines = (data_dir / LOG).read_text(encoding="utf-8").splitlines()[-n:]
    except FileNotFoundError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out
