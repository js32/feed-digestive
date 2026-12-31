"""Lokaler Vorfilter mit Laya (https://laya.convaiinnovations.com/).

Laya ist ein kleines Entscheidungsmodell (BERT-Encoder, ~320–420 Mio. Parameter), das
festgelegte Fragen (Ja/Nein, Skala, Auswahl) in einem Durchgang mit Wahrscheinlichkeiten
beantwortet. Es erzeugt keinen Text und läuft auf CPU – kein Artikel verlässt den Server.

Die Fragen stehen in config/laya_questions.json. Aus den Antworten wird ein Wert 0–10
berechnet:

    relevanz = max(gewicht_i * P(thema_i))          # passt der Artikel zu einem Interesse?
    tiefe    = Skalenwert / (Stufen - 1)            # 0 = Meldung … 1 = herausragend
    malus    = max(P(ausschluss_j))                 # PR, Clickbait, Promi …
    wert     = 10 * relevanz * (0.4 + 0.6 * tiefe) * (1 - 0.8 * malus)
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import time
from pathlib import Path

log = logging.getLogger(__name__)

STATE_CHARS = 2500  # ~600–800 Token, passt in den 1024er-Kontext


class LayaFilter:
    def __init__(self, questions_file: Path, model: str = "multilingual",
                 device: str | None = None, max_len: int = 1024, batch_size: int = 8,
                 on_chunk=None, max_seconds: float = 0):
        try:
            from laya import Router  # schwere Abhängigkeit (torch) – nur bei Bedarf laden
        except ImportError as e:
            raise SystemExit(
                "PREFILTER=laya, aber das Paket 'laya' ist nicht installiert. "
                "Image mit  docker compose build --build-arg WITH_LAYA=1  bauen."
            ) from e
        # im Container erkennt PyTorch die freigegebenen Kerne nicht immer richtig
        threads = int(os.environ.get("LAYA_THREADS", "0") or 0) or available_cpus()
        import torch
        torch.set_num_threads(threads)
        log.info("Laya: %d CPU-Threads", threads)
        self.on_chunk = on_chunk  # wird nach jedem Block mit den fertigen Artikeln aufgerufen
        self.max_seconds = max_seconds  # LAYA_MAX_HOURS: danach aufhören, der Rest kommt im nächsten Lauf
        self.spec = load_questions(questions_file)
        self.version = questions_version(self.spec)
        self.legacy_version = _legacy_version(self.version)
        # "auto": Laya erkennt die Sprache je Artikel – Englisch -> genaueres englisches
        # Modell, alles andere -> multilingual. Sonst fest vorgegebenes Modell.
        self.model = None if (model or "").lower() == "auto" else model
        self.max_len = max_len
        self.batch_size = batch_size
        try:
            from importlib.metadata import version
            self.laya_version = version("laya")
        except Exception:  # noqa: BLE001
            self.laya_version = "?"
        # Das Image legt Laya 0.5.3 fest, mit den bewährten Encodern. Den Sprachmodell-Leser "vega" schaltet Laya 0.5
        # von selbst ein, sobald das Paket vegaml installiert ist – hier ausdrücklich aus. vega wurde getestet und
        # verworfen: auf einer CPU rund 200 s pro Artikel, fast 5 GB RAM, und die Rangfolge passte schlecht zu Mistral.
        kwargs = {"device": device or os.environ.get("LAYA_DEVICE") or None, "max_loaded": 1}
        if not self.laya_version.startswith("0.4"):
            kwargs["vega"] = False  # 0.4 kennt den Parameter nicht
        self.router = Router(**kwargs)
        log.info("Laya %s, Modell %s", self.laya_version, self.model or "auto")
        self.questions = self._build_questions()

    # ------------------------------------------------------------------
    def _build_questions(self) -> dict:
        q = {}
        for tid, t in self.spec["topics"].items():
            q[f"topic_{tid}"] = {"type": "noul", "instructions": t["question"]}
        d = self.spec["depth"]
        q["depth"] = {"type": "score", "instructions": d["question"], "criteria": d["levels"]}
        for pid, p in self.spec["penalties"].items():
            q[f"penalty_{pid}"] = {"type": "noul", "instructions": p["question"]}
        return q

    def _state(self, it: dict) -> str:
        return (f"Source: {it['feed']}\nTitle: {it['title']}\n\n"
                f"{it['text'][:STATE_CHARS]}")

    def features(self, answers: dict) -> dict:
        """Laya-Antworten als Zahlen 0–1 – Grundlage fürs Lernen."""
        f = {}
        for tid in self.spec["topics"]:
            f[f"topic_{tid}"] = round(float(answers.get(f"topic_{tid}", {}).get("noul", 0.0)), 4)
        levels = len(self.spec["depth"]["levels"])
        f["depth"] = round(float(answers.get("depth", {}).get("score", 0.0)) / max(1, levels - 1), 4)
        for pid in self.spec["penalties"]:
            f[f"penalty_{pid}"] = round(float(answers.get(f"penalty_{pid}", {}).get("noul", 0.0)), 4)
        return f

    def labels(self) -> dict:
        lab = {f"topic_{k}": "Thema " + v.get("label", k) for k, v in self.spec["topics"].items()}
        lab["depth"] = "Tiefe"
        lab.update({f"penalty_{k}": "Malus " + v.get("label", k) for k, v in self.spec["penalties"].items()})
        return lab

    def feature_keys(self) -> set[str]:
        return ({f"topic_{t}" for t in self.spec["topics"]} | {"depth"}
                | {f"penalty_{p}" for p in self.spec["penalties"]})

    def combine(self, answers: dict) -> tuple[float, str]:
        return self.combine_features(self.features(answers))

    def combine_features(self, f: dict) -> tuple[float, str]:
        topics = self.spec["topics"]
        rel_best, rel_id = 0.0, ""
        for tid, t in topics.items():
            p = float(f.get(f"topic_{tid}", 0.0)) * float(t.get("weight", 1.0))
            if p > rel_best:
                rel_best, rel_id = p, tid
        depth = float(f.get("depth", 0.0))
        malus, mal_id = 0.0, ""
        for pid in self.spec["penalties"]:
            p = float(f.get(f"penalty_{pid}", 0.0))
            if p > malus:
                malus, mal_id = p, pid
        value = 10 * rel_best * (0.4 + 0.6 * depth) * (1 - 0.8 * malus)
        why = f"Thema: {topics[rel_id].get('label', rel_id) if rel_id else '–'} ({rel_best:.2f}), Tiefe {depth:.2f}"
        if malus >= 0.5:
            why += f", Malus: {self.spec['penalties'][mal_id].get('label', mal_id)}"
        return round(value, 2), why

    def score(self, items: list[dict], learner=None, distilled=None) -> None:
        """Setzt it['prefilter'] (0–10), it['prefilter_why'] und it['laya_features'].

        Artikel mit passenden Merkmalen aus einem früheren Lauf (it['laya_features'] mit
        denselben Fragen) werden nicht neu durch Laya geschickt."""
        keys = self.feature_keys()
        # neu bewerten, wenn Fragen dazukamen/wegfielen ODER ihr Wortlaut sich geändert hat
        todo = [it for it in items if set((it.get("laya_features") or {}).keys()) != keys
                or (it.get("laya_v") or self.legacy_version) != self.version]
        if len(todo) < len(items):
            log.info("Laya: %d Artikel aus früheren Läufen übernommen, %d neu zu bewerten",
                     len(items) - len(todo), len(todo))
        if todo:
            # neueste zuerst: Reicht die Zeit nicht für alle, sind wenigstens die frischen Artikel bewertet
            todo.sort(key=lambda it: str(it.get("published") or ""), reverse=True)
            done = self._run_laya(todo)
            for it in todo[done:]:
                it["_laya_pending"] = True
        for it in items:
            if it.get("_laya_pending"):  # nicht stempeln, sonst gälte der Artikel morgen als erledigt
                it["prefilter"], it["prefilter_why"] = None, "noch nicht von Laya bewertet"
                continue
            it["laya_v"] = self.version
            it["prefilter"], it["prefilter_why"] = self.combine_features(it["laya_features"])
            if distilled is not None and distilled.active:
                formula = it["prefilter"]
                it["prefilter"] = distilled.blend(formula, it["laya_features"])
                it["prefilter_why"] += f", aus LLM gelernt {10 * distilled.prob(it['laya_features']):.1f}"
            if learner is not None and learner.active:
                formula = it["prefilter"]
                it["prefilter"] = learner.blend(formula, it["laya_features"])
                it["prefilter_why"] += f", gelernt {learner.prob(it['laya_features']):.2f} (Formel {formula})"

    def _run_laya(self, items: list[dict]) -> int:
        """Bewertet items der Reihe nach; gibt zurück, wie viele fertig sind (bei LAYA_MAX_HOURS evtl. nicht alle)."""
        chunk_size = max(1, int(os.environ.get("LAYA_CHUNK", "32") or 32))
        if not self.model:
            # LAYA_MODEL=auto: erst alle englischen, dann alle übrigen Artikel. Gemischte Blöcke ließen den
            # Router bei jedem Block zwischen den Modellen wechseln (je ~1–2 GB neu laden) – das kostet mehr
            # als das Bewerten selbst. So wird pro Lauf höchstens einmal gewechselt.
            try:
                from laya.lang import analyse
                items = sorted(items, key=lambda it: not analyse(self._state(it)).get("is_english"))
            except Exception:  # Erkennung ist nur eine Optimierung
                pass
        used: dict[str, int] = {}
        start = time.monotonic()
        done = 0
        for i in range(0, len(items), chunk_size):
            if self.max_seconds and time.monotonic() - start >= self.max_seconds:
                log.info("Laya: Zeitgrenze von %.1f h erreicht – %d von %d Artikeln bewertet, der Rest kommt "
                         "im nächsten Lauf", self.max_seconds / 3600, done, len(items))
                break
            chunk = items[i:i + chunk_size]
            requests = []
            for it in chunk:
                req = {"state": self._state(it), "questions": self.questions, "max_len": self.max_len}
                if self.model:
                    req["model"] = self.model
                requests.append(req)
            results = self.router.predict_batch(requests, batch_size=self.batch_size, sort_by_length=True)
            for it, res in zip(chunk, results):
                it["laya_features"] = self.features(res.get("answers", {}))
                # sofort stempeln: on_chunk speichert den Artikel gleich, mit alter Version wäre er morgen wieder dran
                it["laya_v"] = self.version
                it["_laya_fresh"] = True
                m = (res.get("routing") or {}).get("model", "?")
                used[m] = used.get(m, 0) + 1
            done = i + len(chunk)
            elapsed = time.monotonic() - start
            eta = elapsed / done * (len(items) - done)
            log.info("Laya: %d/%d Artikel (%.1f s/Artikel, Rest ca. %d min)",
                     done, len(items), elapsed / done, eta // 60)
            if self.on_chunk:
                self.on_chunk(chunk)
        log.info("Laya-Modelle: %s", ", ".join(f"{m} {n}×" for m, n in sorted(used.items())))
        return done


def available_cpus() -> int:
    """Kerne, die dieser Container nutzen darf: cgroup-Grenze (docker cpus:), sonst CPU-Zuteilung."""
    try:  # cgroup v2: "200000 100000" = 2 Kerne, "max 100000" = keine Grenze
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            return max(1, round(int(quota) / int(period)))
    except (OSError, ValueError):
        pass
    try:  # cgroup v1
        quota = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us").read_text())
        period = int(Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us").read_text())
        if quota > 0:
            return max(1, round(quota / period))
    except (OSError, ValueError):
        pass
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except AttributeError:
        return max(1, os.cpu_count() or 1)


def load_questions(path: Path) -> dict:
    if not path.exists():
        raise SystemExit(f"{path} fehlt – Vorlage aus config.example/ kopieren")
    spec = json.loads(path.read_text(encoding="utf-8"))
    for key in ("topics", "depth", "penalties"):
        if key not in spec:
            raise SystemExit(f"{path}: Abschnitt '{key}' fehlt")
    if len(spec["depth"].get("levels", [])) < 2:
        raise SystemExit(f"{path}: depth.levels braucht mindestens 2 Stufen")
    return spec


def apply_prefilter(items: list[dict], flt: LayaFilter, keep: int, min_value: float,
                    learner=None, min_keep: int = 0, per_topic: int = 0, explore: int = 0,
                    distilled=None, reuse_scores: bool = False) -> list[dict]:
    """Die besten `keep` Artikel fürs LLM. Vorher bekommt jedes Thema bis zu `per_topic` Plätze
    (seltene Themen gehen sonst unter), danach kommen `explore` Zufallsartikel von unterhalb der
    Schwelle dazu – das LLM bewertet sie mit, so lernt Laya auch aus dem, was es aussortiert hätte.

    Mit reuse_scores belegen Artikel, die das LLM schon benotet hat, keinen dieser Plätze: Sie kosten
    nichts mehr und bleiben mit ihrer Note im Rennen. Sonst blockieren gut vorsortierte, aber nie
    gezeigte Artikel jeden Tag dieselben Plätze, und kaum etwas Neues kommt beim LLM an."""
    flt.score(items, learner, distilled)
    # Zeitgrenze erreicht: Unbewertete warten auf den nächsten Lauf – außer sie haben schon eine LLM-Note
    pending = [it for it in items if it.get("_laya_pending")
               and not (reuse_scores and it.get("cached_score") is not None)]
    if pending:
        log.info("Vorfilter: %d Artikel warten auf Laya (nächster Lauf)", len(pending))
        waiting = {id(it) for it in pending}
        items = [it for it in items if id(it) not in waiting]
    scored = [it for it in items if reuse_scores and it.get("cached_score") is not None]
    for it in scored:
        it["prefilter_via"] = "scored"
    scored_ids = {it["id"] for it in scored}
    items = [it for it in items if it["id"] not in scored_ids]
    ranked = sorted(items, key=lambda it: -it["prefilter"])
    kept, ids = [], set()

    def take(it, via: str = "score") -> bool:
        if it["id"] not in ids and len(kept) < keep:
            it["prefilter_via"] = via  # für "Warum steht das hier?"
            kept.append(it)
            ids.add(it["id"])
            return True
        return False

    quota = 0
    if per_topic > 0:
        keys = [f"topic_{t}" for t in flt.spec["topics"]]

        def primary(it):  # das Thema, zu dem der Artikel am stärksten passt
            f = it["laya_features"]
            k = max(keys, key=lambda k: f.get(k, 0.0))
            return k if f.get(k, 0.0) >= 0.5 else None

        # kleine Themen zuerst, damit große ihnen keine Plätze wegnehmen; jedes Thema bekommt
        # bevorzugt Artikel, deren Hauptthema es ist – sonst füllen Technik-Artikel, die nebenbei
        # auch "Philosophie" streifen, die Philosophie-Plätze
        counts = {k: sum(1 for it in ranked if primary(it) == k) for k in keys}
        for key in sorted(keys, key=lambda k: counts[k]):
            fits = [it for it in ranked if it["laya_features"].get(key, 0) >= 0.5
                    and it["prefilter"] >= min_value / 2]
            fits.sort(key=lambda it: (primary(it) != key, -it["laya_features"][key] * it["prefilter"]))
            got = 0
            for it in fits:
                if got >= per_topic:
                    break
                if it["id"] in ids:
                    continue
                if take(it, "topic:" + flt.spec["topics"][key.removeprefix("topic_")].get("label", key)) is not False:
                    quota += 1
                    got += 1
    for it in ranked:
        if it["prefilter"] >= min_value:
            take(it)
    # an dünnen Tagen genug für das LLM übrig lassen – Laya ist nur ein grobes Sieb
    for it in ranked:
        if len(kept) >= min(min_keep, keep):
            break
        take(it, "fill")
    rest = [it for it in ranked if it["id"] not in ids]
    sample = random.sample(rest, min(explore, len(rest))) if explore > 0 else []
    for it in sample:
        it["laya_explore"] = True
        it["prefilter_via"] = "explore"
        kept.append(it)
    _log_topics(flt, items, kept)
    log.info("Vorfilter: %d von %d Artikeln behalten (%d über Themen-Mindestplätze, %d zur Kontrolle "
             "zufällig von unten; bester Wert %.1f, Schwelle %.1f)%s", len(kept), len(items), quota, len(sample),
             ranked[0]["prefilter"] if ranked else 0, min_value,
             f", dazu {len(scored)} schon benotete" if scored else "")
    return kept + scored


def questions_version(spec: dict) -> str:
    """Fingerabdruck des Fragenkatalogs (Wortlaut zählt) – ändert er sich, wird neu bewertet."""
    # nur der Wortlaut zählt – Gewichte und Bezeichnungen ändern Layas Antworten nicht
    raw = json.dumps({"topics": {k: v.get("question") for k, v in spec["topics"].items()},
                      "depth": [spec["depth"].get("question"), spec["depth"].get("levels")],
                      "penalties": {k: v.get("question") for k, v in spec["penalties"].items()}},
                     sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode()).hexdigest()[:10]


def _legacy_version(current: str) -> str:
    """Einträge aus der Zeit vor der Versionierung haben keine Fragen-Version. Sie gelten für den
    Katalog, der beim ersten Start mit Versionierung aktiv war – ändert er sich danach, werden auch
    sie neu bewertet."""
    path = Path(os.environ.get("DATA_DIR", "/data")) / "laya_legacy_version.txt"
    try:
        return path.read_text(encoding="utf-8").strip() or current
    except FileNotFoundError:
        try:
            path.write_text(current, encoding="utf-8")
        except OSError:
            pass
        return current


def _log_topics(flt: LayaFilter, items: list[dict], kept: list[dict]) -> None:
    """Welches Thema wie oft durchkam – macht sichtbar, ob die Vorauswahl einseitig ist."""
    labels = {f"topic_{k}": t.get("label", k) for k, t in flt.spec["topics"].items()}

    def best(it):
        f = it.get("laya_features") or {}
        k = max(labels, key=lambda k: f.get(k, 0.0))
        return labels[k] if f.get(k, 0.0) >= 0.5 else "ohne Thema"

    total, passed = {}, {}
    for it in items:
        total[best(it)] = total.get(best(it), 0) + 1
    for it in kept:
        passed[best(it)] = passed.get(best(it), 0) + 1
    parts = [f"{t} {passed.get(t, 0)}/{n}" for t, n in sorted(total.items(), key=lambda x: -passed.get(x[0], 0))]
    log.info("Vorauswahl nach Thema (durchgelassen/Kandidaten): %s", ", ".join(parts))
