"""Tests for ask_groq's free-tier fallback. A fake Groq client is used, so no quota is spent
(like jest.mock("groq-sdk") in Node)."""

import httpx
from groq import RateLimitError

from app.services import llm_service


# ---------------------------------------------------------------------------
# make_rate_limit_error  (helper)
# How it works: builds the same RateLimitError the Groq SDK raises on HTTP 429,
# with the message text that says which limit was hit.
# ---------------------------------------------------------------------------
def make_rate_limit_error(message):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    return RateLimitError(message, response=httpx.Response(429, request=request), body=None)


DAILY_LIMIT = make_rate_limit_error("Rate limit reached ... on requests per day (RPD): Limit 100, Used 100")
MINUTE_LIMIT = make_rate_limit_error("Rate limit reached ... on tokens per minute (TPM): Limit 8000")


# ---------------------------------------------------------------------------
# FakeClient  (stands in for the Groq client)
# How it works:
#   1. `errors` maps a model name to the error that model should raise.
#   2. Every call is recorded in `calls` as (model, retries_on), so tests can
#      check which model was used and whether retries were turned off.
#   3. Mimics the SDK shape client.chat.completions.create(...) and with_options().
# ---------------------------------------------------------------------------
class FakeClient:
    def __init__(self, errors, calls, retries_on=True):
        self.errors = errors
        self.calls = calls
        self.retries_on = retries_on
        self.chat = self
        self.completions = self

    def with_options(self, max_retries):
        return FakeClient(self.errors, self.calls, retries_on=max_retries > 0)

    def create(self, model, **options):
        self.calls.append((model, self.retries_on))
        error = self.errors.get(model)
        if error is not None:
            raise error
        return f"answer from {model}"


# ---------------------------------------------------------------------------
# use_fake_client  (helper)
# How it works: swaps llm_service.get_client for one returning a FakeClient
# (monkeypatch undoes it after the test) and returns the list of calls.
# ---------------------------------------------------------------------------
def use_fake_client(monkeypatch, errors):
    calls = []
    monkeypatch.setattr(llm_service, "get_client", lambda: FakeClient(errors, calls))
    monkeypatch.setattr(llm_service, "GROQ_FALLBACK_MODEL", "small-model")
    return calls


def test_uses_main_model_when_it_works(monkeypatch):
    calls = use_fake_client(monkeypatch, errors={})
    assert llm_service.ask_groq("big-model", messages=[]) == "answer from big-model"
    assert calls == [("big-model", False)]  # One quick call, no retries needed


def test_daily_limit_switches_to_fallback_model(monkeypatch):
    calls = use_fake_client(monkeypatch, errors={"big-model": DAILY_LIMIT})
    assert llm_service.ask_groq("big-model", messages=[]) == "answer from small-model"
    # First try had retries OFF (fails fast), then the fallback with normal retries
    assert calls == [("big-model", False), ("small-model", True)]


def test_minute_limit_retries_same_model(monkeypatch):
    errors = {"big-model": MINUTE_LIMIT}
    calls = use_fake_client(monkeypatch, errors)
    try:
        llm_service.ask_groq("big-model", messages=[])
    except RateLimitError:
        pass  # The fake keeps failing; we only care which model was retried
    assert calls == [("big-model", False), ("big-model", True)]  # Waits on the SAME model, no switch


def test_fallback_model_out_of_quota_raises(monkeypatch):
    calls = use_fake_client(monkeypatch, errors={"big-model": DAILY_LIMIT, "small-model": DAILY_LIMIT})
    try:
        llm_service.ask_groq("big-model", messages=[])
        assert False, "expected RateLimitError"
    except RateLimitError:
        pass  # The controller turns this into a 502
    assert [model for model, _ in calls] == ["big-model", "small-model"]



# ---------- generate_json asks again when the reply doesn't match the JSON shape ----------
# (and it always tells the model every key it must write)

from types import SimpleNamespace  # A quick object with attributes, like a plain JS object

from groq import BadRequestError
from pydantic import BaseModel


class TinyShape(BaseModel):
    title: str


def make_bad_json_error():
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    message = "Generated JSON does not match the expected schema ... 'code': 'json_validate_failed'"
    return BadRequestError(message, response=httpx.Response(400, request=request), body=None)


# ---------------------------------------------------------------------------
# use_fake_replies  (helper)
# How it works: swaps ask_groq for a fake that hands out the given replies in
# order (an Exception is raised instead of returned), and counts the calls.
# ---------------------------------------------------------------------------
def use_fake_replies(monkeypatch, replies):
    calls = []

    def fake_ask_groq(model, **options):
        reply = replies[len(calls)]
        calls.append(model)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])

    monkeypatch.setattr(llm_service, "ask_groq", fake_ask_groq)
    return calls


def test_bad_json_is_retried(monkeypatch):
    calls = use_fake_replies(monkeypatch, [make_bad_json_error(), '{"title": "Second try"}'])
    result = llm_service.generate_json("instructions", "prompt", TinyShape, temperature=0, max_tokens=100)
    assert result.title == "Second try"
    assert len(calls) == 2


def test_reply_missing_fields_is_retried(monkeypatch):
    calls = use_fake_replies(monkeypatch, ['{"wrong": 1}', '{"title": "Fixed"}'])
    assert llm_service.generate_json("i", "p", TinyShape, temperature=0, max_tokens=100).title == "Fixed"
    assert len(calls) == 2


def test_bad_json_every_time_gives_up(monkeypatch):
    calls = use_fake_replies(monkeypatch, [make_bad_json_error()] * llm_service.MAX_JSON_ATTEMPTS)
    try:
        llm_service.generate_json("i", "p", TinyShape, temperature=0, max_tokens=100)
        assert False, "expected BadRequestError"
    except BadRequestError:
        pass  # The controller turns this into a 502
    assert len(calls) == llm_service.MAX_JSON_ATTEMPTS  # A fixed number of tries, never an endless loop


def test_instructions_list_every_required_key(monkeypatch):
    seen = []

    def fake_ask_groq(model, **options):
        seen.append(options["messages"][0]["content"])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"title": "x"}'))])

    monkeypatch.setattr(llm_service, "ask_groq", fake_ask_groq)
    llm_service.generate_json("Base rules.", "p", TinyShape, temperature=0, max_tokens=100)
    assert seen[0].startswith("Base rules.")
    assert "ALL of these keys, in this order: title." in seen[0]


# ---------- ai_failure turns AI errors into friendly HTTP errors ----------

from app.controllers.brief_controller import ai_failure


def test_daily_quota_becomes_429():
    error = make_rate_limit_error("Rate limit reached on requests per day (RPD)")
    http_error = ai_failure(error, "test", "AI scoping failed, please try again")
    assert http_error.status_code == 429
    assert "quota" in http_error.detail


def test_other_ai_errors_become_502():
    http_error = ai_failure(make_bad_json_error(), "test", "AI scoping failed, please try again")
    assert http_error.status_code == 502
    assert http_error.detail == "AI scoping failed, please try again"
