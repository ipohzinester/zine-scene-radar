# 📡 Zine Scene Radar

**Malaysia's DIY Publishing Signal**

A living, AI-assisted radar that scans publicly available news, events,
open calls, zine drops, zine fairs, workshops, artist books, and small
press activity from the Malaysian zine and independent publishing scene.

> AI discovers. Humans decide. The scene stays yours.

This is **not** a generic news aggregator or a corporate media site — it's
meant to feel like a strange little internet machine built to listen to
the Malaysian zine scene: pirate radio for DIY publishing, photocopy
aesthetics, early-internet weirdness.

---

## What the Radar does

- Scans public RSS feeds and Google News search results for signals
  related to Malaysian zines and DIY publishing.
- Uses an AI editorial assistant to check relevance, deduplicate, and
  write a short, strictly factual summary of each item.
- Never invents facts, dates, locations, or URLs. Every item links back
  to its original source.
- Publishes the result as a static `data/news.json` file that the
  frontend reads directly — no backend server required.

## How it works (architecture)

```
PUBLIC INTERNET
   |
   |  RSS feeds, Google News RSS searches, curated sources
   v
GitHub Actions (scheduled, every 6 hours, or manual trigger)
   |
   v
radar/fetch_sources.py   -> fetch raw candidates
   |
   v
radar/normalize.py       -> clean text, canonical URLs, dates, stable IDs
   |
   v
radar/deduplicate.py     -> remove dupes + already-processed items
   |
   v
radar/ai_editor.py       -> AI relevance check + summary (OpenAI API)
   |
   v
radar/update_news.py     -> merge, prune, sort, save
   |
   v
data/news.json  ---->  GitHub commit  ---->  GitHub Pages
                                                   |
                                                   v
                                     Static Radar frontend (index.html)
```

The browser **never** calls the OpenAI API and **never** contains an API
key. All AI calls happen server-side, inside the GitHub Actions workflow
(or a developer's own machine during local testing).

## Repository structure

```
/
├── index.html                  Standalone Radar homepage
├── assets/
│   ├── css/style.css            Zine/photocopy aesthetic, scoped to .zsr
│   └── js/app.js                Fetches data/news.json, renders UI, no build step
├── data/
│   ├── news.json                Published signal archive (generated)
│   ├── sources.json              RSS feeds / Google News queries / curated sources
│   ├── categories.json           Category list used by both AI + frontend
│   └── processed.json            History of processed URLs (generated)
├── radar/
│   ├── fetch_sources.py          Public RSS/Google News fetcher
│   ├── normalize.py               Text/URL/date normalization + stable IDs
│   ├── deduplicate.py             Dedup + already-processed filtering
│   ├── ai_editor.py               OpenAI-backed editorial classification
│   ├── update_news.py             Pipeline orchestrator (entry point)
│   ├── requirements.txt
│   └── README.md
├── tests/
│   ├── test_normalize.py
│   ├── test_deduplicate.py
│   └── test_news.py
├── .github/workflows/radar.yml    Scheduled + manual GitHub Actions workflow
└── .gitignore
```

## Running the frontend locally

No build step, no dependencies. From the project root:

```bash
python -m http.server 8000
```

Then open <http://localhost:8000> in a browser. The page loads
`data/news.json` and `data/categories.json` via relative paths, so it
also works correctly when deployed under a GitHub Pages subpath like
`https://<user>.github.io/<repo>/`.

## Using a free AI provider instead of OpenAI

You don't have to pay for OpenAI to run this. The AI editor works against
**any OpenAI-compatible API** — just point it at a different `base_url`.
Google's Gemini API has a genuinely free tier (no credit card required)
that speaks the OpenAI-compatible format natively, which makes it a drop-in
swap:

1. Get a free key at [Google AI Studio](https://aistudio.google.com/apikey)
   (sign in with a Google account, no billing needed).
2. Set these instead of `OPENAI_API_KEY` / `OPENAI_MODEL`:

   ```bash
   export AI_API_KEY="your-gemini-key"
   export AI_API_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/"
   export AI_MODEL="gemini-2.5-flash-lite"   # a current free-tier model
   ```

3. Run `python update_news.py` as usual.

On GitHub Actions, set `AI_API_KEY` as a **secret** and `AI_MODEL` /
`AI_API_BASE_URL` as **repository variables** (see the GitHub Actions
section below) instead of `OPENAI_API_KEY` / `OPENAI_MODEL`.

A couple of things worth knowing:
- Free tiers come with rate limits (requests per minute/day) that change
  over time — check Google's current numbers in AI Studio before relying
  on it for a busy schedule. With `MAX_AI_ITEMS_PER_RUN` capped at 30 and
  the workflow running every 6 hours, this project's usage is modest and
  should comfortably fit inside a free tier.
- Groq and OpenRouter are two other providers with free/cheap tiers and
  OpenAI-compatible endpoints, if you'd rather compare options — the same
  `AI_API_KEY` / `AI_API_BASE_URL` / `AI_MODEL` pattern works for those too.
- `OPENAI_API_KEY` / `OPENAI_MODEL` still work as fallbacks if you'd
  rather stick with OpenAI directly.

## Running the AI pipeline locally

```bash
cd radar
pip install -r requirements.txt

export OPENAI_API_KEY="sk-..."         # required — never commit this
export OPENAI_MODEL="gpt-4o-mini"      # optional, default shown
export AI_CONFIDENCE_THRESHOLD="0.70"  # optional, default shown
export MAX_AI_ITEMS_PER_RUN="30"       # optional, default shown

python update_news.py
```

This will fetch sources, normalize, deduplicate, classify with AI, and
update `../data/news.json` and `../data/processed.json` in place. If a
source fetch fails, the run continues and existing news is never
deleted because of it.

### Configuration reference

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `AI_API_KEY` | Yes (for AI classification), unless using `OPENAI_API_KEY` | — | API key for your chosen provider (OpenAI, Gemini, Groq, etc). Preferred over `OPENAI_API_KEY`. Read from the environment only; never hardcoded, never sent to the browser. |
| `AI_MODEL` | No | falls back to `OPENAI_MODEL`, then `gpt-4o-mini` | Model name for your chosen provider (e.g. `gemini-2.5-flash-lite`). |
| `AI_API_BASE_URL` | No | OpenAI's default endpoint | Set this to use a different OpenAI-compatible provider, e.g. `https://generativelanguage.googleapis.com/v1beta/openai/` for Gemini. |
| `OPENAI_API_KEY` | Fallback | — | Kept for backward compatibility if you're using OpenAI directly and prefer this name. |
| `OPENAI_MODEL` | Fallback | `gpt-4o-mini` | Kept for backward compatibility. |
| `AI_CONFIDENCE_THRESHOLD` | No | `0.70` | Minimum AI confidence (0–1) required to accept an item. |
| `MAX_AI_ITEMS_PER_RUN` | No | `30` | Cost control — caps how many new candidates are sent to the AI per run. |

See "Using a free AI provider instead of OpenAI" above for the Gemini free-tier setup.

## Adding sources

Edit `data/sources.json`:

```json
{
  "rss_feeds": ["https://example.com/feed.xml"],
  "google_news_queries": ["Malaysia zine", "zine Kuala Lumpur", "..."],
  "curated_sources": ["https://example.org/another-feed.xml"]
}
```

- `rss_feeds` / `curated_sources`: any publicly published RSS or Atom feed
  URL. Don't add anything requiring login or paywall bypass.
- `google_news_queries`: plain search phrases — the pipeline builds the
  Google News RSS search URL for you.

Leave arrays empty if you don't have a verified source yet — the
pipeline treats an empty array as "nothing configured" and simply skips
that source type.

## GitHub Actions

The workflow at `.github/workflows/radar.yml`:

- Runs automatically every 6 hours (`cron: "0 */6 * * *"`).
- Can also be triggered manually via **Actions → Zine Scene Radar Scan →
  Run workflow** (`workflow_dispatch`).
- Installs dependencies, runs the pipeline, validates the resulting JSON,
  runs the test suite, and commits `data/` only if something actually
  changed.

### Required GitHub secret

Set under **Settings → Secrets and variables → Actions → Secrets**:

- `AI_API_KEY` — your API key, for whichever provider you're using
  (OpenAI, Gemini's free tier, Groq, etc). `OPENAI_API_KEY` also still
  works if you'd rather keep that name.

### Optional GitHub repository variables

Set under **Settings → Secrets and variables → Actions → Variables**:

- `AI_MODEL` — e.g. `gemini-2.5-flash-lite` for Gemini, or an OpenAI
  model name if you're sticking with OpenAI.
- `AI_API_BASE_URL` — e.g.
  `https://generativelanguage.googleapis.com/v1beta/openai/` for Gemini.
  Leave unset to use OpenAI directly.
- `AI_CONFIDENCE_THRESHOLD`
- `MAX_AI_ITEMS_PER_RUN`

## Enabling GitHub Pages

1. Push this repository to GitHub.
2. Go to **Settings → Pages**.
3. Under **Build and deployment**, set **Source** to "Deploy from a
   branch," pick the branch (e.g. `main`) and root folder (`/`).
4. Save. Your Radar will be live at
   `https://<username>.github.io/<repo-name>/`.

No backend server is required — it's a fully static site.

## Manually triggering a scan

Go to the repository's **Actions** tab → **Zine Scene Radar Scan** →
**Run workflow**. This runs the same pipeline as the scheduled job.

## Submitting community signals

The homepage has a **"📢 SEND A SIGNAL"** section. Until a real
submission portal exists, `COMMUNITY_SUBMISSION_URL` in
`assets/js/app.js` is left as an empty placeholder and the button is
hidden in favor of a "Submission portal coming soon" message. When a
real destination (a form, an email, a Google Form, etc.) is ready, set
`COMMUNITY_SUBMISSION_URL` to that URL and the button will appear
automatically. The data format already supports an `"origin": "community"`
value for future community-submitted items, alongside `"origin":
"discovered"` for AI-discovered ones.

## Future embedding

This project is architected so the frontend never depends on a parent
page:

- All CSS is scoped under a single `.zsr` root class.
- `app.js` is a self-invoking function with no leaked globals.
- All data comes from `data/news.json` / `data/categories.json`.
- The marquee markup/logic is already isolated enough to be lifted into
  a future `embed.html` that renders only the ticker at ~40–50px height.

**`embed.html` is intentionally not built yet** — this repository is the
standalone Radar first. A follow-up project step will extract the
marquee into a compact embeddable widget for use on other sites (e.g.
`jom.buat.zine`).

## Testing

```bash
pip install -r radar/requirements.txt pytest
python -m pytest tests/ -v
```

Tests cover URL normalization/canonicalization, tracking-parameter
removal, stable ID generation, date parsing, duplicate detection,
already-processed filtering, AI response validation (including malformed
JSON, invalid categories, out-of-range confidence), and archive
pruning/sorting (expiry + 200-item cap).
