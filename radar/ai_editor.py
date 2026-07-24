"""
ai_editor.py

The AI editorial assistant for the Zine Scene Radar. It classifies whether
a candidate item is genuinely relevant to the Malaysian zine / DIY
publishing scene, and if so, produces a short, strictly-factual summary.

The AI never invents facts, dates, locations, or URLs. It only classifies
and summarizes what was actually fetched from a public source. If the
model's output is malformed or the API call fails, the item is safely
rejected/skipped rather than guessed at.

API key handling:
  - Reads AI_API_KEY (preferred) or OPENAI_API_KEY (fallback) from the
    environment. Never hardcoded.
  - This module works against any OpenAI-compatible provider — set
    AI_API_BASE_URL to point at a different endpoint (e.g. Google
    Gemini's free-tier OpenAI-compatible endpoint) alongside a matching
    AI_MODEL name and API key for that provider.
  - This module is only ever invoked server-side (GitHub Actions / local
    dev with an env var). It must never run in the browser.
"""

from __future__ import annotations

import json
import logging
import os
import time

from openai import OpenAI, APIError, APITimeoutError, RateLimitError

logger = logging.getLogger("radar.ai_editor")

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_CONFIDENCE_THRESHOLD = 0.70
MAX_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 2

VALID_CATEGORIES = {
    "ZINE DROP",
    "EVENT",
    "ZINE FAIR",
    "ZINE SWAP",
    "OPEN CALL",
    "WORKSHOP",
    "EXHIBITION",
    "SMALL PRESS",
    "ARTIST BOOK",
    "COMMUNITY",
    "CALL FOR SUBMISSIONS",
    "OTHER",
}

VALID_LANGUAGES = {"en", "ms", "mixed", "other"}

SYSTEM_PROMPT = """You are the editorial assistant for the Zine Scene Radar, \
a project that tracks publicly available signals from Malaysia's DIY \
publishing and independent zine scene.

Your job is ONLY to classify and summarize the single candidate article \
given to you. You must never invent facts, dates, locations, quotes, or \
URLs beyond what is present in the provided title/description/source.

Consider RELEVANT: Malaysian zines, zinesters, self-publishers, small \
presses, artist books, zine fairs, zine swaps, DIY/independent publishing, \
zine workshops, open calls relevant to Malaysian creators, exhibitions \
specifically connected to zines or artist books, and creative communities \
directly connected to independent publishing in Malaysia.

Consider NOT RELEVANT: generic international zine news with no Malaysian \
connection, generic commercial/magazine publishing industry news, \
unrelated art events or book launches, generic cultural news, spam, SEO \
content, and anything that merely contains the word "zine" without a real \
connection to the Malaysian zine/DIY publishing community.

Respond ONLY with a single JSON object, no preamble, no markdown fences, \
matching exactly this shape:
{
  "relevant": true or false,
  "confidence": a number between 0 and 1,
  "category": one of ["ZINE DROP","EVENT","ZINE FAIR","ZINE SWAP","OPEN CALL","WORKSHOP","EXHIBITION","SMALL PRESS","ARTIST BOOK","COMMUNITY","CALL FOR SUBMISSIONS","OTHER"],
  "location": a Malaysian state/city/"Online"/"Malaysia / Nationwide" ONLY IF clearly supported by the text, otherwise null,
  "headline": a short headline, maximum 12 words, no invented details,
  "summary": one concise sentence, maximum 30 words, no invented details,
  "language": one of ["en","ms","mixed","other"],
  "reason": a short one-sentence explanation of the relevance decision
}

If the item is not relevant, still return valid JSON with "relevant": false \
and your best-effort classification fields (they will be discarded).
Never fabricate a location if the source text doesn't support one — use null.
"""


class MalformedAIResponseError(Exception):
    """Raised when the AI's response cannot be safely parsed/validated."""


def _build_user_prompt(candidate: dict) -> str:
    return json.dumps(
        {
            "title": candidate.get("title", ""),
            "description": candidate.get("description", ""),
            "source": candidate.get("source", ""),
            "url": candidate.get("url", ""),
            "published_at": candidate.get("published_at"),
        },
        ensure_ascii=False,
    )


def _validate_ai_output(raw_text: str) -> dict:
    """
    Parse and validate the AI's JSON response. Raises MalformedAIResponseError
    if anything is missing, malformed, or out of range so the caller can
    safely reject the item instead of guessing.
    """
    text = raw_text.strip()
    # Defensively strip markdown fences if the model added them anyway.
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MalformedAIResponseError(f"Response was not valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise MalformedAIResponseError("Response JSON was not an object")

    required_fields = [
        "relevant",
        "confidence",
        "category",
        "headline",
        "summary",
        "language",
        "reason",
    ]
    for field in required_fields:
        if field not in data:
            raise MalformedAIResponseError(f"Missing required field: {field}")

    if not isinstance(data["relevant"], bool):
        raise MalformedAIResponseError("'relevant' must be a boolean")

    try:
        confidence = float(data["confidence"])
    except (TypeError, ValueError) as exc:
        raise MalformedAIResponseError("'confidence' must be a number") from exc
    if not (0.0 <= confidence <= 1.0):
        raise MalformedAIResponseError("'confidence' must be between 0 and 1")
    data["confidence"] = confidence

    if data["category"] not in VALID_CATEGORIES:
        raise MalformedAIResponseError(f"Invalid category: {data['category']}")

    if data["language"] not in VALID_LANGUAGES:
        raise MalformedAIResponseError(f"Invalid language: {data['language']}")

    if not isinstance(data["headline"], str) or not data["headline"].strip():
        raise MalformedAIResponseError("'headline' must be a non-empty string")

    if not isinstance(data["summary"], str) or not data["summary"].strip():
        raise MalformedAIResponseError("'summary' must be a non-empty string")

    location = data.get("location")
    if location is not None and not isinstance(location, str):
        raise MalformedAIResponseError("'location' must be a string or null")

    # Enforce word-count limits defensively (the model is prompted, but we
    # still verify rather than trust it).
    if len(data["headline"].split()) > 12:
        data["headline"] = " ".join(data["headline"].split()[:12])
    if len(data["summary"].split()) > 30:
        data["summary"] = " ".join(data["summary"].split()[:30])

    return data


class AIEditor:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        confidence_threshold: float | None = None,
        base_url: str | None = None,
    ):
        # AI_API_KEY takes priority so this class works unmodified against
        # any OpenAI-compatible provider (OpenAI itself, Google Gemini's
        # OpenAI-compatible endpoint, Groq, OpenRouter, etc). OPENAI_API_KEY
        # is kept as a fallback for backward compatibility.
        self.api_key = (
            api_key
            or os.environ.get("AI_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
        )
        self.model = (
            model
            or os.environ.get("AI_MODEL")
            or os.environ.get("OPENAI_MODEL", DEFAULT_MODEL)
        )
        # Optional: point the OpenAI SDK at a different OpenAI-compatible
        # endpoint. Leave unset to use OpenAI's own API. Set to
        # "https://generativelanguage.googleapis.com/v1beta/openai/" (with
        # a Gemini API key + a gemini-* model name) to run entirely on
        # Google's free tier instead.
        self.base_url = base_url or os.environ.get("AI_API_BASE_URL") or None
        threshold_env = os.environ.get("AI_CONFIDENCE_THRESHOLD")
        if confidence_threshold is not None:
            self.confidence_threshold = confidence_threshold
        elif threshold_env is not None:
            try:
                self.confidence_threshold = float(threshold_env)
            except ValueError:
                self.confidence_threshold = DEFAULT_CONFIDENCE_THRESHOLD
        else:
            self.confidence_threshold = DEFAULT_CONFIDENCE_THRESHOLD

        if self.api_key:
            client_kwargs = {"api_key": self.api_key}
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            self._client = OpenAI(**client_kwargs)
        else:
            self._client = None

    def _call_model(self, candidate: dict) -> str:
        """Call the OpenAI API with retries and exponential backoff."""
        if self._client is None:
            raise RuntimeError("OPENAI_API_KEY is not configured")

        last_exc: Exception | None = None
        backoff = INITIAL_BACKOFF_SECONDS

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = self._client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": _build_user_prompt(candidate)},
                    ],
                    temperature=0.2,
                    max_tokens=400,
                )
                return response.choices[0].message.content or ""
            except (APITimeoutError, RateLimitError) as exc:
                last_exc = exc
                logger.warning(
                    "AI call attempt %d/%d failed (%s), retrying in %ds",
                    attempt, MAX_RETRIES, exc, backoff,
                )
                time.sleep(backoff)
                backoff *= 2
            except APIError as exc:
                last_exc = exc
                logger.error("AI API error: %s", exc)
                break

        raise RuntimeError(f"AI call failed after retries: {last_exc}")

    def classify(self, candidate: dict) -> dict | None:
        """
        Classify a single normalized candidate item.

        Returns a dict with editorial fields if accepted, or None if the
        item was rejected (not relevant, below confidence threshold,
        malformed AI response, or API failure).
        """
        try:
            raw_text = self._call_model(candidate)
        except Exception as exc:  # noqa: BLE001 - one failed item must not stop the run
            logger.error("Skipping candidate due to AI failure: %s", exc)
            return None

        try:
            result = _validate_ai_output(raw_text)
        except MalformedAIResponseError as exc:
            logger.warning("Rejecting candidate due to malformed AI response: %s", exc)
            return None

        if not result["relevant"]:
            logger.info("Rejected (not relevant): %s", candidate.get("title"))
            return None

        if result["confidence"] < self.confidence_threshold:
            logger.info(
                "Rejected (confidence %.2f below threshold %.2f): %s",
                result["confidence"], self.confidence_threshold, candidate.get("title"),
            )
            return None

        return result
