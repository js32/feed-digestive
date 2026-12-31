# Changelog

## Unreleased

- Laya questions on the Interessenprofil page: view and, signed in, edit label, question and weight. Saved to
  `data/laya_questions.json` (wins over `config/`, resettable, with history). Warns that a changed question
  re-rates all articles.
- `laya-report` during a re-rating: the overall match and the over/underrated lists no longer mix new Laya
  answers with the Laya value from the old catalogue (that value is only written at the end of the run).
- Status page on phones: key figures in one row, the run as a compact step bar with one status line, all other
  cards folded (tap the header to open; the device remembers which ones are open).
- `LAYA_MAX_HOURS`: time limit for Laya. After it the digest is built from what is rated, the rest follows next
  run, newest articles first. A changed question catalogue no longer means a day or two without a digest.
- `FEED_MODE=items`: articles of a digest are one second apart in rank order, so every reader shows the best one
  on top. Before, all had the same time and Miniflux and Reeder sorted them differently. Only for new digests.
- Status login stays signed in when the page is opened from outside (push notification, reader, mail): the
  cookie is `SameSite=Lax` instead of `Strict`, which browsers didn't send on such links. Changes stay
  protected by the CSRF header. After signing in you land on the page you opened, not always on the status page.
- Settings and interest profile are pages of their own (`/status/settings`, `/status/interests`, via the cog
  menu, like the help page) instead of fold-out cards at the bottom of the status page. Old `#einstellungen` and
  `#profil` links forward there.
- `laya-report` checks both against you: how often Laya and the LLM rate a clicked or starred article above one
  you saw and left alone. If the LLM misses your taste, tuning Laya towards it doesn't help – sharpen `interests.md`.
- Labelled ads are dropped before the pre-filter: titles starting with `[Sponsor]`, `(Anzeige)`, `Anzeige:` and
  similar (`EXCLUDE_TITLES`, `none` turns it off). Laya kept rating them as ordinary articles.
- Test option `READER_PROXY`: fixes broken relative links in reader views that load the click-counting link
  (Reeder resolves them against the digest server → 404). The link serves the text your feed reader already has, with `<base href>`;
  teasers still redirect.
- Fewer settings to think about, same digest. Effective settings were compared field by field before and after
  for a real installation and the defaults: identical.
  - Removed: `STAR_POLL_MINUTES` (fixed at 15), `EXPLORE_MIN_REGULAR` (fixed at 4), the old name `NTFY_DETAILS`
    (use `NOTIFY_DETAILS`), and the `OPEN_PIXEL` measurement with `opens-report` and its report button. Old
    pixel images in reader entries are still served, nothing is logged. The 👍/👎 links of v1.1 now return 404.
  - `TOP_N` and `MIN_ITEMS` are replaced by `ARTICLES`; they still work while `ARTICLES` is not set.
    `ARTICLES=0-10` never tops up (the old `MIN_ITEMS=0`).
  - At start-up (and with `check`) the log names `.env` lines that are no longer read or should be replaced.
  - Kept on purpose, though rarely changed: `ONLY_UNREAD` (narrows `SELECT_FROM=new`), `TRACK_CLICKS` (direct
    links without the redirect), `SCORING_BATCH_SIZE` (smaller batches for local models), `FEEDBACK_DAYS`, the
    Laya memory settings and all privacy settings.
- New installations need less: without `SUMMARY_PROVIDER` and `SUMMARY_MODEL` the scoring model writes the excerpts
  too, and embeddings are on whenever the image includes them (`EMBEDDINGS=false` still turns them off).
- `.env.example` is down from 184 to about 35 lines: only what every installation needs. The README's settings
  reference opens with the four everyday settings, which are also on the status page.
- Settings card: four everyday questions on top as plain-language choices – when (run time), how many articles,
  how picky (`MIN_SCORE`: generous 5 / normal 6 / picky 7 / very picky 8) and how varied (`MAX_PER_TOPIC`) – each
  with "eigener Wert …" for any other value. Everything else is folded under "Für Fortgeschrittene". The run time
  field always shows the time in effect.
- Laya is pinned to 0.5.3 with its classic encoders; the option `LAYA_VERSION` is gone. Its language-model reader
  "vega" is removed together with `WITH_VEGA` and `LAYA_VEGA_READER`: tested on a real installation and dropped
  (about 200 s per article, nearly 5 GB of RAM, poor agreement with Mistral). The image no longer installs it and
  the filter switches it off explicitly. `LAYA_MODEL=vega` in an old `.env` falls back to `auto` with a warning;
  the old lines can be deleted. Default `DIGEST_MEM_LIMIT` is now `4g`, since Laya 0.5.3 needs a bit more than 3 GB.
- Interest profile editor on the status page (cog menu → Interessenprofil). Saves `data/interests.md`, which takes
  precedence over the read-only `config/interests.md`; reset goes back to it. Last 30 versions are kept in
  `data/interests.history/` and can be loaded back; a save is refused if the profile changed meanwhile. Warns about
  missing topics and unmatched `local-only` markers, shows the latest profile suggestion. All code that reads the
  profile now goes through `Settings.interests_file`.
- Settings, profile and help are now behind a cog menu at the top right instead of text links.
- The read-only note now says plainly that the server has no `STATUS_PASSWORD` (nginx's `auth_basic` does not count).
- Settings on the status page: the new **Einstellungen** card changes a fixed list of settings (run time,
  articles per digest, score thresholds, pre-filter amounts, learning, output language, feed mode and title, …).
  Stored in `data/settings.json`, takes precedence over `.env` (never written), applies from the next run; a new
  run time moves the scheduled run without a restart. Keys, addresses, providers, privacy options and container
  limits stay in `.env` only. Needs `STATUS_PASSWORD`; saving also needs a CSRF token and a same-origin JSON
  request. Changes are logged in `data/settings_log.jsonl`. `SETTINGS_UI=off` turns it off. If a value no longer
  fits the `.env`, the run ignores the page's values and says so in the log.
- Help page `…/status/help`, linked at the top of the status page: every card explained, terms, and what to
  change when the digest is too short, too mediocre or too one-sided.
- If an excerpt fails, the scoring model writes it instead (unless it is the same model, or the excerpt model is
  local and the scoring model is not). Before, the start of the original text appeared unmarked – often in
  English. If both fail, it is still the original text, now labelled "Kein Auszug möglich".
- Articles in another language than `OUTPUT_LANGUAGE` say so in the small print, e.g. "Artikel auf Englisch".
  The excerpt model names the language; nothing extra is sent.
- The pre-filter learns more boldly from the LLM scores: the brake against overfitting now eases with the number
  of scored articles (1/n, at most the old 0.05). On one real installation with 187 scored articles, a tenth of
  the brake's old strength raised the rank correlation with the LLM from 0.50 to 0.56 (cross-validated).
- Clicks and stars make up at most 30 % of the pre-filter score (`LEARN_MAX_SHARE`), before 80 %. At 80 % they
  pushed aside almost everything learned from the LLM scores.
- All `PREFILTER_KEEP` seats now go to articles the LLM has not scored yet. Before, already scored but never shown
  articles took the same seats every day, so with a large backlog only a few new articles reached the LLM. Scored
  articles stay candidates for the digest. Expect more LLM calls per run (at most `PREFILTER_KEEP` + `PREFILTER_EXPLORE`).
- Fix: after a change to `laya_questions.json`, Laya rated the same articles again in every run, and an aborted run
  lost its progress. Intermediate results were saved with the old catalogue version; now they carry the new one.
- `config.example/laya_questions.json` is now a ready-to-use starter catalogue with nine common topics instead of
  placeholders, and `laya-questions` names typical mix-ups as exclusions (privacy vs. pensions, history vs. news).
- The log names the models in use at container start and at the beginning of every run
  ("Modelle: Bewertung mistral:…, Auszüge mistral:…"), so a mistyped or missing `SCORING_MODEL` shows up at once.
- Fix: the same story could come back in a later digest. Embeddings only compared articles within one run, so the
  twin skipped today was still unread tomorrow and got picked then. Now candidates are also compared with the
  digests of the last `DEDUP_DAYS` (14) days, other feeds only, and skipped twins are remembered
  (`data/duplicates.jsonl`). Skips are in the log: "Gleiche Geschichte wie in einem früheren Digest".
- Addresses are recognised as equal despite more tracking suffixes (`fbclid`, `source=rss`, …), `m.`/`amp.` hosts
  and a different parameter order. Articles without an address no longer count as duplicates of each other.
- `deploy/update.sh` builds with `--pull`, so the Python base image gets its security updates too.
- Laya 0.5.x without vega: the image installs Laya's vega engine (`vegaml`) only with `WITH_VEGA=1`. So
  `LAYA_VERSION=0.5.3` gives the current Laya with the classic models and none of vega's moving parts.
- `constraints-laya.txt` no longer pins `vegaml`: its publisher deleted versions 0.17–0.19 from PyPI, which made
  `LAYA_VERSION=0.5.3` unbuildable. Laya 0.5.x stays an experiment; 0.4.11 remains the default.
- With Laya 0.5 the classic models now switch off the vega lane explicitly (Laya turns it on by itself when
  vegaml is installed). Note: in a real deployment, Laya 0.5.3 with `LAYA_MODEL=auto` ran out of memory at 3 GB
  where 0.4.11 had worked – keep `LAYA_VERSION` at 0.4.11 unless you have RAM to spare.
- Container stops in a second instead of after Docker's 10-second grace period: `init: true` in
  `docker-compose.yml` and a handler for the stop signal. Also cleans up finished run processes.
- **Laya 0.5 to try:** `LAYA_VERSION=0.5.3` in `.env` builds the image with the current Laya (default stays
  0.4.11). It adds `LAYA_MODEL=vega`, a small language model as reader instead of the classic encoders – likely
  better with German, but 3+ GB of RAM and slower on a CPU. Dependencies are pinned in `constraints-laya.txt`.
- **`python -m app laya-try MODEL [N]`** measures a Laya model on your own most recently scored articles: time
  per article, peak memory, rank correlation with Mistral's scores and how many of Mistral's best land in the
  pre-filter's top third. Run it once per model to compare before switching. Saves nothing.

## v1.3 – 2026-11-24

Pull in what the selection missed, a login that iPhone Safari keeps, and memory that is freed after each run.

**Upgrading from v1.2:** set `STATUS_PASSWORD` in `.env`; if you followed v1.2 and added `auth_basic` to the
`/status` location in nginx, remove those two lines afterwards.

- **Memory is freed after each run:** the scheduled digest now runs in its own process. Before, it ran inside the
  web server, and Python kept the 1–2.5 GB of Laya/PyTorch after the run until the container restarted. If a run
  is killed for lack of memory, feed and status page keep working and you get a push message (ntfy/Bark).
- **"In den Digest"** on the status page: the best articles that just missed the digest ("Knapp nicht drin", now
  up to 8) get a button that adds them to the newest digest by hand – with title and excerpt, in their own
  section "Von dir nachgeholt" (↑), feed updated right away. Counts as the strongest learning signal (2.0, fades
  like the others); also used by the embedding pre-filter, `laya-report` and the profile suggestion. Needs the
  status page login, refuses while a run is active, never adds an article twice. With `FEED_MODE=daily` a picked
  article is an entry of its own (readers don't re-fetch a day's entry they already have).
- Fix: an article that reaches you through two feeds (the blog itself and an aggregator like Hacker News)
  could appear in two digests – each feed entry has its own id, and only the id was remembered as shown.
  Now the address (for good) and the title (for two weeks) of every shown article are checked too.
- **Login for the status page** (`STATUS_PASSWORD`): a form instead of the web server's password prompt, and a
  signed cookie that keeps the device signed in for six months – iPhone Safari kept forgetting the Basic Auth
  login and asked on every visit. Everything under `/status` is covered (page, data, logs, reports); eight wrong
  attempts lock the login for ten minutes. The nginx example no longer uses `auth_basic`.
- Status page: log lines show the date next to the time.
- Fix: excerpts failed with `'list' object has no attribute 'get'` when the model wrapped its answer in a list
  or the text contained square brackets and something after the JSON. Both are read correctly now.

## v1.2 – 2026-11-11

Hardening, tests and a clearer view of why an article was picked: status page behind a password, signals that
fade, topic feeds, push messages – and the 👍/👎 links are gone again.

**Learning**
- **👍/👎 links removed.** Readers that load the full article dropped them anyway. The negative side is covered
  by what was there from the start: an article shown in a digest and neither clicked nor starred counts as a
  negative example. Old votes in `feedback.jsonl` no longer count; old links answer with a short note (410).
  `VOTE_LINKS` is gone.
- **Signals fade** (`SIGNAL_HALF_LIFE_DAYS`, default 30): after one half-life a click, a star or a "shown, but
  left alone" counts half, after two a quarter – in the learned model and in the embedding pre-filter's
  favourites. `0` turns it off.
- `FEEDBACK_DAYS` now defaults to 7 instead of 3 – for people who leave digest entries unread as a to-do list.
- **Profile suggestion** (`python -m app profile-suggest`, also under Berichte on the status page): the summary
  model compares `interests.md` with what you clicked, starred and left alone and proposes what to add, sharpen
  or drop, with titles as evidence. Never applied automatically; not sent to a cloud provider with `PRIVACY=strict`.

**Output**
- **"Warum steht das hier?"** per article on the status page: selection path (regular, topic variety, filler,
  random pick), score with the LLM's reason, topic, pre-filter value and how the article got through (by value,
  seat for its topic, control sample), similarity to a starred article.
- **Topic feeds:** one feed per topic of your profile at `/<token>/topic/<topic>.xml`, listed on the status page.
  Older digests are filled in from the history. Topics are now also assigned without a pre-filter (from the
  bullets in `interests.md`), so `MAX_PER_TOPIC` works with `PREFILTER=none` too.
- **Push messages** via ntfy (`NTFY_URL`, `NTFY_TOKEN`) and/or Bark for iPhone (`BARK_URL`) when a digest is
  ready or a run fails; only the number of articles unless `NOTIFY_DETAILS=true`. `check` sends a test message. Bark messages carry the new project logo
  (`BARK_ICON`; loaded from the public repo, never from your secret feed path).
- nginx example: topic feeds passed through, `/v/` removed.
- Roadmap: Laya stays the core pre-filter, embeddings the light alternative; ONNX is an open item again.

**Security and privacy**
- Status page behind a password: the nginx example adds Basic Auth on top of the secret path – the page shows
  what you read, click and like, and the feed URL travels further than you'd think. README shows how to create
  the password file.
- Fix in the nginx example: the location for clicks and 👍/👎 needs quotes (the regex contains `{…}`) – without
  them nginx refused to load the config.
- Only `http(s)` links from feeds are used; `javascript:`/`data:` links and control characters are dropped
  before they reach the feed or a redirect.
- Clicks no longer count when a browser or link preview loads the link ahead of time
  (`Sec-Purpose: prefetch`), and link-preview fetchers like WhatsApp or `facebookexternalhit` count as bots.
- `.dockerignore`: the build context no longer includes `data/` (models, several GB), `.env` or `config/`.
- Laya dependencies pinned in `constraints-laya.txt` (PyTorch 2.15.0, transformers 5.22.1 …).

**Operation**
- `deploy/update.sh`: `git pull`, build while the old container keeps working, wait until no digest is running,
  then restart – a rebuild no longer kills a run.
- **Reports on the status page:** `learn`, `laya-report`, `privacy-report`, `opens-report` with one tap, with a
  copy button – no more copying long terminal output on a phone.
- Status page: the hint below the score chart no longer suggests a lower `MIN_SCORE` when the limit was the
  number of places (per digest, per feed, per topic).
- **`PRESET=small-server | laya | api-only`** fills in the matching defaults; anything set explicitly still wins.
  `.env.example` now starts with `PRESET=small-server`.

**Development**
- Tests (`python -m pytest tests`, 100+ tests, no models or network) and a GitHub Action running them on every push.

**LLM and selection**
- `REASONING_EFFORT=none`: if a model rejects `none`, `low` is tried before the parameter is dropped – Mistral
  Large 4 only knows low/medium/high and would otherwise think at full depth (its default). The provider's
  reason is logged; `check` leaves room for thinking models and warns about empty answers.
- Fix: the reasoning fallback crashed (`IndexError`) when several excerpts were written in parallel.
- README: "Small servers (little RAM)" – four levels from "everything via the API" to Laya `auto`.
- `check` reports Laya errors and frees the Laya model before the next tests.
- Rate limit: several simultaneous HTTP 429 answers from parallel requests now raise the learned delay
  once instead of doubling it per answer (20 → 40 → 65 s within a millisecond).
- Topic grouping: clearer instructions for headings (a common rubric name, never a row of loose keywords).
  Stays with the summary model – a small model (Mistral Small) wrote clumsy headings in a test.

## v1.1 – 2026-10-30

Selection quality and learning: rare topics get through, the pre-filter tunes itself, 👍/👎 per article.

- Topic grouping no longer fails on truncated answers: more room for the answer, a JSON retry with three times
  the token budget, and the start of a broken answer plus truncation (`finish_reason=length`) in the log.
- Seats per topic fixed: small topics are served first, and each topic's seats go to articles whose *main*
  topic it is – before, tech articles that also touched e.g. philosophy used up those seats.
- README: "Choosing a pre-filter" (none / embeddings / laya), shared self-tuning explained once, reader tips
  (don't let the reader replace digest entries with the full article), settings reference complete.
- **`PREFILTER=embeddings`** (new, not yet battle-tested): a light local pre-filter with the existing sentence embeddings instead of Laya –
  compares articles with the topics in `interests.md`, your examples, stars and 👍/👎. Seconds instead of hours,
  ~200 MB instead of ~2.5 GB RAM; seats per topic, control sample and both learning paths work unchanged.
- **Topic variety (`MAX_PER_TOPIC=3`):** the scoring LLM also assigns each article a topic; at most 3 per topic
  go in first, free seats go to other topics scoring up to one point below `MIN_SCORE`.
- **Laya tunes itself:** it learns from the LLM's scores which of its answers matter (`LEARN_FROM_LLM`),
  gets a random control sample from below the cut-off scored too (`PREFILTER_EXPLORE`), and every
  topic gets seats before the ranking (`PREFILTER_PER_TOPIC`) so rare interests survive.
- **`python -m app laya-questions`** writes a starter question catalogue from `interests.md`.
- Changing the wording of a Laya question now triggers re-scoring (question fingerprint per article);
  learning and `laya-report` only use answers to the current catalogue.
- Better default penalties: "news" covers war, attacks, disasters, crime and event dates; "promo" no
  longer hits articles about new products or models.
- **👍 mehr davon / 👎 weniger davon** under each article (`VOTE_LINKS`, on by default). 👍 counts
  more than a star (2.0 vs 1.5), 👎 is an equally strong negative example; the latest vote wins.
- **Weighted signals:** learning weights each example by its strongest signal – 👍 2.0, ★ 1.5, click 1.0,
  read 0.3. The status page shows all of them per article.
- **`READ_SIGNAL`** (off by default): read status of digest entries from Miniflux (`FEED_MODE=items`),
  bulk "mark all as read" ignored. Off because many people mark entries as read to tidy up.
- **`OPEN_PIXEL=log`** (experimental): measures whether the reader loads an invisible image only when
  an entry is opened; `opens-report` evaluates it. Does not count for learning.
- nginx example: new locations for `/v/` and `/p/`.
- Status page on phones: no more sideways scrolling; "similar to …" on its own shortened line.
- `LAYA_MODEL=auto`: articles are grouped by language before Laya runs, so each model is loaded once per
  run instead of switching (and reloading 1–2 GB) on every block of mixed articles.

## v1.0 – 2026-10-22

First stable release. Runs daily in production on a small VPS (2 vCPU, Miniflux, Mistral).

**Sources**
- Miniflux (native API) and every reader with the Google Reader API (FreshRSS, Inoreader,
  The Old Reader, BazQux, Tiny Tiny RSS / Nextcloud News via plugin)
- All unread articles as candidates (`SELECT_FROM=unread`) or only new ones; scores are cached,
  nothing is shown twice

**Selection**
- Local pre-filter with [Laya](https://laya.convaiinnovations.com/): per-article language routing
  (`LAYA_MODEL=auto`), editable question catalogue, news/PR/clickbait penalties, checkpoints and
  progress for long runs
- LLM scoring and excerpts with Anthropic, OpenAI, Mistral, OpenRouter, Gemini, Ollama or any
  OpenAI-compatible endpoint; separate providers for scoring and writing
- `ARTICLES=8-10`: minimum and maximum per digest, topped-up articles marked
- Local embeddings (optional): the same story from several sources only once, "similar to your
  starred article …"
- Topic sections, readable digest titles, "Warum lesen" first, 🎲 random pick against the filter bubble

**Learning**
- Clicks (via redirect on your own server, bots filtered) and stars from your reader train a
  small local model on top of Laya's answers; stars are picked up every 15 minutes
- `laya-report` shows which Laya questions help and where Laya and the LLM disagree

**Privacy**
- `PRIVACY=strict`, `SUMMARY_PROFILE=lean`, private `local-only` section in `interests.md`
- Local audit log of every LLM call (`LLM_AUDIT`) with `privacy-report` and a status-page card
- `REASONING_EFFORT=none` against paid thinking tokens

**Operation**
- One hardened Docker container (read-only, no capabilities, resource limits), state in plain files
- Status page with run progress, last digest, score distribution, service checks and live log
- Rate limits learned from HTTP 429 / `Retry-After`; `LAYA_THREADS` from the container limit
- Short `.env.example` with every option explained

**Not in v1.0:** Laya via ONNX Runtime lives on branch `onnx` until it has been tested on a real
checkpoint – see [ROADMAP.md](ROADMAP.md).
