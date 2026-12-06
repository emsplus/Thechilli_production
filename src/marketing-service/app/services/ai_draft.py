"""Minimal AI "draft" helper (same file in platform-core and marketing-service). The model only DRAFTS a structured proposal that a
person reviews and approves in the UI; nothing here writes data. Provider: Gemini, with the same variables as pos-service
(GEMINI_API_KEY, GEMINI_MODEL). The prompt is data: callers wrap it in an instruction that says so, and every field of the reply is
validated by the caller before it is shown."""
import json
import logging
from typing import Protocol

import httpx

from app.core.config import settings

log = logging.getLogger("app.ai_draft")
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class AiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class DraftModel(Protocol):
    def complete(self, instruction: str, schema: dict) -> dict: ...


class GeminiDraftModel:
    def complete(self, instruction: str, schema: dict) -> dict:
        if not settings.gemini_api_key or not settings.gemini_model.strip():
            raise AiError(503, "ai_not_configured", "AI is not set up on this server yet. Ask the platform team to add the AI key.")
        body = {"contents": [{"role": "user", "parts": [{"text": instruction}]}],
                "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0}}
        try:
            r = httpx.post(ENDPOINT.format(model=settings.gemini_model.strip()), json=body, headers={"x-goog-api-key": settings.gemini_api_key}, timeout=60)
            r.raise_for_status()
            out = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            log.warning("AI provider error: %s", type(e).__name__)  # only the type: the request holds business data
            raise AiError(502, "ai_unavailable", "The AI helper did not answer. Please try again.") from None
        if not isinstance(out, dict):
            raise AiError(502, "ai_unavailable", "The AI helper did not answer. Please try again.")
        return out


def get_draft_model() -> DraftModel:
    return GeminiDraftModel()
