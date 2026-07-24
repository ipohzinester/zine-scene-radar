# Radar Pipeline (`/radar`)

This folder contains the Python automation that powers the Zine Scene
Radar. It runs server-side only (locally, or via GitHub Actions) and is
never loaded by the browser.

## Modules

| File | Purpose |
|---|---|
| `fetch_sources.py` | Fetches RSS/Atom feeds, Google News RSS search results, and curated sources. Public data only — no scraping, no login bypass, no paywall bypass. |
| `normalize.py` | Cleans text, canonicalizes URLs, normalizes dates, generates stable IDs. |
| `deduplicate.py` | Removes exact/near-duplicate candidates and anything already processed in a previous run. |
| `ai_editor.py` | Sends candidates to the OpenAI API for relevance classification + summarization. Validates the JSON response strictly; rejects anything malformed. |
| `update_news.py` | Orchestrates the full pipeline end to end and writes `data/news.json` / `data/processed.json`. |

## Running locally

```bash
cd radar
pip install -r requirements.txt

export AI_API_KEY="sk-..."          # required to actually classify items
export AI_MODEL="gpt-4o-mini"       # optional, defaults to gpt-4o-mini
export AI_CONFIDENCE_THRESHOLD="0.70"  # optional, defaults to 0.70
export MAX_AI_ITEMS_PER_RUN="30"    # optional, defaults to 30

python update_news.py
```

If neither `AI_API_KEY` nor `OPENAI_API_KEY` is set, the AI editor will
fail closed (every candidate is rejected/skipped) rather than guessing —
the rest of the pipeline (fetch, normalize, dedupe) still runs safely.

**Don't want to pay for OpenAI?** Google's Gemini API has a free tier
(no credit card needed) with an OpenAI-compatible endpoint. Get a key at
[Google AI Studio](https://aistudio.google.com/apikey), then set:

```bash
export AI_API_KEY="your-gemini-key"
export AI_API_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/"
export AI_MODEL="gemini-2.5-flash-lite"
```

See the root `README.md` → "Using a free AI provider instead of OpenAI"
for more detail.

## Testing without hitting the OpenAI API

The unit tests in `../tests/` exercise `normalize.py`, `deduplicate.py`,
and the `ai_editor.py` validation logic (including malformed-response
handling) without making real network or API calls.
