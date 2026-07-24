"""
deduplicate.py

Deduplicates normalized candidate items:
- exact/canonical URL duplicates
- obvious near-duplicate titles (same story from multiple aggregators)
- filters out items already processed in a previous run (tracked in
  data/processed.json), so we never send the same URL to the AI twice.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

TITLE_SIMILARITY_THRESHOLD = 0.90


def _normalize_title_for_comparison(title: str) -> str:
    title = title.lower().strip()
    title = re.sub(r"[^\w\s]", "", title)
    title = re.sub(r"\s+", " ", title)
    return title


def _titles_are_near_duplicates(title_a: str, title_b: str) -> bool:
    a = _normalize_title_for_comparison(title_a)
    b = _normalize_title_for_comparison(title_b)
    if not a or not b:
        return False
    if a == b:
        return True
    ratio = SequenceMatcher(None, a, b).ratio()
    return ratio >= TITLE_SIMILARITY_THRESHOLD


def deduplicate_candidates(candidates: list[dict]) -> list[dict]:
    """
    Given a list of normalized candidate items, remove:
      1. Items with no usable URL.
      2. Exact canonical URL duplicates (keep first occurrence).
      3. Obvious near-duplicate titles (keep first occurrence).
    Does not attempt to merge distinct stories that merely share a topic —
    only removes items that are almost certainly the same story.
    """
    seen_urls: set[str] = set()
    seen_titles: list[str] = []
    deduped: list[dict] = []

    for item in candidates:
        canonical_url = item.get("canonical_url") or ""
        title = item.get("title") or ""

        if not canonical_url:
            # No usable URL means we can never link back to a source.
            continue

        if canonical_url in seen_urls:
            continue

        if any(_titles_are_near_duplicates(title, seen) for seen in seen_titles):
            continue

        seen_urls.add(canonical_url)
        seen_titles.append(title)
        deduped.append(item)

    return deduped


def filter_already_processed(candidates: list[dict], processed_urls: dict) -> list[dict]:
    """
    Remove candidates whose canonical URL already exists in the processed
    history, so previously-seen items are never re-sent to the AI editor.
    """
    fresh = []
    for item in candidates:
        canonical_url = item.get("canonical_url") or ""
        if canonical_url and canonical_url not in processed_urls:
            fresh.append(item)
    return fresh
