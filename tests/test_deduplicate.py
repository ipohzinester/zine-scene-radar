import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "radar"))

from deduplicate import deduplicate_candidates, filter_already_processed  # noqa: E402


def make_item(title, canonical_url, url=None):
    return {
        "title": title,
        "canonical_url": canonical_url,
        "url": url or canonical_url,
    }


def test_deduplicate_removes_exact_canonical_url_duplicates():
    items = [
        make_item("KL Zine Fair Returns", "https://example.com/a"),
        make_item("KL Zine Fair Returns (dup)", "https://example.com/a"),
    ]
    result = deduplicate_candidates(items)
    assert len(result) == 1
    assert result[0]["title"] == "KL Zine Fair Returns"


def test_deduplicate_removes_near_duplicate_titles():
    items = [
        make_item("KL Zine Fair Returns This Weekend", "https://example.com/a"),
        make_item("KL Zine Fair Returns This Weekend!", "https://another.com/b"),
    ]
    result = deduplicate_candidates(items)
    assert len(result) == 1


def test_deduplicate_keeps_distinct_stories():
    items = [
        make_item("KL Zine Fair Returns This Weekend", "https://example.com/a"),
        make_item("Open Call For Malaysian Artists Announced", "https://another.com/b"),
    ]
    result = deduplicate_candidates(items)
    assert len(result) == 2


def test_deduplicate_skips_items_without_url():
    items = [
        {"title": "No URL item", "canonical_url": "", "url": ""},
        make_item("Valid item", "https://example.com/a"),
    ]
    result = deduplicate_candidates(items)
    assert len(result) == 1
    assert result[0]["title"] == "Valid item"


def test_filter_already_processed_removes_known_urls():
    items = [
        make_item("Story A", "https://example.com/a"),
        make_item("Story B", "https://example.com/b"),
    ]
    processed = {"https://example.com/a": "2026-07-01T00:00:00Z"}
    result = filter_already_processed(items, processed)
    assert len(result) == 1
    assert result[0]["title"] == "Story B"


def test_filter_already_processed_keeps_all_when_history_empty():
    items = [make_item("Story A", "https://example.com/a")]
    result = filter_already_processed(items, {})
    assert len(result) == 1
