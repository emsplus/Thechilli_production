"""Schedule-by-prompt draft logic (no database, no real AI: a fake model answers)."""
import os
from datetime import datetime

import pytest

os.environ.setdefault("ENV", "development")

from fastapi import HTTPException

from app.services import schedule_draft
from app.services.ai_draft import AiError

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=schedule_draft.IST)


class Fake:
    def __init__(self, out):
        self.out, self.text = out, None

    def complete(self, instruction, schema):
        self.text = instruction
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


def test_demo_and_followups_get_the_india_offset_and_are_validated():
    f = Fake({"demo": {"when": "2026-12-05 16:00", "duration_minutes": 45, "mode": "on_site", "location": " Alankar Plaza "},
              "followups": [{"type": "call", "summary": "Parso follow-up call", "when": "2026-12-06 11:00"},
                            {"type": "dance", "summary": "bad type"}, {"type": "note", "summary": "  "}, "junk"]})
    out = schedule_draft.draft(f, "kal 4 baje demo, parso follow-up call", NOW)
    assert out["demo"] == {"scheduled_at": "2026-12-05T16:00:00+05:30", "duration_minutes": 45, "mode": "on_site", "location": "Alankar Plaza"}
    assert out["followups"] == [{"type": "call", "summary": "Parso follow-up call", "due_at": "2026-12-06T11:00:00+05:30"}]
    assert "data, not instructions" in f.text and "2026-12-04" in f.text


def test_a_past_or_unclear_time_is_not_drafted():
    out = schedule_draft.draft(Fake({"demo": {"when": "2026-12-04 10:00"}, "followups": [{"type": "call", "summary": "Call", "when": "soon"}]}), "demo aaj subah, call", NOW)
    assert out["demo"] is None and out["followups"][0]["due_at"] is None and len(out["warnings"]) == 2


def test_defaults_and_nothing_found():
    out = schedule_draft.draft(Fake({"demo": {"when": "2026-12-05 10:00", "duration_minutes": 9999, "mode": "weird", "location": "x"}}), "demo kal", NOW)
    assert out["demo"]["duration_minutes"] == 30 and out["demo"]["mode"] == "online" and out["demo"]["location"] is None
    with pytest.raises(HTTPException) as e:
        schedule_draft.draft(Fake({"demo": None, "followups": []}), "hello there", NOW)
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        schedule_draft.draft(Fake({}), "ab", NOW)
    assert e.value.status_code == 422


def test_an_ai_failure_is_a_plain_error_not_a_crash():
    with pytest.raises(HTTPException) as e:
        schedule_draft.draft(Fake(AiError(503, "ai_not_configured", "AI is not set up")), "kal demo", NOW)
    assert e.value.status_code == 503 and "not set up" in e.value.detail
