"""
fetch_sources.py

Fetches candidate items from publicly available sources only:
  - RSS / Atom feeds listed in data/sources.json ("rss_feeds")
  - Google News RSS search results for configured queries
  - Curated source URLs (treated as RSS/Atom feeds as well)

This module never scrapes private pages, bypasses logins, or defeats
paywalls. It only reads publicly published RSS/Atom XML. Every fetch is
wrapped so that a single failing source never stops the whole run.
"""

from __future__ import annotations

import logging
import time
from urllib.parse import quote_plus

import feedparser
import requests

logger = logging.getLogger("radar.fetch_sources")

REQUEST_TIMEOUT_SECONDS = 15
USER_AGENT = "ZineSceneRadar/1.0 (+https://github.com/) publicly-available-signal-scanner"
GOOGLE_NEWS_RSS_BASE = "https://news.google.com/rss/search"
GOOGLE_NEWS_HL_PARAMS = "hl=en-MY&gl=MY&ceid=MY:en"


def _fetch_raw_feed_text(url: str) -> str | None:
    """Fetch the raw bytes of a feed URL with a timeout, returning None on failure."""
    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.text
    except requests.RequestException as exc:
        logger.warning("Failed to fetch %s: %s", url, exc)
        return None


def _parse_feed(feed_text: str, fallback_source_name: str, fetched_from: str) -> list[dict]:
    """Parse RSS/Atom feed text into a list of raw candidate items."""
    parsed = feedparser.parse(feed_text)
    items = []

    if parsed.bozo and not parsed.entries:
        # Malformed feed with nothing recoverable.
        logger.warning("Malformed feed with no entries (source=%s)", fallback_source_name)
        return items

    feed_title = getattr(parsed.feed, "title", None) or fallback_source_name

    for entry in parsed.entries:
        title = getattr(entry, "title", None)
        link = getattr(entry, "link", None)
        description = getattr(entry, "summary", None) or getattr(entry, "description", None)
        published = getattr(entry, "published", None) or getattr(entry, "updated", None)

        # A Google News RSS entry's <source> tag (if present) is a better
        # attribution than the generic "Google News" feed title.
        source_name = feed_title
        if hasattr(entry, "source") and getattr(entry.source, "title", None):
            source_name = entry.source.title

        if not link:
            # Cannot link back to the original source — skip entirely.
            continue

        items.append(
            {
                "title": title,
                "url": link,
                "description": description,
                "source": source_name,
                "published_at": published,
                "fetched_from": fetched_from,
            }
        )

    return items


def fetch_rss_feed(feed_url: str) -> list[dict]:
    """Fetch and parse a single RSS/Atom feed URL. Returns [] on any failure."""
    feed_text = _fetch_raw_feed_text(feed_url)
    if feed_text is None:
        return []
    return _parse_feed(feed_text, fallback_source_name=feed_url, fetched_from="rss_feed")


def fetch_google_news_query(query: str) -> list[dict]:
    """Fetch Google News RSS search results for a single query string."""
    encoded_query = quote_plus(query)
    url = f"{GOOGLE_NEWS_RSS_BASE}?q={encoded_query}&{GOOGLE_NEWS_HL_PARAMS}"
    feed_text = _fetch_raw_feed_text(url)
    if feed_text is None:
        return []
    return _parse_feed(feed_text, fallback_source_name="Google News", fetched_from="google_news")


def fetch_curated_source(source_url: str) -> list[dict]:
    """Curated sources are treated like RSS/Atom feeds — publicly published feeds only."""
    return fetch_rss_feed(source_url)


def fetch_all_sources(sources_config: dict, request_delay_seconds: float = 0.5) -> list[dict]:
    """
    Fetch every configured source: RSS feeds, Google News queries, and
    curated sources. Continues past individual failures. Returns the
    combined list of raw candidate items (not yet normalized/deduplicated).
    """
    all_items: list[dict] = []

    rss_feeds = sources_config.get("rss_feeds", []) or []
    google_queries = sources_config.get("google_news_queries", []) or []
    curated_sources = sources_config.get("curated_sources", []) or []

    for feed_url in rss_feeds:
        try:
            items = fetch_rss_feed(feed_url)
            logger.info("Fetched %d items from RSS feed %s", len(items), feed_url)
            all_items.extend(items)
        except Exception as exc:  # noqa: BLE001 - a single bad source must not stop the run
            logger.warning("Unexpected error fetching RSS feed %s: %s", feed_url, exc)
        time.sleep(request_delay_seconds)

    for query in google_queries:
        try:
            items = fetch_google_news_query(query)
            logger.info("Fetched %d items for Google News query '%s'", len(items), query)
            all_items.extend(items)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Unexpected error fetching Google News query '%s': %s", query, exc)
        time.sleep(request_delay_seconds)

    for source_url in curated_sources:
        try:
            items = fetch_curated_source(source_url)
            logger.info("Fetched %d items from curated source %s", len(items), source_url)
            all_items.extend(items)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Unexpected error fetching curated source %s: %s", source_url, exc)
        time.sleep(request_delay_seconds)

    return all_items
