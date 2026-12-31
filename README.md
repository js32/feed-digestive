<img src="app/icon.png" width="72" align="right" alt="">

# feed-digestive

*Eats your RSS feeds, digests them overnight, serves you only the nutritious bits. Self-hosted, light-weight(s), learns your taste, no tracking but your own.*

Every night feed-digestive reads all new articles from your feed reader, picks the handful that
actually match your interests, writes a short excerpt for each and publishes the result as an
**Atom feed**, which you subscribe to in that same reader. 300 articles in, 10 worth reading out.

```
feed reader ──► dedupe ──► local pre-filter ──► LLM scoring ──► top 10 ──► excerpts ──► feed.xml
                            (embeddings or Laya)                                               │
   ▲                                                                                           │
   └──── stars & clicks ◄──── learns your taste ◄──── you read the digest ◄───────────────────┘
```

## What it does

- **Reads your feed reader:** Miniflux (native API) or anything that speaks the Google Reader
  API (FreshRSS, Inoreader, The Old Reader, BazQux, Miniflux, Tiny Tiny RSS / Nextcloud News via plugin).
- **Filters locally:** a pre-filter on your own server sorts out the bulk before anything goes to
  an LLM – either light sentence embeddings that compare articles with your topics and favourites
  (seconds, ~200 MB), or [Laya](https://laya.convaiinnovations.com/), a small decision model that
  answers a question catalogue (heavier). It tunes itself from the LLM's scores, and every topic
  gets seats so rare interests aren't drowned out by frequent ones.
- **Scores and summarises with an LLM of your choice:** Anthropic, OpenAI, Mistral, OpenRouter,
  Gemini, Ollama (local) or any OpenAI-compatible endpoint. Scoring and excerpts can use
  different providers, e.g. a cheap model for scoring and a good one for writing.
- **Knows what you like:** an editable interest profile, examples from your reading history and
  the articles you starred.
- **Sorts locally:** optional sentence embeddings (fastembed, no PyTorch) spot the same story
  from several sources and tell you which of your starred articles a suggestion resembles.
- **Groups by topic:** the digest comes in sections like "Rechenzentren" or "Gesundheit".
- **Learns from you:** clicks and stars train a small local model; old signals fade, so it follows
  interests that shift. A 🎲 random pick per digest and a cap per topic keep the filter bubble in check.
- **Publishes a feed:** one daily digest entry, or one entry per article, plus one feed per topic of
  your profile. Excerpts in the language of your choice, whatever language the original is in.
- **Tells you when it's ready:** optional push message via [ntfy](https://ntfy.sh) or
  [Bark](https://github.com/Finb/Bark) when a digest is ready or a run failed.
- **Explains itself:** "Warum steht das hier?" on the status page shows for every article what tipped
  the balance – score, topic, pre-filter, similarity to a star.
- **Shows what it's doing:** a status page with the current run, the latest digest, how scores
  are spread around your threshold, service checks and the live log.
- **Tells you what left your server:** every LLM call is logged locally; `privacy-report` and the
  status page show which articles and which parts of your profile went to which provider.
- **Stays yours:** one Docker container, state in plain JSON files, no database, no telemetry.

## Requirements

- Docker with Docker Compose
- A feed reader with API access (see [Sources](#sources))
- An API key for at least one LLM provider, or Ollama for fully local operation
- A reverse proxy with HTTPS (example config for nginx included) so your reader can fetch the feed
- Disk and RAM depend on the pre-filter: with `PREFILTER=embeddings` ~250 MB RAM and ~0.5 GB disk;
  with `PREFILTER=laya` about 2–2.5 GB of free RAM during the nightly run and 1.5–3 GB of disk for
  image and models. Little RAM to spare? See [Small servers](#small-servers-little-ram).

## Installation

```bash
git clone https://github.com/js32/feed-digestive.git
cd feed-digestive

cp .env.example .env                 # configure, see below
cp -r config.example config          # your interest profile
mkdir -p data && sudo chown 1000:1000 data
openssl rand -hex 16                 # use as FEED_TOKEN in .env
```

Minimum settings in `.env`:

```ini
SOURCE=miniflux                      # or greader
MINIFLUX_URL=https://miniflux.example.org
MINIFLUX_API_TOKEN=...               # Miniflux → Settings → API Keys

SCORING_PROVIDER=mistral             # anthropic | openai | mistral | openrouter | gemini | ollama | custom
SCORING_MODEL=mistral-small-latest   # writes the excerpts too, unless you set SUMMARY_PROVIDER/SUMMARY_MODEL
MISTRAL_API_KEY=...

PUBLIC_URL=https://digest.example.org
FEED_TOKEN=<random hex>
DIGEST_TIME=06:30
TZ=Europe/Berlin
OUTPUT_LANGUAGE=English
ARTICLES=8-10                        # at least 8, at most 10 articles per digest
PREFILTER=embeddings                 # light local pre-filter, see "Choosing a pre-filter"
# PRIVACY=strict                     # send as little about you as possible, see Privacy
```

Every other setting has a sensible default. `.env.example` contains only what every installation needs;
the everyday choices (how many articles, how picky, when) are easiest on the status page, and every
option is explained in the [settings reference](#settings-reference).

Then build, check and do a test run:

```bash
docker compose up -d --build
docker compose exec digest python -m app check     # reader, pre-filter and LLMs working?
docker compose exec digest python -m app dry-run   # full run, prints the result, saves nothing
docker compose exec digest python -m app run       # create a real digest now
```

The first `check` downloads the local models into `data/` (embeddings ~220 MB, Laya ~1–3 GB).

**Reverse proxy:** the container only listens on `127.0.0.1:8087`. Copy
`deploy/nginx.conf.example`, replace `digest.example.org` with your domain, get a certificate
(e.g. `certbot --nginx -d your.domain`) and reload nginx. Only the feed, the topic feeds and the click redirects
are passed through, plus the status page (see below); everything else returns 404.

The status page shows what you read and click, so give it a password on top of the secret path (the
feed URL travels further than you'd think): set `STATUS_PASSWORD` in `.env`. The page then asks once
and remembers the device for six months. The feed itself needs no login – your reader couldn't
provide one.

**Subscribe** to `https://your.domain/<FEED_TOKEN>/feed.xml` in your reader. The digest feed
itself is automatically excluded from the next digest.

## Configuration

All settings live in `.env`. The most important ones are explained below; every option is listed in the [settings reference](#settings-reference).

### Sources

| `SOURCE` | Works with | Credentials |
|---|---|---|
| `miniflux` | Miniflux | `MINIFLUX_URL`, `MINIFLUX_API_TOKEN` |
| `greader` | FreshRSS, Inoreader, The Old Reader, BazQux, Miniflux, TT-RSS / Nextcloud News (plugin) | `GREADER_URL`, `GREADER_USER`, `GREADER_PASSWORD` |

`GREADER_URL` examples:
- FreshRSS: `https://freshrss.example.org/api/greader.php`. Enable API access and set a separate
  API password in your profile.
- Miniflux: `https://miniflux.example.org`. Enable the Google Reader integration first.
- Inoreader: `https://www.inoreader.com`, plus `GREADER_APP_ID` / `GREADER_APP_KEY` from a
  developer account.

`GREADER_LABELS=Tech,Science` limits the digest to those folders. When switching sources, delete
`data/state.json`, since article IDs differ between sources.

### LLM providers

| Provider | `*_PROVIDER` | Key | Notes |
|---|---|---|---|
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` | profile is prompt-cached across batches |
| OpenAI | `openai` | `OPENAI_API_KEY` | |
| Mistral | `mistral` | `MISTRAL_API_KEY` | EU provider |
| OpenRouter | `openrouter` | `OPENROUTER_API_KEY` | many models, one key |
| Google Gemini | `gemini` | `GEMINI_API_KEY` | via OpenAI-compatible endpoint |
| Ollama | `ollama` | – | local; `OLLAMA_BASE_URL` |
| Anything else | `custom` | `CUSTOM_API_KEY` | `CUSTOM_BASE_URL`, any OpenAI-compatible API |

Rough daily volume for 300 new articles without a pre-filter: ~8 scoring calls of 10–15k input
tokens each, plus ~10 excerpt calls of 5–8k tokens. With a pre-filter, only ~40–60 articles reach
the scoring model.

### Choosing a pre-filter

| `PREFILTER` | What it does | Speed (2 vCPU) | RAM | Good for |
|---|---|---|---|---|
| `none` | every candidate goes to the LLM | – | – | few feeds, or privacy isn't a concern |
| `embeddings` | compares articles with your topics, favourites and dislikes | seconds | ~250 MB | most setups, small servers |
| `laya` | a decision model answers a question catalogue (topic, depth, PR …) | ~35–100 s per article | 2–2.5 GB | strong CPU, judging depth before the LLM |

Switching is one line in `.env` plus `docker compose up -d`; both are in the default image.
Whichever you choose, the same three things keep the pre-filter from losing good articles,
without any hand-tuning:

- **It learns from the LLM** (`LEARN_FROM_LLM`): every day the LLM scores the articles that got
  through, and the pre-filter's answers for those are known. A small regression learns which
  answers predict a good LLM score – vague ones get little weight, reliable ones a lot. From 30
  scored articles on it replaces the starting formula step by step (90 % from 200 on).
  `python -m app learn` shows the learned weights.
- **A control sample** (`PREFILTER_EXPLORE=5`): a few random articles from *below* the cut-off go to
  the LLM too. That's what lets the model learn what it would otherwise throw away – and if the LLM
  likes one, it can still make the digest.
- **Seats per topic** (`PREFILTER_PER_TOPIC=2`): before sorting by score, every topic gets its best
  articles through, so rare interests aren't crowded out by frequent ones. With many feeds on one
  subject (say, tech), raise it to 4 and `PREFILTER_KEEP` to 60.
- **Seats are for new articles:** articles the LLM scored in an earlier run take no seat. They stay
  candidates with the score they have, so a backlog of unread articles works its way through the LLM.

After each run the log shows how many articles per topic got through:
`Vorauswahl nach Thema (durchgelassen/Kandidaten): KI 12/420, Tierethik 3/4, …`

### Embeddings pre-filter (light)

```
all articles ──► embeddings (local) ──► similar to your topics & favourites? ──► top 40 ──► LLM scoring ──► …
```

`PREFILTER=embeddings` turns every article into a vector with the same small local model used for
duplicate detection (fastembed, ~200 MB, a fraction of a second per article, no PyTorch) and
compares it with:

- **your topics:** the bullet points under "Hohe Priorität" / "Mittlere Priorität" in `interests.md`
  (high = weight 1.0, medium = 0.8; the `local-only` part counts too, nothing leaves the server),
- **your favourites:** `examples.txt`, starred articles, and digest articles you starred or clicked
  (until they have faded, see `SIGNAL_HALF_LIFE_DAYS`),
- **what you don't want:** the bullets under "Niedrige Priorität / eher nicht".

That gives one feature per topic plus "like" and "dislike" – the same kind of answers Laya gives, so
everything above works the same way. Embeddings judge *what an article is about*, not how deep it is;
the LLM takes care of quality. The starting formula is
10 × (½ like + ½ best weighted topic) × (1 − 0.6 × dislike).

Write `interests.md` as bullet points under `## Hohe Priorität`, `## Mittlere Priorität` and
`## Niedrige Priorität / eher nicht` (see the template) – each bullet becomes one topic. The more
concrete the description after the colon, the better the matching. If `interests.md` has no such
bullets, the topics of `laya_questions.json` are used. Needs an image built with
`WITH_EMBEDDINGS=1` (the default); vectors are cached in `data/embeddings-*.npz`.

### Laya pre-filter

```
all new articles ──► Laya (local, question catalogue) ──► top 40 ──► LLM scoring ──► top 10 ──► excerpts
```

Enabled with `PREFILTER=laya` (the default image includes Laya; build with `WITH_LAYA=0` for a
slim image without it). The questions live in `config/laya_questions.json`. You don't have to
write them yourself:

```bash
docker compose exec digest python -m app laya-questions   # from config/interests.md
```

writes a starter catalogue from your interest profile (via the summary LLM; the `local-only` part
only goes to a local model). An existing catalogue is never overwritten – the suggestion lands in
`laya_questions.suggested.json`. Or start from `config.example/laya_questions.json`, a ready-to-use set
of common topics: delete what you don't care about and adjust the weights. The catalogue has three parts:

- `topics`: one yes/no question per interest, each with a weight (0–1)
- `depth`: a scale from "short news item" to "exceptional essay or major finding"
- `penalties`: reasons to drop an article (press release, clickbait, …)

Laya is a coarse sieve; the fine judgement comes from the LLM. Learning from the LLM, the control
sample and seats per topic (see above) apply here too. `python -m app laya-report` shows which
questions help, which overlap and where Laya and the LLM disagree.

Starting formula: 10 × best weighted topic probability × (0.4 + 0.6 × depth) × (1 − 0.8 × penalty).
Changing the wording of a question makes Laya re-score all articles on the next run.
Narrow, concrete questions work better than broad ones. Questions are best written in English;
the articles themselves can be in any language (`LAYA_MODEL=auto` picks the English or multilingual
checkpoint per article and groups articles by language, so each model is loaded once per run;
`multilingual` uses one model for all and is faster and lighter).

**Laya version.** The image pins Laya 0.5.3 with its classic encoders. Laya 0.5's language-model reader "vega"
was tested on a real installation and dropped (about 200 s per article, nearly 5 GB of RAM, a ranking that barely
matched Mistral's); the image does not install it and the filter switches it off explicitly. With Laya, a run
needs a bit more than 3 GB, hence the default `DIGEST_MEM_LIMIT=4g`. `python -m app laya-try auto 20` and
`laya-try multilingual 20` compare the remaining models on your own articles (speed, memory, agreement with Mistral).

Two ways to run it:
- **Laya + LLM** (recommended): `PREFILTER=laya` plus a scoring provider.
- **Laya only**: `SCORING_PROVIDER=none`, `MIN_SCORE=4`. Scoring costs nothing; only the
  excerpts go to an LLM, or to Ollama for a fully offline setup.

### Embeddings: duplicates, topics, "similar to your stars"

On whenever the image includes it (the default; build with `WITH_EMBEDDINGS=0` to leave it out, or set
`EMBEDDINGS=false` to keep it installed but unused). A small multilingual model (~220 MB, downloaded to `data/fastembed/` on first use)
turns every candidate into a vector, locally on the CPU in a few seconds. That gives you:

- **One story, one entry:** if two articles tell the same story, e.g. an English and a German
  report on the same event, only the better scored one is kept (`DEDUP_SIMILARITY`),
  and a story from the digests of the last two weeks doesn't come back from another source (`DEDUP_DAYS`).
- **"Ähnlich zu deinem Stern":** each article shows the starred article it most resembles, if any
  is close enough (`SIMILAR_MIN`). Your stars are compared locally and never sent anywhere for this.
  Every comparison is logged with its value (`Stern-Vergleich 0.61: …`), so you can tune the threshold.

Vectors are cached in `data/embeddings-*.npz`, so articles seen on earlier runs are not recomputed.
`python -m app check` shows how similar an English and a German version of the same headline are.

### Small servers (little RAM)

The digest container only needs real memory for the local models. If your server shares its RAM
with other services (mail, analytics, password manager …), pick one of these levels – from
lightest to heaviest:

| Level | Settings | RAM during the run | Trade-off |
|---|---|---|---|
| **1. Everything via the API** | `PRESET=api-only`, build with `WITH_LAYA=0 WITH_EMBEDDINGS=0` | only the app itself | every candidate goes to the LLM: more tokens, and more of your reading goes to the provider. Keep `MAX_ENTRIES` low (e.g. 150) and use `SELECT_FROM=new`. |
| **2. Embeddings** (recommended) | `PRESET=small-server`, build with `WITH_LAYA=0` | ~250 MB | local pre-filter in seconds; also duplicate detection and "similar to your stars". |
| **3. Laya, one model** | `PRESET=laya`, optionally `LAYA_BATCH_SIZE=2`, `LAYA_MAX_LEN=512` | lower end of 2–2.5 GB | Laya's question catalogue, but slow on small CPUs. |
| **4. Laya, auto** | `PREFILTER=laya`, `LAYA_MODEL=auto` | 2–2.5 GB | `auto` uses the English checkpoint for English articles and the multilingual one for the rest. Articles are grouped by language so it switches models at most once per run, but switching costs time and the run needs room for the larger checkpoint. Only worth it if most of your feeds are English and you have RAM to spare. |

A `PRESET` only fills in defaults – anything you set yourself in `.env` still wins. `api-only` sets
`PREFILTER=none`, `EMBEDDINGS=false`, `MAX_ENTRIES=150`, `SELECT_FROM=new`; `small-server` sets
`PREFILTER=embeddings`, `EMBEDDINGS=true`; `laya` sets `PREFILTER=laya`, `LAYA_MODEL=multilingual`,
`EMBEDDINGS=true`. `check` and the log at start-up show the active profile.

Tips:
- `WITH_LAYA=0` makes the image about 1 GB smaller (no PyTorch) – useful when the disk is tight too.
  Changing `WITH_*` needs `docker compose build`.
- `DIGEST_MEM_LIMIT` (default `4g`) protects the other services: if the digest hits the limit, only
  the digest is stopped. With level 1 or 2, `1g` is plenty.
- Each scheduled run is a process of its own, so its memory is returned as soon as it ends; between
  runs the container needs only a little RAM for the web server.
- If a run or `check` ends without an error message, the kernel probably stopped it for lack of
  memory. `docker compose exec digest python -m app check; echo "Exit: $?"` – exit code `137` and an
  entry in `dmesg | grep -i oom` confirm it. Go one level lighter, or add swap.
- Excerpts, scoring and topic grouping always run at the provider, so they need no local RAM – a
  large summary model costs money, not memory.

### Fully local with Ollama

```bash
docker compose --profile local up -d
docker compose exec ollama ollama pull qwen3.5:4b
```

```ini
SCORING_PROVIDER=ollama
SCORING_MODEL=qwen3.5:4b
OLLAMA_BASE_URL=http://ollama:11434/v1
SCORING_BATCH_SIZE=15
EXAMPLES_IN_PROMPT=40
```

On a CPU-only server a run can take an hour or more. It runs at night, so that's usually fine.

### Your interest profile

Your personal profile lives in `config/`, which is git-ignored. The repo only ships templates in
`config.example/`.

- `config/interests.md`: topics, priorities, what you don't want. Re-read on every run. Anything
  between `<!-- local-only -->` and `<!-- /local-only -->` is only given to local models (Ollama)
  and stripped before a prompt goes to a cloud provider.
- `config/examples.txt`: articles you saved in the past, as examples for the LLM. Generate from a
  read-later export (JSON list with `link` and `tags`):
  ```bash
  python3 tools/import_readlater.py ReadLater.json config/examples.txt 200
  ```
- `config/laya_questions.json`: the Laya question catalogue (only for `PREFILTER=laya`;
  `python -m app laya-questions` writes one from `interests.md`).
- Starred articles in your reader are added to the profile automatically (`USE_MINIFLUX_STARRED`).

### Which articles are considered

By default (`SELECT_FROM=unread`) every unread article in your reader is a candidate, newest
first, up to `MAX_ENTRIES` and no older than `UNREAD_MAX_AGE_DAYS`. Articles are scored only
once: pre-filter features and LLM scores are cached in `data/history.jsonl` and reused, and anything
that already appeared in a digest is never shown again. `SELECT_FROM=new` only looks at articles
that arrived since the last run.

### How many articles

Usually one setting is enough: `ARTICLES=8-10` means at least 8 and at most 10 articles per
digest, the random pick included (default: up to 10, at least 5 regular ones). Under the hood, everything
scoring at least `MIN_SCORE` (6/10) goes in, up to the maximum. If that's fewer than the minimum, the digest
is topped up with the next best articles, but never below `FLOOR_SCORE`. To keep one topic from taking over, at most `MAX_PER_TOPIC` (3) articles per topic
go in first; the free seats then go to other topics that score at least `MIN_SCORE` − 1. Topped-up
articles are marked with ↓ and "aufgefüllt"; `ARTICLES=0-10` never tops up. `FEED_MODE=items` turns every
article into its own feed entry instead of one daily digest.

With `GROUP_TOPICS=true` (default) the summary model sorts the selected articles into a few topic
sections in one short extra call (titles and "why read" only). Articles that fit no group go under
"Weitere Themen"; in `FEED_MODE=items` the topic is set as the entry's category.

### Topic feeds

Besides the digest there is one feed per topic of your profile, with one entry per article:
`https://your.domain/<FEED_TOKEN>/topic/<topic>.xml`, e.g. `…/topic/philosophie.xml` or
`…/topic/kuenstliche-intelligenz.xml`. Subscribe to the ones you never want to miss, in addition to
or instead of the digest. The status page lists the feeds with their addresses.

The topic is the one the scoring LLM assigns to each article from your topic list (the Laya catalogue,
or the bullets under "Hohe/Mittlere Priorität" in `interests.md`) – stable from day to day, unlike
the section headings inside a digest. Needs `MAX_PER_TOPIC` > 0 (default) and an LLM for scoring; a
feed disappears when no article of its topic is left within `KEEP_DAYS`.

## Learning from what you read

feed-digestive learns what you actually read, and keeps that knowledge on your server. These
signals count, each article by its strongest one:

| Signal | How it's detected | Weight |
|---|---|---|
| ↑ **Picked** | "In den Digest" on the status page for an article that just missed it – the strongest signal, because this is exactly where the selection was wrong | 2.0 |
| ★ **Starred** | star in your reader, on the digest entry or the original article | 1.5 |
| ✓ **Clicked "→ Zum Artikel"** | redirect through your own server | 1.0 |
| 👁 **Read in your reader** | off by default (`READ_SIGNAL`), see below | 0.3 |
| ∅ **Shown, but left alone** | in a digest and neither clicked nor starred after `FEEDBACK_DAYS` – the *negative* example | −1.0 |
| ∅ **Never shown** | scored, never in a digest, never starred – a weak negative ("not seen" isn't "not interesting") | −0.15 |

All of them **fade**: after `SIGNAL_HALF_LIFE_DAYS` (default 30) an example counts half, after twice
that a quarter. What you clicked months ago gets quieter instead of counting in full until it's
deleted, so the model follows interests that shift. `0` turns fading off.

- **Clicks:** links in the digest point to `your.domain/<token>/r/<id>`, which records the click
  and redirects to the article. Crawlers, link previews and scripts don't count. The target
  site sees neither your secret path (`Referrer-Policy: no-referrer`) nor that you came from the digest.
- **Picked:** the status page lists the best articles that just missed the digest ("Knapp nicht
  drin"), each with an **"In den Digest"** button. One tap fetches the article from your reader,
  writes its title and excerpt like for the others and adds it to the newest digest in its own
  section "Von dir nachgeholt" (marked ↑); the feed is updated right away. With `FEED_MODE=daily`
  the article becomes an entry of its own – readers don't fetch a day's digest entry again once
  they have it. Needs the status page
  login if you set `STATUS_PASSWORD`; doesn't work while a digest is being built. Articles far below
  the cut-off aren't listed – a star in your reader still counts for those.
- **No explicit "less of this":** "shown, but left alone" does the job without a tap. A late click
  still turns such an example positive.
- **Read (`READ_SIGNAL=true`, off by default):** with `FEED_MODE=items` the reader's read status of
  each digest entry is fetched from Miniflux. Only useful if you never mark entries as read to tidy
  up – a reader can't tell the app whether you actually read something. "Mark all as read" (4 or
  more within 15 seconds) is ignored. Not yet available with the Google Reader API.
- **Stars:** stars in your reader, on original articles or on digest entries, are collected on
  every run and every 15 minutes in between.
- **Learning:** a small logistic regression on the pre-filter's answers (Laya or embeddings)
  predicts what you'll be interested in, with each example weighted by its signal. It works on top
  of the model learned from the LLM's scores. It kicks in after 5 weighted positive and 10
  negative examples, and its share of the score grows with (faded) feedback up to 80%. A shown article
  only counts as "not interesting" after `FEEDBACK_DAYS` without any signal.
- **Profile suggestion:** `python -m app profile-suggest` (or "Profilvorschlag" under Berichte on the
  status page) lets the summary model compare `interests.md` with what you clicked and starred, and
  with what you were shown and left alone. You get a short, readable suggestion – what to add, what to
  sharpen, what might matter less, each with one or two titles as evidence. Nothing is applied
  automatically: you decide what goes into `interests.md`; a copy is kept in
  `data/interests.suggested.md`. The titles go to the summary provider, so with `PRIVACY=strict` this
  only runs with a local model.
- **Filter bubble:** one slot per digest (`EXPLORE_SLOTS`) is a 🎲 random pick from just below
  the cut-off, so topics the model underrates still get a chance.

```bash
docker compose exec digest python -m app learn    # show what it has learned
docker compose exec digest python -m app profile-suggest   # suggestion for interests.md
docker compose exec digest python -m app laya-report   # which Laya questions actually help
```

Data is kept in `data/history.jsonl` and `data/feedback.jsonl` for 180 days. Set
`TRACK_CLICKS=false` to learn from stars only.

**Reader settings that matter:**
- Don't let your reader (e.g. Miniflux "fetch original content") replace the digest entries with the
  original article: that removes "why read" and the excerpt. Open the full text on
  demand in the reader instead (Reeder: reader view). Original articles in your normal feeds can stay
  on full text.
- Your reader should poll the digest feed at least hourly; the feed changes once a day.
- Reeder's reader view loads the click-counting link and resolves relative links in the article against your
  digest server, so they end in a 404. `READER_PROXY=true` (test) fixes this: the link then serves the text your
  feed reader already has, with the original address as `<base>`. Articles your reader only has as a teaser
  still redirect; turn on "fetch original content" for such feeds in Miniflux if you want the fix there too.

## Settings reference

All settings go into `.env`. Docker Compose also reads that file for the container
settings at the end of this list. Changes to `.env` take effect after `docker compose up -d`.
Files in `config/` are re-read on every run and need no restart.

**Most installations never touch more than this.** Besides the required lines from
[Installation](#installation), these change what you get – and they are also on the status page
(cog menu → Einstellungen), so you don't even need the `.env` for them:

| Question | Setting | Default |
|---|---|---|
| When does the digest come? | `DIGEST_TIME` | `06:30` |
| How many articles? | `ARTICLES` | up to 10, at least 5 |
| How picky? | `MIN_SCORE` | `6` (5 generous … 8 very picky) |
| How varied? | `MAX_PER_TOPIC` | `3` per topic |

Everything below is optional. The defaults are what the author runs, except the memory settings for
small servers ([Small servers](#small-servers-little-ram)) and the privacy settings ([Privacy](#privacy)).
If the log says a `.env` line "wird nicht mehr gelesen", the setting was removed and the line can go.

| Setting | Default | Description |
|---|---|---|
| `PRESET` | – | Fill in several defaults at once: `small-server`, `laya` or `api-only` (see [Small servers](#small-servers-little-ram)). Settings you set yourself still win. |

### Source

| Setting | Default | Description |
|---|---|---|
| `SOURCE` | `miniflux` | Where articles come from: `miniflux` (native API) or `greader` (Google Reader API). |
| `MINIFLUX_URL` | – | Base URL of your Miniflux instance, without `/v1`. |
| `MINIFLUX_API_TOKEN` | – | API key from Miniflux → Settings → API Keys. |
| `GREADER_URL` | – | Base URL of the Google Reader API, e.g. `https://freshrss.example.org/api/greader.php`. |
| `GREADER_USER` | – | User name for the Google Reader API. |
| `GREADER_PASSWORD` | – | API password (FreshRSS: the separate API password from your profile). |
| `GREADER_APP_ID`, `GREADER_APP_KEY` | – | Only for Inoreader: app credentials from a developer account. |
| `GREADER_LABELS` | – | Comma-separated folders/labels to read. Empty means all. |
| `CATEGORY_IDS` | – | Miniflux only: comma-separated category IDs to read. Empty means all. |
| `EXCLUDE_FEED_IDS` | – | Feeds to ignore, comma-separated. Miniflux: numeric IDs; Google Reader: `feed/https://…`. |
| `EXCLUDE_TITLES` | `Sponsor, Sponsored, Anzeige, Advertorial, Werbung, Promoted` | Articles whose title starts with one of these words in brackets or followed by a colon (`[Sponsor] …`, `(Anzeige) …`, `Anzeige: …`) are dropped before the pre-filter. A plain title like "Werbung in sozialen Medien …" stays. Your own list replaces the default; `none` turns it off. |

### Which articles are considered

| Setting | Default | Description |
|---|---|---|
| `SELECT_FROM` | `unread` | `unread`: every unread article is a candidate. `new`: only articles that arrived since the last run. |
| `MAX_ENTRIES` | `400` | Upper limit of articles looked at per run (newest first). |
| `UNREAD_MAX_AGE_DAYS` | `30` | With `unread`: ignore articles older than this. `0` = no limit. |
| `LOOKBACK_HOURS` | `24` | With `new`: how far back the very first run looks. |
| `ONLY_UNREAD` | `false` | With `new`: only take the unread ones among the new articles. |

Articles are scored once and the scores reused; articles that already appeared in a digest
are never shown again.

### Pre-filter (local)

| Setting | Default | Description |
|---|---|---|
| `PREFILTER` | `none` | Score all candidates locally first; only the best go to the LLM. `embeddings` is the light option (seconds, ~200 MB), `laya` the heavier one (~2.5 GB RAM, slow on small CPUs). `none` sends all candidates to the LLM. |
| `PREFILTER_KEEP` | `40` | How many of the pre-filter's best articles are passed on to the LLM per run. Articles it has already scored don't count. |
| `PREFILTER_MIN` | `2.0` | Pre-filter score (0–10) below which an article is dropped. At least three times the digest minimum is always kept (up to `PREFILTER_KEEP`). |
| `PREFILTER_PER_TOPIC` | `2` | Seats per topic: each topic's best articles go to the LLM first, so rare interests aren't crowded out. `0` = off. |
| `PREFILTER_EXPLORE` | `5` | Random articles from below the cut-off that the LLM scores as well – training data for `LEARN_FROM_LLM` and a second chance for articles the pre-filter misjudged. |
| `LEARN_FROM_LLM` | `true` | Learn the pre-filter's weights from the LLM scores (from 30 scored articles on), replacing the hand-set weights and formula step by step. |

Laya only (`PREFILTER=laya`):

| Setting | Default | Description |
|---|---|---|
| `LAYA_MODEL` | `auto` | `auto`: English articles to the English checkpoint, others to the multilingual one. `multilingual` or `english`: one model for all (less RAM). |
| `LAYA_MAX_LEN` | `1024` | Maximum tokens per article Laya reads. Lower (e.g. 512) is faster and uses less RAM. |
| `LAYA_BATCH_SIZE` | `8` | Articles per forward pass. Lower (e.g. 2) uses less RAM. |
| `LAYA_MAX_HOURS` | `0` (no limit) | Stop Laya after this many hours. The digest is then built from the articles rated so far, the rest comes next run (newest first). Useful after changing `laya_questions.json`, which re-rates everything – with e.g. `6` that spreads over several days instead of skipping a digest. |
| `LAYA_THREADS` | `0` | CPU threads for Laya. `0` = the cores this container may use (from the Docker `cpus:` limit). |
| `LAYA_CHUNK` | `32` | Progress is logged and results are saved every N articles, so an aborted run loses nothing. |
| `LAYA_DEVICE` | – | `cpu`, `cuda` or `xpu`. Empty lets Laya choose. |

The questions Laya asks are in `config/laya_questions.json`.

### Embeddings (local)

| Setting | Default | Description |
|---|---|---|
| `EMBEDDINGS` | on if installed | Duplicate detection, duplicate detection and "similar to your stars" (always on with `PREFILTER=embeddings`). Needs an image built with `WITH_EMBEDDINGS=1`. |
| `EMBEDDING_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | Any [fastembed model](https://qdrant.github.io/fastembed/examples/Supported_Models/). The multilingual default matches stories across languages. |
| `DEDUP_SIMILARITY` | `0.75` | Similarity (0–1) from which two articles count as the same story. Lower catches more, but may merge different stories on the same subject. |
| `DEDUP_DAYS` | `14` | Also compare with the articles shown in the digests of the last N days, other feeds only (series in one feed resemble each other). `0` = only within the same digest. |
| `SIMILAR_MIN` | `0.55` | Show "Ähnlich zu deinem Stern" from this similarity on. `0` turns it off. |

### LLM: scoring and excerpts

| Setting | Default | Description |
|---|---|---|
| `SCORING_PROVIDER` | `anthropic` | Provider for scoring: `anthropic`, `openai`, `mistral`, `openrouter`, `gemini`, `ollama`, `custom`, or `none` (use the pre-filter score, requires `PREFILTER=laya` or `embeddings`). |
| `SCORING_MODEL` | – | Model name for scoring, e.g. `mistral-small-latest`. |
| `SUMMARY_PROVIDER` | same as scoring | Provider for the excerpts (same choices, except `none`). |
| `SUMMARY_MODEL` | same as scoring | Model name for the excerpts, e.g. `mistral-medium-latest`. If neither `SUMMARY_PROVIDER` nor `SUMMARY_MODEL` is set, the scoring model writes the excerpts too. |
| `SCORING_BATCH_SIZE` | `40` | Articles per scoring call. Use 10–15 for small local models. |
| `EXAMPLES_IN_PROMPT` | `120` | How many lines of `config/examples.txt` are sent along. `0` keeps your reading history private. |
| `SUMMARY_PROFILE` | `full` | What the excerpt model gets about you. `full`: interests, examples and starred titles. `lean`: only `interests.md` – fewer tokens and less personal data; scoring is unaffected. |
| `USE_MINIFLUX_STARRED` | `true` | Send the titles of your 30 latest starred articles along as an interest signal (works for both sources). Stars are still used for local learning when `false`. |
| `OUTPUT_LANGUAGE` | `Deutsch` | Language of titles, excerpts and "why read", regardless of the article's language. |
| `LLM_MIN_INTERVAL` | `0` | Fixed minimum seconds between two LLM calls. Usually not needed: after the first "too many requests" (HTTP 429) the app learns the required gap itself (from `Retry-After`, otherwise doubling from 5 s) and keeps it for the rest of the run. |
| `SUMMARY_PARALLEL` | `4` | Excerpts written in parallel. `1` for rate-limited free tiers. |
| `REASONING_EFFORT` | – | Sent as `reasoning_effort` to OpenAI-compatible APIs to save output tokens. `none` turns thinking off where a model allows it (Mistral Small 4, Medium 3.5); if a model rejects `none`, `low` is tried next (Mistral Large 4 only knows low/medium/high, default high); models without the parameter (Mistral Large 3) get none. Thinking blocks are always dropped from the answer. |
| `LLM_TIMEOUT` | `120` / `900` | Seconds per call. Default is 900 for `ollama` and `custom`, 120 for cloud APIs. |

API keys and endpoints (only the ones for your provider are needed):

| Setting | Description |
|---|---|
| `ANTHROPIC_API_KEY` | Anthropic API key. |
| `OPENAI_API_KEY` | OpenAI API key. |
| `MISTRAL_API_KEY` | Mistral API key. |
| `OPENROUTER_API_KEY` | OpenRouter API key. |
| `GEMINI_API_KEY` | Google Gemini API key. |
| `OLLAMA_BASE_URL` | Ollama endpoint, default `http://host.docker.internal:11434/v1`. With the bundled container: `http://ollama:11434/v1`. |
| `OLLAMA_API_KEY` | Usually empty. |
| `CUSTOM_BASE_URL`, `CUSTOM_API_KEY` | Any OpenAI-compatible endpoint (LM Studio, vLLM, LiteLLM, …). |
| `<PROVIDER>_BASE_URL` | Overrides the endpoint of any provider, e.g. `MISTRAL_BASE_URL`, `ANTHROPIC_BASE_URL`. |

### Selection

| Setting | Default | Description |
|---|---|---|
| `ARTICLES` | – | Articles per digest: `8-10` means at least 8, at most 10, random pick included; `10` means up to 10; `0-10` never tops up. Without it: up to 10, topped up to 5 regular ones. Replaces the old `TOP_N` and `MIN_ITEMS`, which still work while `ARTICLES` is not set (the log asks you to replace them). |
| `MIN_SCORE` | `6` | Articles scoring at least this (0–10) always go in, up to the maximum of `ARTICLES`. |
| `MAX_PER_TOPIC` | `3` | At most this many articles per topic at first; free seats go to other topics scoring up to one point below `MIN_SCORE`, and only then to more articles of the strong topics. The topic comes from the LLM while scoring (from the Laya topic list), else from Laya. `0` = off. |
| `FLOOR_SCORE` | `3` | Never top up with articles scoring below this; the digest gets shorter instead. |
| `GROUP_TOPICS` | `true` | Sort the digest into topic sections (one extra short call to the summary model). |
| `EXPLORE_SLOTS` | `1` | Slots for a 🎲 random pick from just below the cut-off, against the filter bubble. `0` turns it off. |

At most 3 articles per source feed are taken, unless that's needed to reach the minimum of `ARTICLES`.

### Learning

| Setting | Default | Description |
|---|---|---|
| `TRACK_CLICKS` | `true` | Route digest links through `/<token>/r/<id>` and count clicks. `false` uses direct links and learns from stars only. |
| `READER_PROXY` | `false` | Test: readers that open the reader view through `/<token>/r/<id>` (Reeder) resolve relative links against your server and get 404s. With `true` the link serves the article text your feed reader already has, with `<base href="original">` – nothing is fetched from the web. If the reader only has a teaser (under 1,500 characters of text), if the entry is gone or for browsers (`Sec-Fetch-Dest: document`) it stays a redirect. The log shows per click which way was taken. |
| `LEARN` | `true` | With a pre-filter: learn from clicks and stars. |
| `LEARN_MAX_SHARE` | `0.3` | Highest share (0–1) of clicks and stars in the pre-filter score. The rest comes from the LLM scores and the starting formula. Reached at 12 fresh clicks with the default. |
| `SIGNAL_HALF_LIFE_DAYS` | `30` | Signals fade: after this many days a click, a star or a "shown, but left alone" counts half. `0` = no fading. |
| `FEEDBACK_DAYS` | `7` | A shown article counts as "not interesting" only after this many days without a click. Raise it if you leave digest entries unread as a to-do list; a later click still turns the example positive. |
| `PRIVACY` | `standard` | `strict` sends as little about you as possible: only `interests.md` (without its `local-only` part) goes to cloud providers – no examples (`EXAMPLES_IN_PROMPT=0`), no starred titles (`USE_MINIFLUX_STARRED=false`), lean excerpt prompts (`SUMMARY_PROFILE=lean`) – and clicks are stored with their date only. Stars and clicks still train the local model. Any of these set individually in `.env` wins. Scoring gets a bit less precise without examples. |
| `LLM_AUDIT` | `on` | Log every LLM call to `data/llm_audit.jsonl`: provider, model, purpose, size, article titles and which parts of your profile went along. `full` also stores the complete prompts, `off` disables it. Read it with `privacy-report` or on the status page. |
| `LLM_AUDIT_DAYS` | `30` | Delete audit entries older than this. |
| `READ_SIGNAL` | `false` | Count "read in the reader" (Miniflux, `FEED_MODE=items`) as a weak signal (0.3). Leave off if you mark entries as read to tidy up. |

### Output feed

| Setting | Default | Description |
|---|---|---|
| `FEED_MODE` | `daily` | `daily`: one feed entry per digest with all articles. `items`: one feed entry per article – needed for `READ_SIGNAL`. Takes effect on the next start. |
| `FEED_TITLE` | `Mein Tages-Digest` | Title of the feed in your reader. |
| `KEEP_DAYS` | `30` | How long digests stay in the feed. |
| `NTFY_URL` | – | Address of an [ntfy](https://ntfy.sh) topic, e.g. `https://ntfy.sh/<long-random-name>` or your own server. Sends a push message when a digest is ready and when a run fails. `check` sends a test message. |
| `NTFY_TOKEN` | – | Access token if the topic is protected. |
| `BARK_URL` | – | The same via [Bark](https://github.com/Finb/Bark) (iPhone only): the address the app shows, e.g. `https://api.day.app/<key>`, or that of your own [bark-server](https://github.com/Finb/bark-server). Can be used together with `NTFY_URL`. |
| `BARK_ICON` | project logo | Image shown with Bark messages: address of a PNG/JPG, `off` for Bark's own logo. Defaults to the project logo from the public GitHub repo – your iPhone loads it from there. |
| `NOTIFY_DETAILS` | `false` | Put section names and article titles into the message. Off by default: the push service sees the message, so only the number of articles is sent. (`NTFY_DETAILS` still works as the old name.) |
| `PUBLIC_URL` | `http://localhost:8080` | Public base URL as your reader sees it, e.g. `https://digest.example.org`. Used for feed and click links. |
| `SETTINGS_UI` | `on` | Let the status page change a fixed list of settings (needs `STATUS_PASSWORD`, see [Operation](#operation)). `off` = read-only and `data/settings.json` is ignored. |
| `STATUS_PASSWORD` | – | Password for the status page. The page shows a login form and keeps the device signed in for six months (signed cookie, nothing stored on the server); a new password signs every device out. Eight wrong attempts lock the login for ten minutes. Empty = only the secret path protects the page. |
| `FEED_TOKEN` | – | Secret path segment: the feed lives at `PUBLIC_URL/FEED_TOKEN/feed.xml`. Generate with `openssl rand -hex 16`. |

### Schedule

| Setting | Default | Description |
|---|---|---|
| `DIGEST_TIME` | `06:30` | Time of the daily run (HH:MM). |
| `TZ` | `Europe/Berlin` | Time zone for the schedule and the dates in the digest. |
| `RUN_ON_START` | `false` | Also run once right after the container starts. |

### Container and paths

These are read by Docker Compose (from the same `.env`) or are internal paths you normally
don't touch.

| Setting | Default | Description |
|---|---|---|
| `WITH_LAYA` | `1` | Build the image with Laya (PyTorch CPU, ~1 GB larger). `0` for a slim image if you use `PREFILTER=embeddings` or `none`. Needs `docker compose build`. Versions of PyTorch, transformers & co. are pinned in `constraints-laya.txt`, so a rebuild doesn't silently pull a new PyTorch. |
| `WITH_EMBEDDINGS` | `1` | Build the image with fastembed (~200 MB), needed for `PREFILTER=embeddings` and `EMBEDDINGS=true`. |
| `DIGEST_MEM_LIMIT` | `4g` | Memory limit for the digest container. |
| `DIGEST_CPUS` | `2` | CPU limit for the digest container. |
| `OLLAMA_MEM_LIMIT` | `6g` | Memory limit for the optional Ollama container. |
| `HTTP_PORT` | `8080` | Port inside the container. The host port (`127.0.0.1:8087`) is set in `docker-compose.yml`. |
| `DATA_DIR` | `/data` | State, digests, feed, learning logs and the local models (mounted from `./data`). |
| `CONFIG_DIR` | `/config` | Interest profile, examples and Laya questions (mounted read-only from `./config`). |

## Operation

| Command | What it does |
|---|---|
| `docker compose logs -f digest` | follow the logs |
| `docker compose exec digest python -m app check` | test reader, pre-filter, embeddings and LLM connections |
| `docker compose exec digest python -m app dry-run` | full run without saving anything |
| `docker compose exec digest python -m app run` | create a digest now |
| `docker compose exec digest python -m app learn` | show learned weights: from your signals and from the LLM's scores |
| `docker compose exec digest python -m app privacy-report [days]` | what was sent to LLM providers in the last days (default 30): calls, characters, articles, and which parts of your profile |
| `docker compose exec digest python -m app laya-report` | evaluate each Laya question against LLM scores, clicks and stars (hit rate, correlation, overlaps, disagreements), and whether Laya and the LLM predict your clicks and stars at all |
| `docker compose exec digest python -m app laya-try MODEL [N]` | measure a Laya model (`auto`, `english`, `multilingual`) on your N most recently scored articles: speed, memory, agreement with Mistral |
| `docker compose exec digest python -m app laya-questions` | write a Laya question catalogue from `interests.md` (never overwrites an existing one) |
| `sh deploy/update.sh` | update safely: `git pull`, build the new image (with a fresh Python base image) while the old container keeps working, wait until no digest is running, then restart |

`learn`, `privacy-report`, `laya-report` and `profile-suggest` are also on the status page under
**Berichte** – easier to read and copy on a phone than a long terminal output.

**Status page:** `https://your.domain/<FEED_TOKEN>/status`, reachable via the secret path and, with
`STATUS_PASSWORD`, a login that keeps a device signed in for six months. It shows:

- whether a run is in progress, in which stage and why it waits (e.g. a provider's rate limit); the
  browser tab title and icon show the state too
- the numbers of the current or last run: fetched, new, scored, picked
- the latest digest grouped by topic, with scores and your signals per article (★, ✓ clicked), and
  **"Warum steht das hier?"** per article: how it was selected (regular, topic variety, filler, random
  pick), the score with the LLM's reason, its topic, the pre-filter's value and how it got through
  (by value, via a seat for its topic, as a control sample), and the similarity to a starred article –
  plus the best articles that just missed it, each with **"In den Digest"** to add it by hand (see
  [Learning](#learning-from-what-you-read))
- the topic feeds with their addresses
- reports: what was learned, Laya questions, privacy, and the profile suggestion
- how scores of the last 7 days are spread around `MIN_SCORE` and `FLOOR_SCORE`, as a hint for
  tuning the threshold
- the last runs with duration and result
- what left the server in the last 7 days (see `LLM_AUDIT`)
- the live log with filters and search

**Settings on the status page.** With `STATUS_PASSWORD` set, the **Einstellungen** page (cog menu, `/<token>/status/settings`) changes a fixed
list of harmless settings: run time, articles per digest, score thresholds, per-topic limit, random picks,
which articles are considered, pre-filter amounts, learning, output language, feed mode and title,
retention. Values are stored in `data/settings.json` and take precedence over `.env`, which is never
written. They apply from the next run; a new run time moves the scheduled run at once. Each row shows
where the current value comes from, "zurücksetzen" goes back to `.env`, and every change is logged
(`data/settings_log.jsonl`).

Deliberately not editable: keys, tokens and passwords; all addresses and providers (whoever can point
`CUSTOM_BASE_URL` at their own server receives your keys and articles on the next run, without ever
seeing a key); privacy options (`PRIVACY`, `PREFILTER`, `EXAMPLES_IN_PROMPT`, `NOTIFY_DETAILS`, …); and
container limits. Saving needs the login cookie, a CSRF token, a JSON body and a same-origin request;
every value is checked for type and range, and unknown keys are rejected. Without `STATUS_PASSWORD`
the card is read-only, because the secret path alone is in every reader that subscribes to the feed.
`SETTINGS_UI=off` switches the feature off and ignores `data/settings.json`.

**Interest profile editor.** The **Interessenprofil** page (cog menu, top right, `/<token>/status/interests`) edits `interests.md` in the
browser, with the same protection as the settings. Because `config/` is mounted read-only, the editor saves
`data/interests.md`, which then takes precedence; "Auf config/ zurücksetzen" removes it and `config/interests.md`
applies again. Every replaced version is kept in `data/interests.history/` (last 30) and can be loaded back.
Saving is refused if the profile changed since the page loaded (second tab, shell), so nothing is overwritten
silently. The editor warns if no topics are found or `local-only` markers don't match, and shows the latest
profile suggestion next to it. With Laya, regenerate the question catalogue after adding topics.

Below it, **Laya-Fragen** shows the pre-filter's question catalogue and, signed in, lets you edit label, question and
weight of each topic and penalty. Like the profile, edits go to `data/laya_questions.json`, which then takes the place
of `config/laya_questions.json` ("Auf config/ zurücksetzen" switches back; earlier versions stay in
`data/laya_questions.history/`). Labels and weights don't change Laya's answers; a changed question re-rates every
article on the next run – the page warns before you save, and `LAYA_MAX_HOURS` spreads that over several runs.
Adding or removing topics, and the depth question, stay in the file.

**Help:** `…/status/help` (in the cog menu) explains every card, the terms and what to
change when the digest is too short, too mediocre or too one-sided.

Click the status badge (or open `…/status#dienste`) to check each service: feed reader login, both
LLM providers (via their model list, which costs no tokens; skipped while a run is active), the
pre-filter, embeddings, feed file age, disk space and errors in the last 24 hours.

Scheduled runs and runs started with `docker compose exec … run` both show up; logs are kept in
`data/status/` and survive restarts. Both kinds of run share a lock, so a manual run never
overlaps with the scheduled one.

If you set up nginx before this page existed, take the `/status` location from
`deploy/nginx.conf.example`. If you protected it with nginx's own password prompt (`auth_basic`, the
way v1.2 described it), remove those two lines once `STATUS_PASSWORD` is set – iPhone Safari forgets
that kind of login and asks again every time. To keep the page private instead, leave nginx alone and open it
through an SSH tunnel: `ssh -N -L 8087:127.0.0.1:8087 user@server`, then
`http://localhost:8087/<FEED_TOKEN>/status`.

State lives in `data/` as plain files: `state.json` (where the last run stopped), `digests.json`,
`feed.xml`, the learning logs (`history.jsonl`, `feedback.jsonl`), the LLM audit log
(`llm_audit.jsonl`), the status page's log and run history (`status/`) and the local models. Deleting `state.json` makes the next run start
over with the last `LOOKBACK_HOURS`.

The container runs as an unprivileged user with a read-only filesystem, no capabilities and
memory/CPU limits (`DIGEST_MEM_LIMIT`, `DIGEST_CPUS`).

## Privacy

- **Stays on your server:** your reading history, clicks, stars, the learned models and,
  with a pre-filter, the pre-sorting of all articles.
- **Goes to ntfy or Bark, only if you set `NTFY_URL` / `BARK_URL`:** the date and the number of
  articles of a new digest, or the fact that a run failed. Section names and titles only with
  `NOTIFY_DETAILS=true`. Use your own ntfy or Bark server if that matters to you; on an iPhone the
  message passes through Apple's push service either way.
- **Goes to your LLM provider:** titles, snippets and text of the articles being scored or
  summarised, plus your interest profile. With a pre-filter in front, that's ~40–60 instead of all
  articles. Use Ollama if nothing should leave your server.
- **`PRIVACY=strict`** cuts that down to the minimum: only `interests.md` goes along – no reading
  history examples, no starred titles, lean excerpt prompts – and clicks are stored by date only.
- **Private notes:** anything between `<!-- local-only -->` and `<!-- /local-only -->` in
  `interests.md` is never sent to a cloud provider.
- **You can check it:** every LLM call is logged locally (`LLM_AUDIT`); `privacy-report` and the
  status page show what went where. `REASONING_EFFORT=none` also avoids paying for "thinking"
  tokens on hybrid models.
- The feed URL contains a secret token. Anyone with the URL can read your digest, so treat it
  like a password.

## Development

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests
```

The tests need neither Laya nor embeddings nor network access, and run on every push (GitHub
Actions). They cover the LLM client (thinking-mode fallback, also in parallel; rate limits; JSON
repair), selection, feed escaping, settings and presets, and the web server (secret path, no open
redirect, clicks only from people, reports only from a fixed list), fading signals, topic feeds,
notifications and a complete run with a fake source and a fake LLM.

## Roadmap

Planned work, especially on privacy and the digest layout, is tracked in [ROADMAP.md](ROADMAP.md).

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md). You may use, modify and share feed-digestive for any
noncommercial purpose: personal use, research, education, charitable and public organisations.
Commercial use, including use of parts of the code, is not permitted. For commercial licensing,
please get in touch.

This makes feed-digestive *source available*, not open source in the OSI sense.

Dependencies such as httpx, fastembed, PyTorch and [Laya](https://laya.convaiinnovations.com/)
(Apache 2.0) are covered by their own licenses and are not part of this repository.
