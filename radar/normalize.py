"""
normalize.py

Normalizes raw candidate items fetched from RSS / Google News feeds:
- cleans whitespace and HTML entities/fragments
- canonicalizes URLs (strips known tracking parameters, keeps meaningful ones)
- parses/normalizes publication dates to ISO 8601 UTC
- normalizes source names
- generates a deterministic stable ID from the canonical URL
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

try:
    from dateutil import parser as dateutil_parser
except ImportError:  # pragma: no cover - exercised only if dependency missing
    dateutil_parser = None


# Tracking / analytics query parameters that are safe to strip because they
# carry no meaning for identifying or loading the resource.
TRACKING_PARAM_PREFIXES = (
    "utm_",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref_src",
    "ref_url",
    "spm",
    "igshid",
)

TRACKING_PARAM_EXACT = {
    "ref",
    "source",
    "cmpid",
}

HTML_TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")


def clean_text(text: str | None) -> str:
    """Collapse whitespace, unescape HTML entities, and strip HTML tags."""
    if not text:
        return ""
    text = html.unescape(text)
    text = HTML_TAG_RE.sub(" ", text)
    text = WHITESPACE_RE.sub(" ", text)
    return text.strip()


def normalize_source_name(source: str | None) -> str:
    """Normalize a source/publication name for consistent display."""
    if not source:
        return "Unknown Source"
    source = clean_text(source)
    # Collapse repeated separators like "Example News - Example News"
    source = re.sub(r"\s*[-|]\s*", " - ", source).strip(" -")
    return source or "Unknown Source"


def _is_tracking_param(key: str) -> bool:
    key_lower = key.lower()
    if key_lower in TRACKING_PARAM_EXACT:
        return True
    return any(key_lower.startswith(prefix) for prefix in TRACKING_PARAM_PREFIXES)


def canonicalize_url(url: str | None) -> str:
    """
    Produce a canonical form of a URL for deduplication and stable ID
    generation. Removes known tracking parameters, lowercases scheme/host,
    strips default ports, trailing slashes, and fragment identifiers.
    Meaningful query parameters (e.g. article IDs, slugs) are preserved.
    """
    if not url:
        return ""

    url = url.strip()
    parts = urlsplit(url)

    scheme = (parts.scheme or "https").lower()
    netloc = parts.netloc.lower()
    # Strip default ports
    netloc = re.sub(r":80$", "", netloc)
    netloc = re.sub(r":443$", "", netloc)
    # Strip a leading "www."
    if netloc.startswith("www."):
        netloc = netloc[4:]

    path = parts.path or "/"
    # Collapse duplicate slashes and strip trailing slash (except root)
    path = re.sub(r"/{2,}", "/", path)
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]

    # Filter query params, keep order stable and drop tracking params
    query_pairs = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking_param(k)
    ]
    query_pairs.sort()
    query = urlencode(query_pairs)

    # Fragments are dropped entirely — they never affect the resource fetched
    canonical = urlunsplit((scheme, netloc, path, query, ""))
    return canonical


def generate_stable_id(url: str) -> str:
    """Generate a deterministic stable ID from a canonical URL."""
    canonical = canonicalize_url(url)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return digest[:16]


def normalize_date(raw_date: str | None) -> str | None:
    """
    Parse a wide variety of date formats (RSS pubDate, ISO 8601, etc.) and
    return an ISO 8601 UTC string, or None if parsing fails.
    Never invents a date — if the source didn't provide a parseable one,
    the caller should leave published_at as None rather than guessing.
    """
    if not raw_date:
        return None
    raw_date = raw_date.strip()
    if not raw_date:
        return None

    if dateutil_parser is not None:
        try:
            dt = dateutil_parser.parse(raw_date)
        except (ValueError, OverflowError, TypeError):
            return None
    else:
        # Minimal fallback if python-dateutil is unavailable: try a few
        # common explicit formats before giving up.
        dt = None
        for fmt in (
            "%a, %d %b %Y %H:%M:%S %z",
            "%a, %d %b %Y %H:%M:%S %Z",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
        ):
            try:
                dt = datetime.strptime(raw_date, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_item(raw_item: dict) -> dict:
    """
    Take a raw candidate item (as produced by fetch_sources.py) and return
    a normalized candidate dict ready for deduplication / AI classification.
    """
    url = (raw_item.get("url") or "").strip()
    canonical_url = canonicalize_url(url)

    normalized = {
        "id": generate_stable_id(url) if url else None,
        "title": clean_text(raw_item.get("title")),
        "description": clean_text(raw_item.get("description")),
        "url": url,
        "canonical_url": canonical_url,
        "source": normalize_source_name(raw_item.get("source")),
        "published_at": normalize_date(raw_item.get("published_at")),
        "fetched_from": raw_item.get("fetched_from", "unknown"),
    }
    return normalized
