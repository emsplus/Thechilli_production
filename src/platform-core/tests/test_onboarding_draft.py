"""Onboarding-by-prompt draft logic (no database, no real AI: a fake model answers)."""
import os

import pytest

os.environ.setdefault("ENV", "development")

from fastapi import HTTPException

from app.services import onboarding_draft
from app.services.ai_draft import AiError

PLANS = {"pro": "Pro", "starter": "Starter"}


class Fake:
    def __init__(self, out):
        self.out, self.text = out, None

    def complete(self, instruction, schema):
        self.text = instruction
        if isinstance(self.out, Exception):
            raise self.out
        return self.out


GOOD = {"business_name": "Roll Express", "contact_name": "Rahul Sharma", "email": "rahul@rollexpress.in", "phone": "+91 98765 43210",
        "plan_code": "pro", "city": "Jaipur", "outlets": [{"name": "MI Road", "city": "Jaipur"}, {"name": " "}, "junk"]}


def test_a_clean_application_is_returned_with_plan_phone_and_outlets():
    f = Fake(GOOD)
    out = onboarding_draft.draft(f, "Roll Express Jaipur Pro plan owner Rahul 9876543210", PLANS)
    a = out["application"]
    assert (a["business_name"], a["phone"], a["plan_code"]) == ("Roll Express", "9876543210", "pro")
    assert a["outlets"] == [{"name": "MI Road", "city": "Jaipur"}] and a["business_types"] == ["restaurant"]
    assert out["missing"] == [] and out["warnings"] == []
    assert "Roll Express Jaipur" in f.text and "pro | Pro" in f.text


def test_bad_values_are_dropped_with_a_warning_never_passed_on():
    out = onboarding_draft.draft(Fake({**GOOD, "email": "not-an-email", "plan_code": "gold", "gstin": "12ABC", "phone": "12345"}), "some business text here", PLANS)
    a = out["application"]
    assert a["email"] is None and a["plan_code"] is None and a["gstin"] is None and a["phone"] is None
    assert "email" in out["missing"] and len(out["warnings"]) == 3


def test_a_too_short_prompt_and_an_empty_answer_are_422():
    with pytest.raises(HTTPException) as e:
        onboarding_draft.draft(Fake(GOOD), "hi", PLANS)
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        onboarding_draft.draft(Fake({}), "nothing useful in this text", PLANS)
    assert e.value.status_code == 422


def test_a_model_failure_becomes_the_services_http_error():
    with pytest.raises(HTTPException) as e:
        onboarding_draft.draft(Fake(AiError(503, "ai_busy", "AI is busy")), "Roll Express Jaipur", PLANS)
    assert e.value.status_code == 503
