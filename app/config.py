"""Konfiguration aus Umgebungsvariablen (.env)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path


# Logo für Bark-Nachrichten: das Projekt-Logo aus dem öffentlichen Repo (app/icon.png)
BARK_ICON = "https://raw.githubusercontent.com/js32/feed-digestive/main/app/icon.png"

# PRESET=… setzt mehrere Standardwerte auf einmal. Was einzeln in der .env steht, gilt weiterhin –
# ein Profil ändert nur, was du nicht selbst eingetragen hast. Die Build-Optionen (WITH_LAYA,
# DIGEST_MEM_LIMIT) liest Docker Compose, die stehen im README zu jedem Profil.
PRESETS: dict[str, dict[str, str]] = {
    # wenig RAM: leichter lokaler Vorfilter statt Laya (~250 MB statt 2–2,5 GB)
    "small-server": {"PREFILTER": "embeddings", "EMBEDDINGS": "true"},
    # Laya mit einem Modell für alle Sprachen – schneller und sparsamer als auto
    "laya": {"PREFILTER": "laya", "LAYA_MODEL": "multilingual", "EMBEDDINGS": "true"},
    # gar keine lokalen Modelle: alles bewertet der Anbieter, dafür weniger Kandidaten
    "api-only": {"PREFILTER": "none", "EMBEDDINGS": "false", "MAX_ENTRIES": "150", "SELECT_FROM": "new"},
}
_preset: dict[str, str] = {}

# Zeilen, die nichts mehr bewirken – stehen sie noch in der .env, sagt das Log es beim Start (kein Fehler).
GONE = {
    "STAR_POLL_MINUTES": "Sterne werden fest alle 15 Minuten übernommen",
    "EXPLORE_MIN_REGULAR": "fest: Zufallsfund erst ab 4 regulären Artikeln",
    "NTFY_DETAILS": "heißt NOTIFY_DETAILS",
    "OPEN_PIXEL": "Pixel-Messung entfernt",
    "LAYA_VERSION": "Laya ist fest 0.5.3",
    "WITH_VEGA": "vega entfernt",
    "LAYA_VEGA_READER": "vega entfernt",
}
# Gilt weiterhin, solange ARTICLES fehlt – aber bitte ersetzen
OLD = {"TOP_N": "ARTICLES", "MIN_ITEMS": "ARTICLES"}


def stale_keys() -> list[str]:
    """Hinweise für das Log: Zeilen in der .env, die nichts mehr bewirken oder einen neuen Namen haben."""
    out = [f"{k} wird nicht mehr gelesen ({why}) – Zeile kann aus der .env" for k, why in GONE.items()
           if (os.environ.get(k) or "").strip()]
    if not (os.environ.get("ARTICLES") or "").strip():
        out += [f"{k} gilt noch, bitte durch ARTICLES ersetzen (z. B. ARTICLES=5-10 = mindestens 5, höchstens 10)"
                for k in OLD if (os.environ.get(k) or "").strip()]
    else:
        out += [f"{k} wird ignoriert, weil ARTICLES gesetzt ist – Zeile kann aus der .env"
                for k in OLD if (os.environ.get(k) or "").strip()]
    return out


_overrides: dict[str, str] = {}  # aus der Status-Seite (data/settings.json), nur Schlüssel der Positivliste


def _env(name: str, default: str | None = None) -> str | None:
    if name in _overrides:
        return _overrides[name]
    v = os.environ.get(name)
    if v is not None and v.strip() != "":
        return v.strip()
    return _preset.get(name, default)


def _int(name: str, default: int) -> int:
    return int(_env(name, str(default)))


def _float(name: str, default: float) -> float:
    raw = _env(name, str(default)) or str(default)
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        raise SystemExit(f"{name}={raw!r} ist keine Zahl")


def _bool(name: str, default: bool) -> bool:
    return (_env(name, "true" if default else "false") or "").lower() in ("1", "true", "yes", "ja", "on")


def _installed(module: str) -> bool:
    from importlib.util import find_spec
    try:
        return find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _list(name: str) -> list[str]:
    raw = _env(name, "") or ""
    return [x.strip() for x in raw.replace(";", ",").split(",") if x.strip()]


DEFAULT_EXCLUDE_TITLES = ("Sponsor", "Sponsored", "Anzeige", "Advertorial", "Werbung", "Promoted")


def _exclude_titles() -> list[str]:
    """EXCLUDE_TITLES=none schaltet den Titelfilter ab, eine eigene Liste ersetzt die Vorgabe."""
    if (_env("EXCLUDE_TITLES") or "").lower() in ("none", "off", "false", "0"):
        return []
    return _list("EXCLUDE_TITLES") or list(DEFAULT_EXCLUDE_TITLES)


# OpenAI-kompatible Anbieter: Name -> (Basis-URL, Env-Variable für den Key)
OPENAI_COMPATIBLE = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "ollama": ("http://host.docker.internal:11434/v1", "OLLAMA_API_KEY"),
    "custom": (None, "CUSTOM_API_KEY"),
}
PROVIDERS = ["anthropic", *OPENAI_COMPATIBLE]


@dataclass
class Settings:
    # Quelle: miniflux | greader
    source: str = "miniflux"
    miniflux_url: str = ""
    miniflux_token: str = ""
    greader_url: str = ""
    greader_user: str = ""
    greader_password: str = ""
    greader_app_id: str = ""
    greader_app_key: str = ""
    greader_labels: list[str] = field(default_factory=list)
    select_from: str = "unread"   # unread | new
    unread_max_age_days: int = 30
    lookback_hours: int = 24
    max_entries: int = 400
    only_unread: bool = False
    category_ids: list[str] = field(default_factory=list)
    exclude_feed_ids: list[str] = field(default_factory=list)
    # Titel, die so anfangen, fliegen vor dem Vorfilter raus: „[Sponsor] …“, „Anzeige: …“
    exclude_titles: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDE_TITLES))
    use_starred: bool = True

    # LLM
    scoring_provider: str = "anthropic"
    scoring_model: str = ""
    summary_provider: str = "anthropic"
    summary_model: str = ""
    scoring_batch_size: int = 40
    # Laya-Vorfilter
    prefilter: str = "none"  # none | laya | embeddings
    prefilter_keep: int = 40
    prefilter_min: float = 2.0
    prefilter_per_topic: int = 2   # Mindestplätze je Thema, bevor nach Punkten sortiert wird
    prefilter_explore: int = 5     # so viele zufällige Artikel unter der Schwelle gehen zur Kontrolle ans LLM
    learn_from_llm: bool = True    # Laya-Gewichte aus den LLM-Bewertungen lernen
    laya_model: str = "auto"
    laya_max_len: int = 1024
    laya_batch_size: int = 8
    laya_max_hours: float = 0  # 0 = ohne Grenze
    # lokale Embeddings: gleiche Geschichten, Ähnlichkeit zu Sternen
    embeddings: bool = False
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    dedup_similarity: float = 0.75
    dedup_days: int = 14
    group_topics: bool = True
    similar_min: float = 0.55
    # Rückmeldung / Lernen
    track_clicks: bool = True
    reader_proxy: bool = False  # Test: /r/ liefert den Text aus dem Reader mit <base> aus statt weiterzuleiten
    signal_half_life_days: float = 30.0  # nach so vielen Tagen zählt ein Klick/Stern noch halb (0 = aus)
    read_signal: bool = False    # Lesestatus im Reader als Signal (nur ohne Wegsortieren sinnvoll)
    learn: bool = True
    learn_max_share: float = 0.3  # höchster Anteil der Klicks am Vorfilter-Wert (0–1)
    feedback_days: int = 7
    star_poll_minutes: int = 15  # fest, nicht mehr einstellbar
    explore_slots: int = 1
    explore_min_regular: int = 4  # fest, nicht mehr einstellbar
    examples_in_prompt: int = 120
    summary_profile: str = "full"
    privacy: str = "standard"
    preset: str = ""

    # Auswahl / Ausgabe
    top_n: int = 10
    min_score: int = 6
    min_items: int = 5
    max_per_topic: int = 3   # höchstens so viele Artikel je Thema, solange andere Themen mithalten
    floor_score: int = 3
    output_language: str = "Deutsch"
    feed_mode: str = "daily"  # daily | items
    feed_title: str = "Mein Tages-Digest"
    settings_ui: bool = True     # Einstellungen auf der Status-Seite änderbar (nur mit STATUS_PASSWORD)
    status_password: str = ""    # Anmeldung für die Status-Seite (leer = nur der geheime Pfad schützt sie)
    ntfy_url: str = ""           # z. B. https://ntfy.sh/<zufälliger-name> – Nachricht, wenn der Digest fertig ist
    ntfy_token: str = ""         # Zugriffstoken, falls das Thema geschützt ist
    bark_url: str = ""           # Bark (iPhone): die Adresse aus der App, z. B. https://api.day.app/<schlüssel>
    bark_icon: str = BARK_ICON   # Logo der Nachricht: Adresse eines Bildes, "off" = Bark-Logo
    notify_details: bool = False  # Rubriken und Titel in die Nachricht (sonst nur die Zahl der Artikel)
    keep_days: int = 30

    # Zeitplan / Server
    digest_time: str = "06:30"
    tz: str = "Europe/Berlin"
    run_on_start: bool = False
    public_url: str = "http://localhost:8080"
    feed_token: str = ""
    http_port: int = 8080

    # Pfade
    data_dir: Path = Path("/data")
    config_dir: Path = Path("/config")

    @property
    def feed_path(self) -> str:
        return f"/{self.feed_token}/feed.xml" if self.feed_token else "/feed.xml"

    @property
    def feed_base(self) -> str:
        """Öffentliche Basis-URL inkl. geheimem Pfad, z. B. https://digest.example.org/<token>"""
        return self.public_url.rstrip("/") + (f"/{self.feed_token}" if self.feed_token else "")

    @property
    def feed_url(self) -> str:
        return self.public_url.rstrip("/") + self.feed_path

    @property
    def interests_file(self) -> Path:
        """Das gültige Interessenprofil: die Fassung aus dem Editor der Status-Seite (data/), sonst config/.
        config/ ist im Container schreibgeschützt eingebunden; der Editor schreibt deshalb nach data/."""
        edited = self.data_dir / "interests.md"
        return edited if edited.exists() else self.config_dir / "interests.md"

    @property
    def laya_questions_file(self) -> Path:
        """Der gültige Laya-Fragenkatalog: die Fassung aus dem Dashboard (data/), sonst config/."""
        edited = self.data_dir / "laya_questions.json"
        return edited if edited.exists() else self.config_dir / "laya_questions.json"

    def models_line(self) -> str:
        """Welche Modelle tatsächlich verwendet werden – fürs Log bei Start und Lauf."""
        scoring = ("Laya-Wert (kein LLM)" if self.scoring_provider == "none"
                   else f"{self.scoring_provider}:{self.scoring_model}")
        return f"Modelle: Bewertung {scoring}, Auszüge {self.summary_provider}:{self.summary_model}"

    @classmethod
    def from_env(cls, overrides: bool = True, strict: bool = False) -> "Settings":
        """overrides=False: nur die .env. strict=True: bei ungültiger Kombination mit Werten aus der
        Status-Seite abbrechen, statt still auf die .env zurückzufallen (zum Prüfen vor dem Speichern)."""
        global _preset, _overrides
        name = (os.environ.get("PRESET") or "").strip().lower()
        if name and name not in PRESETS:
            raise SystemExit(f"PRESET={name!r} kenne ich nicht – möglich: {', '.join(PRESETS)} (oder leer lassen)")
        _preset = PRESETS.get(name, {})
        if overrides and _bool("SETTINGS_UI", True):
            from . import overrides as ov
            _overrides = ov.load(Path(_env("DATA_DIR", "/data") or "/data"))
        try:
            s = cls._from_env()
        except SystemExit as e:
            if not _overrides or strict:
                raise
            # Ein Wert aus der Seite passt nicht zur .env: lieber mit der .env weiterlaufen als gar nicht
            import logging
            logging.getLogger("feed-digestive").warning(
                "Einstellungen aus der Status-Seite ignoriert, Konfiguration wäre ungültig: %s", e)
            _overrides = {}
            s = cls._from_env()
        finally:
            _preset, _overrides = {}, {}
        s.preset = name
        return s

    @classmethod
    def _from_env(cls) -> "Settings":
        # PRIVACY=strict ändert nur Standardwerte – was in der .env einzeln steht, gilt weiterhin
        privacy = (_env("PRIVACY", "standard") or "standard").lower()
        strict = privacy == "strict"
        s = cls(
            privacy=privacy,
            source=(_env("SOURCE", "miniflux") or "miniflux").lower(),
            greader_url=(_env("GREADER_URL") or "").rstrip("/"),
            greader_user=_env("GREADER_USER", "") or "",
            greader_password=_env("GREADER_PASSWORD", "") or "",
            greader_app_id=_env("GREADER_APP_ID", "") or "",
            greader_app_key=_env("GREADER_APP_KEY", "") or "",
            greader_labels=_list("GREADER_LABELS"),
            miniflux_url=(_env("MINIFLUX_URL") or "").rstrip("/"),
            miniflux_token=_env("MINIFLUX_API_TOKEN", "") or "",
            select_from=(_env("SELECT_FROM", "unread") or "unread").lower(),
            unread_max_age_days=_int("UNREAD_MAX_AGE_DAYS", 30),
            lookback_hours=_int("LOOKBACK_HOURS", 24),
            max_entries=_int("MAX_ENTRIES", 400),
            only_unread=_bool("ONLY_UNREAD", False),
            category_ids=_list("CATEGORY_IDS"),
            exclude_feed_ids=_list("EXCLUDE_FEED_IDS"),
            exclude_titles=_exclude_titles(),
            use_starred=_bool("USE_MINIFLUX_STARRED", not strict),
            scoring_provider=(_env("SCORING_PROVIDER", "anthropic") or "").lower(),
            scoring_model=_env("SCORING_MODEL", "") or "",
            summary_provider=(_env("SUMMARY_PROVIDER", "anthropic") or "").lower(),  # leer: siehe unten
            summary_model=_env("SUMMARY_MODEL", "") or "",
            scoring_batch_size=_int("SCORING_BATCH_SIZE", 40),
            prefilter=(_env("PREFILTER", "none") or "none").lower(),
            prefilter_keep=_int("PREFILTER_KEEP", 40),
            prefilter_min=float(_env("PREFILTER_MIN", "2.0") or 2.0),
            prefilter_per_topic=_int("PREFILTER_PER_TOPIC", 2),
            prefilter_explore=_int("PREFILTER_EXPLORE", 5),
            learn_from_llm=_bool("LEARN_FROM_LLM", True),
            laya_model=_env("LAYA_MODEL", "auto") or "auto",
            laya_max_len=_int("LAYA_MAX_LEN", 1024),
            laya_batch_size=_int("LAYA_BATCH_SIZE", 8),
            laya_max_hours=_float("LAYA_MAX_HOURS", 0),
            embeddings=_bool("EMBEDDINGS", _installed("fastembed")),  # Standard: an, wenn im Image
            embedding_model=_env("EMBEDDING_MODEL", cls.embedding_model) or cls.embedding_model,
            dedup_similarity=float(_env("DEDUP_SIMILARITY", "0.75") or 0.75),
            dedup_days=_int("DEDUP_DAYS", 14),
            group_topics=_bool("GROUP_TOPICS", True),
            similar_min=float(_env("SIMILAR_MIN", "0.55") or 0.55),
            track_clicks=_bool("TRACK_CLICKS", True),
            reader_proxy=_bool("READER_PROXY", False),
            signal_half_life_days=max(0.0, _float("SIGNAL_HALF_LIFE_DAYS", 30.0)),
            read_signal=_bool("READ_SIGNAL", False),
            learn=_bool("LEARN", True),
            learn_max_share=max(0.0, min(1.0, _float("LEARN_MAX_SHARE", 0.3))),
            feedback_days=_int("FEEDBACK_DAYS", 7),
            explore_slots=_int("EXPLORE_SLOTS", 1),
            examples_in_prompt=_int("EXAMPLES_IN_PROMPT", 0 if strict else 120),
            summary_profile=(_env("SUMMARY_PROFILE", "lean" if strict else "full") or "full").lower(),
            top_n=_int("TOP_N", 10),
            min_score=_int("MIN_SCORE", 6),
            min_items=_int("MIN_ITEMS", 5),
            max_per_topic=_int("MAX_PER_TOPIC", 3),
            floor_score=_int("FLOOR_SCORE", 3),
            output_language=_env("OUTPUT_LANGUAGE", "Deutsch") or "Deutsch",
            feed_mode=(_env("FEED_MODE", "daily") or "daily").lower(),
            feed_title=_env("FEED_TITLE", "Mein Tages-Digest") or "Mein Tages-Digest",
            status_password=_env("STATUS_PASSWORD", "") or "",
            settings_ui=_bool("SETTINGS_UI", True),
            ntfy_url=_env("NTFY_URL", "") or "",
            ntfy_token=_env("NTFY_TOKEN", "") or "",
            bark_url=_env("BARK_URL", "") or "",
            bark_icon="" if (_env("BARK_ICON", BARK_ICON) or "").lower() in ("off", "false", "0", "none")
            else (_env("BARK_ICON", BARK_ICON) or ""),
            notify_details=_bool("NOTIFY_DETAILS", False),
            keep_days=_int("KEEP_DAYS", 30),
            digest_time=_env("DIGEST_TIME", "06:30") or "06:30",
            tz=_env("TZ", "Europe/Berlin") or "Europe/Berlin",
            run_on_start=_bool("RUN_ON_START", False),
            public_url=(_env("PUBLIC_URL", "http://localhost:8080") or "").rstrip("/"),
            feed_token=_env("FEED_TOKEN", "") or "",
            http_port=_int("HTTP_PORT", 8080),
            data_dir=Path(_env("DATA_DIR", "/data") or "/data"),
            config_dir=Path(_env("CONFIG_DIR", "/config") or "/config"),
        )
        # Ein Modell für alles: Fehlen SUMMARY_PROVIDER und SUMMARY_MODEL, schreibt das Bewertungsmodell auch die Auszüge
        if not _env("SUMMARY_PROVIDER") and not _env("SUMMARY_MODEL") and s.scoring_provider != "none":
            s.summary_provider, s.summary_model = s.scoring_provider, s.scoring_model
        if s.laya_model.lower() == "vega":  # vega ist nicht mehr dabei
            import logging
            logging.getLogger("feed-digestive").warning("LAYA_MODEL=vega gibt es nicht mehr – nehme auto. "
                                                        "Zeile LAYA_MODEL aus der .env löschen.")
            s.laya_model = "auto"
        s._apply_articles(_env("ARTICLES", "") or "")
        s.validate()
        return s

    def _apply_articles(self, value: str) -> None:
        """ARTICLES=8-10: mindestens 8, höchstens 10 Artikel pro Digest, Zufallsfund eingerechnet.
        ARTICLES=10: immer bis zu 10. Ersetzt die alten TOP_N und MIN_ITEMS (die gelten nur noch ohne ARTICLES)."""
        value = value.replace(" ", "")
        if not value:
            return
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", value)
        if not m:
            raise SystemExit(f"ARTICLES={value!r} verstehe ich nicht – Beispiel: ARTICLES=8-10")
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        if not (0 <= lo <= hi and hi >= 1):
            raise SystemExit(f"ARTICLES={value}: erst die kleinere, dann die größere Zahl, z. B. 8-10 (0-10 = nie auffüllen)")
        self.top_n = hi
        # MIN_ITEMS zählt nur reguläre Artikel; der Zufallsfund kommt erst ab EXPLORE_MIN_REGULAR dazu
        regular = lo - self.explore_slots
        self.min_items = regular if regular >= self.explore_min_regular else lo

    def validate(self) -> None:
        errors = []
        if self.source == "miniflux":
            if not self.miniflux_url:
                errors.append("MINIFLUX_URL fehlt")
            if not self.miniflux_token:
                errors.append("MINIFLUX_API_TOKEN fehlt")
        elif self.source == "greader":
            for key, val in (("GREADER_URL", self.greader_url), ("GREADER_USER", self.greader_user),
                             ("GREADER_PASSWORD", self.greader_password)):
                if not val:
                    errors.append(f"{key} fehlt")
        else:
            errors.append("SOURCE muss 'miniflux' oder 'greader' sein")
        if self.privacy not in ("standard", "strict"):
            errors.append("PRIVACY muss 'standard' oder 'strict' sein")
        if self.summary_profile not in ("full", "lean"):
            errors.append("SUMMARY_PROFILE muss 'full' oder 'lean' sein")
        if self.select_from not in ("unread", "new"):
            errors.append("SELECT_FROM muss 'unread' oder 'new' sein")
        if self.prefilter not in ("none", "laya", "embeddings"):
            errors.append("PREFILTER muss 'none', 'laya' oder 'embeddings' sein")
        if self.scoring_provider == "none" and self.prefilter != "laya":
            errors.append("SCORING_PROVIDER=none geht nur zusammen mit PREFILTER=laya")
        for stage, prov, model in (("SCORING", self.scoring_provider, self.scoring_model),
                                   ("SUMMARY", self.summary_provider, self.summary_model)):
            if stage == "SCORING" and prov == "none":
                continue
            if prov not in PROVIDERS:
                errors.append(f"{stage}_PROVIDER '{prov}' unbekannt (möglich: {', '.join(PROVIDERS)})")
            if not model:
                errors.append(f"{stage}_MODEL fehlt")
        if self.feed_mode not in ("daily", "items"):
            errors.append("FEED_MODE muss 'daily' oder 'items' sein")
        if errors:
            raise SystemExit("Konfigurationsfehler:\n  - " + "\n  - ".join(errors))
