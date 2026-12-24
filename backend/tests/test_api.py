"""HTTP behaviour, with the graph running on fakes (no database, no model)."""

import asyncio
import json
import uuid

import httpx
import pytest

from app.agent.schemas import TurnDecision
from app.api.dto import BrainInfo
from app.api.service import AgentService
from app.listings.filters import SearchFilters
from app.main import Container, create_app, describe_app
from tests.fakes import FakeSource, MemorySessionStore, ScriptedBrain


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for frame in body.strip().split("\n\n"):
        name, data = frame.split("\n", 1)
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


async def build_client(graph, source):
    service = AgentService(graph, MemorySessionStore())
    meta = await describe_app(graph, source, BrainInfo(mode="offline"), False)
    app = create_app(Container(service=service, source=source, meta=meta))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, service


@pytest.fixture
async def api(make_graph, source):
    client, service = await build_client(make_graph(), source)
    async with client:
        yield client, service


async def send(client: httpx.AsyncClient, session_id: str, text: str) -> list[tuple[str, dict]]:
    response = await client.post(f"/api/sessions/{session_id}/messages", json={"text": text})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return parse_sse(response.text)


async def test_new_session_greets_and_waits(api):
    client, _ = api
    response = await client.post("/api/sessions")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "awaiting_user"
    assert [m["role"] for m in body["messages"]] == ["assistant"]
    assert body["needs"] == [] and body["filters"] == []


async def test_a_turn_streams_progress_then_the_final_snapshot(api):
    client, _ = api
    session_id = (await client.post("/api/sessions")).json()["id"]

    events = await send(client, session_id, "automatic SUV under 30k")
    names = [name for name, _ in events]

    steps = [data["node"] for name, data in events if name == "step"]
    assert steps == ["understand", "build_filters", "search_inventory", "rank_listings"]
    assert all(data["label"] for name, data in events if name == "step")

    messages = [data for name, data in events if name == "message"]
    assert [m["role"] for m in messages] == ["user", "assistant", "assistant"]
    assert messages[-1]["kind"] == "listings"
    assert 1 <= len(messages[-1]["payload"]["items"]) <= 5

    chips = next(data["filters"] for name, data in events if name == "state" and "filters" in data)
    assert {"key": "price_max_eur", "label": "up to €30,000"} in chips

    assert names[-1] == "done"
    final = events[-1][1]
    assert final["status"] == "awaiting_user"
    assert final["total_matches"] > 0
    assert final == (await client.get(f"/api/sessions/{session_id}")).json()


async def test_ended_conversation_rejects_further_messages(api):
    client, service = api
    session_id = (await client.post("/api/sessions")).json()["id"]

    events = await send(client, session_id, "bye")
    assert events[-1][1]["status"] == "ended"

    response = await client.post(f"/api/sessions/{session_id}/messages", json={"text": "hello?"})
    assert response.status_code == 409
    assert service._sessions.rows[session_id]["status"] == "ended"


@pytest.mark.parametrize(
    ("path", "payload", "status"),
    [
        (f"/api/sessions/{uuid.uuid4()}/messages", {"text": "hi"}, 404),
        ("/api/sessions/not-a-uuid/messages", {"text": "hi"}, 422),
        ("/api/sessions/{id}/messages", {"text": ""}, 422),
        ("/api/sessions/{id}/messages", {"text": " \n\t "}, 422),
        ("/api/sessions/{id}/messages", {"text": "x" * 2001}, 422),
    ],
)
async def test_bad_requests_are_rejected_before_any_stream_starts(api, path, payload, status):
    client, _ = api
    session_id = (await client.post("/api/sessions")).json()["id"]
    response = await client.post(path.replace("{id}", session_id), json=payload)
    assert response.status_code == status


async def test_a_blank_message_leaves_no_trace_in_the_conversation(api):
    client, service = api
    session_id = (await client.post("/api/sessions")).json()["id"]

    response = await client.post(f"/api/sessions/{session_id}/messages", json={"text": "   "})

    assert response.status_code == 422
    # A title is set once, so a blank one would stay in the history for good.
    assert service._sessions.rows[session_id]["title"] is None
    snapshot = (await client.get(f"/api/sessions/{session_id}")).json()
    assert [m["role"] for m in snapshot["messages"]] == ["assistant"]


async def test_whitespace_around_a_message_is_not_part_of_it(api):
    client, service = api
    session_id = (await client.post("/api/sessions")).json()["id"]

    events = await send(client, session_id, " \n automatic SUV under 30k\t ")

    name, message = events[0]
    assert (name, message["role"]) == ("message", "user")
    assert message["text"] == "automatic SUV under 30k"
    assert service._sessions.rows[session_id]["title"] == "automatic SUV under 30k"
    # The limit counts what is left: 2,000 characters plus padding is still a message.
    padded = await client.post(
        f"/api/sessions/{session_id}/messages", json={"text": "  " + "x" * 2000 + "  "}
    )
    assert padded.status_code == 200


async def test_unknown_session_and_listing_are_404(api, listings):
    client, _ = api
    assert (await client.get(f"/api/sessions/{uuid.uuid4()}")).status_code == 404
    assert (await client.get("/api/listings/inv-99999")).status_code == 404
    assert (await client.get(f"/api/listings/{listings[0].id}")).json()["id"] == listings[0].id


async def test_meta_describes_the_workflow(api):
    client, _ = api
    meta = (await client.get("/api/meta")).json()

    assert meta["brain"] == {"mode": "offline", "model": None, "note": None}
    assert meta["inventory_size"] == 400
    assert "wait_for_user" in [node["id"] for node in meta["workflow"]]
    assert "relax_filters" in meta["mermaid"]


class GatedBrain(ScriptedBrain):
    """A brain whose first decision blocks until the test releases it."""

    def __init__(self) -> None:
        super().__init__(
            decisions=[
                TurnDecision(action="ask_user", needs=[], listing_number=None, reply="Go on.")
            ]
        )
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def decide(self, ctx):
        self.entered.set()
        await self.release.wait()
        return await super().decide(ctx)


async def test_second_message_while_a_turn_is_running_gets_409(make_graph, source):
    brain = GatedBrain()
    client, service = await build_client(make_graph(brain=brain), source)
    async with client:
        session_id = (await client.post("/api/sessions")).json()["id"]
        events = await service.begin_turn(session_id, "first")
        await brain.entered.wait()

        assert (await client.get(f"/api/sessions/{session_id}")).json()["status"] == "running"
        response = await client.post(f"/api/sessions/{session_id}/messages", json={"text": "2nd"})
        assert response.status_code == 409

        brain.release.set()
        names = [name async for name, _ in events]
        assert names[-1] == "done"


async def test_turn_finishes_even_if_the_client_stops_listening(make_graph, source):
    brain = GatedBrain()
    client, service = await build_client(make_graph(brain=brain), source)
    async with client:
        session_id = (await client.post("/api/sessions")).json()["id"]
        await service.begin_turn(session_id, "hello")  # the event stream is never read
        await brain.entered.wait()
        task = service._turns[session_id]
        brain.release.set()
        await task

        snapshot = (await client.get(f"/api/sessions/{session_id}")).json()
        assert snapshot["status"] == "awaiting_user"
        assert snapshot["messages"][-1]["text"] == "Go on."


async def test_a_turn_that_crashed_midway_is_recovered_by_the_next_message(make_graph, listings):
    calls = {"n": 0}

    def flaky(filters: SearchFilters):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database went away")
        return listings[:4]

    source = FakeSource(listings, flaky)
    client, _ = await build_client(make_graph(src=source), source)
    async with client:
        session_id = (await client.post("/api/sessions")).json()["id"]

        events = await send(client, session_id, "SUV under 30k")
        assert events[-1][0] == "error"
        assert "database" not in events[-1][1]["message"]  # internals are not leaked

        events = await send(client, session_id, "SUV under 30k please")
        assert events[-1][0] == "done"
        final = events[-1][1]
        assert final["messages"][-1]["kind"] == "listings"
        assert [m["text"] for m in final["messages"] if m["role"] == "user"] == [
            "SUV under 30k",
            "SUV under 30k please",
        ]
