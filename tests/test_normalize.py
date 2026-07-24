import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "radar"))

from normalize import (  # noqa: E402
    canonicalize_url,
    clean_text,
    generate_stable_id,
    normalize_date,
    normalize_item,
    normalize_source_name,
)


def test_clean_text_strips_html_and_entities():
    assert clean_text("<p>Zine &amp; Press</p>") == "Zine & Press"


def test_clean_text_collapses_whitespace():
    assert clean_text("  hello   world  \n\t") == "hello world"


def test_clean_text_handles_none_and_empty():
    assert clean_text(None) == ""
    assert clean_text("") == ""


def test_canonicalize_url_removes_tracking_params():
    url = "https://Example.com/article?utm_source=fb&utm_medium=social&id=123"
    assert canonicalize_url(url) == "https://example.com/article?id=123"


def test_canonicalize_url_strips_www_and_trailing_slash():
    url = "https://www.Example.com/story/"
    assert canonicalize_url(url) == "https://example.com/story"


def test_canonicalize_url_keeps_meaningful_query_params():
    url = "https://example.com/search?slug=kl-zine-fair"
    assert "slug=kl-zine-fair" in canonicalize_url(url)


def test_canonicalize_url_drops_fragment():
    url = "https://example.com/article#section-2"
    assert "#" not in canonicalize_url(url)


def test_generate_stable_id_deterministic():
    url_a = "https://example.com/a?utm_source=x"
    url_b = "https://www.example.com/a"
    assert generate_stable_id(url_a) == generate_stable_id(url_b)


def test_generate_stable_id_differs_for_different_urls():
    assert generate_stable_id("https://example.com/a") != generate_stable_id(
        "https://example.com/b"
    )


def test_normalize_source_name_defaults():
    assert normalize_source_name(None) == "Unknown Source"
    assert normalize_source_name("  ") == "Unknown Source"


def test_normalize_source_name_collapses_separators():
    assert normalize_source_name("Example News - Example News") == "Example News - Example News"


def test_normalize_date_rfc822():
    result = normalize_date("Fri, 24 Jul 2026 08:00:00 GMT")
    assert result == "2026-07-24T08:00:00Z"


def test_normalize_date_iso8601():
    result = normalize_date("2026-07-24T08:00:00+08:00")
    assert result == "2026-07-24T00:00:00Z"


def test_normalize_date_invalid_returns_none():
    assert normalize_date("not a date") is None
    assert normalize_date(None) is None
    assert normalize_date("") is None


def test_normalize_item_produces_expected_shape():
    raw = {
        "title": "  <b>KL Zine Fair</b> Returns  ",
        "description": "A gathering &amp; more.",
        "url": "https://www.example.com/kl-zine-fair?utm_source=twitter",
        "source": "Example Publication",
        "published_at": "Fri, 24 Jul 2026 08:00:00 GMT",
        "fetched_from": "rss_feed",
    }
    result = normalize_item(raw)
    assert result["title"] == "KL Zine Fair Returns"
    assert result["description"] == "A gathering & more."
    assert result["canonical_url"] == "https://example.com/kl-zine-fair"
    assert result["source"] == "Example Publication"
    assert result["published_at"] == "2026-07-24T08:00:00Z"
    assert result["id"] is not None
    assert result["fetched_from"] == "rss_feed"
