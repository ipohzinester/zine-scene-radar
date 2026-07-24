#!/usr/bin/env python3
"""
update_news.py

The main Zine Scene Radar pipeline. Run by GitHub Actions on a schedule
(and locally for testing). Steps:

  1. Load existing news.json and processed.json.
  2. Fetch candidates from all configured sources.
  3. Normalize candidates.
  4. Deduplicate candidates (exact/near-duplicate + already-processed).
  5. Send up to MAX_AI_ITEMS_PER_RUN new candidates to the AI editor.
  6. Merge accepted items into the existing news archive.
  7. Drop items older than 90 days, sort newest first, cap at 200 items.
  8. Save data/news.json and data/processed.json.

Never deletes existing news if a source temporarily fails — a failed
fetch just means there are 0 new candidates from that source this run.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_editor import AIEditor  # noqa: E402
from deduplicate import deduplicate_candidates, filter_already_processed  # noqa: E402
from fetch_sources import fetch_all_sources  # noqa: E402
from normalize import normalize_item  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("radar.update_news")

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
NEWS_PATH = DATA_DIR / "news.json"
SOURCES_PATH = DATA_DIR / "sources.json"
PROCESSED_PATH = DATA_DIR / "processed.json"

MAX_ARCHIVE_AGE_DAYS = 90
MAX_ARCHIVE_ITEMS = 200
DEFAULT_MAX_AI_ITEMS_PER_RUN = 30


def load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to load %s (%s); using default", path, exc)
        return default


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def get_max_ai_items_per_run() -> int:
    raw = os.environ.get("MAX_AI_ITEMS_PER_RUN")
    if raw is None:
        return DEFAULT_MAX_AI_ITEMS_PER_RUN
    try:
        value = int(raw)
        return value if value > 0 else DEFAULT_MAX_AI_ITEMS_PER_RUN
    except ValueError:
        return DEFAULT_MAX_AI_ITEMS_PER_RUN


def build_news_item(candidate: dict, editorial: dict, now_iso: str) -> dict:
    return {
        "id": candidate["id"],
        "title": candidate["title"],
        "headline": editorial["headline"],
        "summary": editorial["summary"],
        "url": candidate["url"],
        "source": candidate["source"],
        "published_at": candidate.get("published_at") or now_iso,
        "discovered_at": now_iso,
        "category": editorial["category"],
        "location": editorial.get("location"),
        "language": editorial["language"],
        "confidence": editorial["confidence"],
        "origin": "discovered",
    }


def prune_and_sort(items: list[dict]) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_ARCHIVE_AGE_DAYS)

    def parse_dt(value: str | None) -> datetime:
        if not value:
            return datetime.min.replace(tzinfo=timezone.utc)
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)

    fresh = [item for item in items if parse_dt(item.get("published_at")) >= cutoff]
    fresh.sort(key=lambda item: parse_dt(item.get("published_at")), reverse=True)
    return fresh[:MAX_ARCHIVE_ITEMS]


def run_pipeline() -> dict:
    stats = {
        "sources_fetched": 0,
        "total_candidates": 0,
        "duplicates_removed": 0,
        "already_processed_skipped": 0,
        "ai_items_processed": 0,
        "accepted": 0,
        "rejected": 0,
        "failed": 0,
    }

    news_data = load_json(NEWS_PATH, {"updated_at": None, "items": []})
    processed_data = load_json(PROCESSED_PATH, {"processed_urls": {}})
    sources_config = load_json(
        SOURCES_PATH, {"rss_feeds": [], "google_news_queries": [], "curated_sources": []}
    )

    existing_items = news_data.get("items", [])
    processed_urls = processed_data.get("processed_urls", {})

    logger.info("Fetching candidates from configured sources...")
    raw_candidates = fetch_all_sources(sources_config)
    stats["sources_fetched"] = (
        len(sources_config.get("rss_feeds", []))
        + len(sources_config.get("google_news_queries", []))
        + len(sources_config.get("curated_sources", []))
    )
    stats["total_candidates"] = len(raw_candidates)
    logger.info("Fetched %d raw candidates", len(raw_candidates))

    normalized = [normalize_item(c) for c in raw_candidates]
    normalized = [c for c in normalized if c.get("url")]

    deduped = deduplicate_candidates(normalized)
    stats["duplicates_removed"] = len(normalized) - len(deduped)

    fresh_candidates = filter_already_processed(deduped, processed_urls)
    stats["already_processed_skipped"] = len(deduped) - len(fresh_candidates)

    max_ai_items = get_max_ai_items_per_run()
    candidates_for_ai = fresh_candidates[:max_ai_items]
    logger.info(
        "%d fresh candidates after dedup/history filter; sending %d to AI (cap=%d)",
        len(fresh_candidates), len(candidates_for_ai), max_ai_items,
    )

    editor = AIEditor()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    accepted_items = []
    for candidate in candidates_for_ai:
        stats["ai_items_processed"] += 1
        try:
            editorial = editor.classify(candidate)
        except Exception as exc:  # noqa: BLE001 - never let one item kill the run
            logger.error("Unexpected failure classifying candidate: %s", exc)
            stats["failed"] += 1
            editorial = None

        # Mark as processed regardless of outcome so we never re-send it.
        processed_urls[candidate["canonical_url"]] = now_iso

        if editorial is None:
            stats["rejected"] += 1
            continue

        stats["accepted"] += 1
        accepted_items.append(build_news_item(candidate, editorial, now_iso))

    merged_by_id = {item["id"]: item for item in existing_items}
    for item in accepted_items:
        merged_by_id[item["id"]] = item

    final_items = prune_and_sort(list(merged_by_id.values()))

    news_data = {
        "updated_at": now_iso,
        "items": final_items,
    }
    processed_data = {"processed_urls": processed_urls}

    save_json(NEWS_PATH, news_data)
    save_json(PROCESSED_PATH, processed_data)

    logger.info("Pipeline complete: %s", json.dumps(stats))
    return stats


if __name__ == "__main__":
    run_pipeline()
