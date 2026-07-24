import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "radar"))

from ai_editor import (  # noqa: E402
    MalformedAIResponseError,
    VALID_CATEGORIES,
    _validate_ai_output,
)
from update_news import prune_and_sort  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# data/news.json shape validation
# ---------------------------------------------------------------------------

def test_news_json_is_valid_and_well_shaped():
    news_path = REPO_ROOT / "data" / "news.json"
    with news_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    assert "updated_at" in data
    assert "items" in data
    assert isinstance(data["items"], list)


def test_categories_json_matches_ai_editor_categories():
    categories_path = REPO_ROOT / "data" / "categories.json"
    with categories_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    labels = {c["label"] for c in data["categories"]}
    assert labels == VALID_CATEGORIES


def test_sources_json_is_valid():
    sources_path = REPO_ROOT / "data" / "sources.json"
    with sources_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    assert isinstance(data["rss_feeds"], list)
    assert isinstance(data["google_news_queries"], list)
    assert isinstance(data["curated_sources"], list)


# ---------------------------------------------------------------------------
# AI response validation
# ---------------------------------------------------------------------------

def _valid_ai_json():
    return json.dumps(
        {
            "relevant": True,
            "confidence": 0.94,
            "category": "ZINE FAIR",
            "location": "Kuala Lumpur",
            "headline": "KL zine fair returns this weekend",
            "summary": "A gathering of independent publishers returns to Kuala Lumpur this weekend.",
            "language": "en",
            "reason": "Directly relevant to the Malaysian zine community.",
        }
    )


def test_validate_ai_output_accepts_well_formed_response():
    result = _validate_ai_output(_valid_ai_json())
    assert result["relevant"] is True
    assert result["category"] == "ZINE FAIR"


def test_validate_ai_output_rejects_malformed_json():
    with pytest.raises(MalformedAIResponseError):
        _validate_ai_output("this is not json at all {")


def test_validate_ai_output_rejects_missing_fields():
    broken = json.dumps({"relevant": True, "confidence": 0.9})
    with pytest.raises(MalformedAIResponseError):
        _validate_ai_output(broken)


def test_validate_ai_output_rejects_invalid_category():
    data = json.loads(_valid_ai_json())
    data["category"] = "TOTALLY MADE UP CATEGORY"
    with pytest.raises(MalformedAIResponseError):
        _validate_ai_output(json.dumps(data))


def test_validate_ai_output_rejects_out_of_range_confidence():
    data = json.loads(_valid_ai_json())
    data["confidence"] = 1.5
    with pytest.raises(MalformedAIResponseError):
        _validate_ai_output(json.dumps(data))


def test_validate_ai_output_strips_markdown_fences():
    fenced = "```json\n" + _valid_ai_json() + "\n```"
    result = _validate_ai_output(fenced)
    assert result["relevant"] is True


def test_validate_ai_output_truncates_overlong_headline():
    data = json.loads(_valid_ai_json())
    data["headline"] = " ".join(["word"] * 20)
    result = _validate_ai_output(json.dumps(data))
    assert len(result["headline"].split()) == 12


# ---------------------------------------------------------------------------
# Archive pruning / expiry
# ---------------------------------------------------------------------------

def _item(published_days_ago, item_id):
    published_at = (datetime.now(timezone.utc) - timedelta(days=published_days_ago)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    return {"id": item_id, "published_at": published_at}


def test_prune_and_sort_removes_items_older_than_90_days():
    items = [_item(10, "recent"), _item(200, "ancient")]
    result = prune_and_sort(items)
    ids = [item["id"] for item in result]
    assert "recent" in ids
    assert "ancient" not in ids


def test_prune_and_sort_orders_newest_first():
    items = [_item(30, "older"), _item(1, "newest"), _item(15, "middle")]
    result = prune_and_sort(items)
    ids = [item["id"] for item in result]
    assert ids == ["newest", "middle", "older"]


def test_prune_and_sort_caps_at_200_items():
    items = [_item(1, f"item-{i}") for i in range(250)]
    result = prune_and_sort(items)
    assert len(result) == 200
