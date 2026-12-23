"""Contract tests for the Claude brain.

The real SDK runs against a mocked HTTP transport, so these check the exact request
this code sends and how each kind of API response is handled — without network access
or credentials.
"""

import json

import anthropic
import httpx2
import pytest

from app.agent.brain import BrainError
from app.agent.claude import FALLBACK_BETA, ClaudeBrain, Usage
from app.agent.schemas import TurnContext, TurnDecision

DECISION = {"action": "search", "needs": ["SUV"], "listing_number": None, "reply": "On it."}


def message(text: str, stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10},
    }


class FakeAPI:
    """Serves queued responses and records the requests it receives."""

    def __init__(self, *responses: httpx2.Response) -> None:
        self.responses = list(responses)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.responses.pop(0)

    def brain(self, **options) -> ClaudeBrain:
        client = anthropic.AsyncAnthropic(
            api_key="test-key",
            max_retries=0,
            http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(self)),
        )
        return ClaudeBrain(client, model="claude-opus-5-6", **options)


def ok(payload: dict) -> httpx2.Response:
    return httpx2.Response(200, json=message(json.dumps(payload)))


CTX = TurnContext(transcript=[], user_messages=["an SUV please"], needs=[])


async def test_request_uses_structured_outputs_effort_and_refusal_fallback():
    api = FakeAPI(ok(DECISION))
    decision = await api.brain(effort="low").decide(CTX)

    assert decision == TurnDecision(**DECISION)
    request = api.requests[0]
    body = json.loads(request.content)
    assert request.url.path == "/v1/messages"
    assert FALLBACK_BETA in request.headers["anthropic-beta"]
    assert body["model"] == "claude-opus-5-6"
    assert body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"
    schema = body["output_config"]["format"]["schema"]
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert set(schema["required"]) == {"action", "needs", "listing_number", "reply"}
    # Parameters that current Claude models reject must never be sent.
    assert not {"temperature", "top_p", "top_k", "thinking", "tool_choice"} & body.keys()


async def test_buyer_text_goes_in_the_user_turn_not_the_system_prompt():
    api = FakeAPI(ok(DECISION))
    await api.brain().decide(CTX)

    body = json.loads(api.requests[0].content)
    assert "an SUV please" not in json.dumps(body["system"])
    assert [m["role"] for m in body["messages"]] == ["user"]


async def test_fallbacks_can_be_switched_off():
    api = FakeAPI(ok(DECISION))
    await api.brain(fallbacks=False).decide(CTX)

    request = api.requests[0]
    assert "fallbacks" not in json.loads(request.content)
    assert FALLBACK_BETA not in request.headers.get("anthropic-beta", "")


@pytest.mark.parametrize(
    "first",
    [
        httpx2.Response(200, json=message("", "schema_enforcement_failed")),
        httpx2.Response(200, json=message('{"action": "sear', "max_tokens")),
        httpx2.Response(200, json=message('{"action": "fly_away"}')),
    ],
    ids=["schema_enforcement_failed", "cut_off", "wrong_shape"],
)
async def test_unusable_reply_is_discarded_and_the_request_resent(first):
    api = FakeAPI(first, ok(DECISION))
    decision = await api.brain().decide(CTX)

    assert decision.action == "search"
    assert len(api.requests) == 2


async def test_token_usage_is_added_up_including_discarded_replies():
    rejected = httpx2.Response(200, json=message("", "schema_enforcement_failed"))
    api = FakeAPI(rejected, ok(DECISION))
    brain = api.brain()
    await brain.decide(CTX)

    assert brain.usage == Usage(requests=2, input_tokens=20, output_tokens=20)


async def test_gives_up_after_two_unusable_replies():
    bad = httpx2.Response(200, json=message("", "schema_enforcement_failed"))
    api = FakeAPI(bad, bad)

    with pytest.raises(BrainError, match="schema_enforcement_failed"):
        await api.brain().decide(CTX)


async def test_refusal_is_not_retried():
    api = FakeAPI(httpx2.Response(200, json=message("", "refusal")))

    with pytest.raises(BrainError, match="declined"):
        await api.brain().decide(CTX)
    assert len(api.requests) == 1


@pytest.mark.parametrize(
    ("status", "reason"),
    [(401, "credentials were rejected"), (429, "rate limit"), (529, "HTTP 529")],
)
async def test_api_errors_become_brain_errors(status, reason):
    error = {"type": "error", "error": {"type": "api_error", "message": "nope"}}
    api = FakeAPI(httpx2.Response(status, json=error))

    with pytest.raises(BrainError, match=reason):
        await api.brain().decide(CTX)


@pytest.mark.parametrize(
    ("status", "reason"),
    [(401, "credentials were rejected"), (404, "was not found")],
)
async def test_startup_check_reports_why_claude_is_unusable(status, reason):
    error = {"type": "error", "error": {"type": "api_error", "message": "nope"}}
    api = FakeAPI(httpx2.Response(status, json=error))

    with pytest.raises(BrainError, match=reason):
        await api.brain().check()
    assert api.requests[0].url.path == "/v1/models/claude-opus-5-6"
