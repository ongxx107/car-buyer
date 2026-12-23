import os
from collections.abc import AsyncIterator
from datetime import date

import psycopg
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.graph import build_graph, thread_config
from app.agent.nodes import AgentDeps
from app.agent.offline import OfflineBrain
from app.db import create_pool, run_migrations
from app.listings.models import Facets, Listing
from app.research import Researcher
from app.seed.generator import generate_listings, reseed
from tests.fakes import FakeSource, facets_of

TODAY = date(2026, 12, 23)


@pytest.fixture(scope="session")
def listings() -> list[Listing]:
    return generate_listings(400)


@pytest.fixture(scope="session")
def facets(listings: list[Listing]) -> Facets:
    return facets_of(listings)


@pytest.fixture
def source(listings: list[Listing]) -> FakeSource:
    return FakeSource(listings)


@pytest.fixture
def make_graph(source: FakeSource):
    """Build a graph around the offline brain unless a test supplies its own parts."""

    def factory(*, brain=None, fallback=None, researcher=None, src=None, checkpointer=None):
        src = src or source
        deps = AgentDeps(
            brain=brain or OfflineBrain(src.facets),
            source=src,
            researcher=researcher or Researcher(None),
            fallback=fallback,
        )
        return build_graph(deps, checkpointer or InMemorySaver())

    return factory


class Conversation:
    """Drives a graph the way the API does: start once, then resume per message."""

    def __init__(self, graph, session_id: str = "test-session") -> None:
        self.graph = graph
        self.config = thread_config(session_id)
        self.events: list[tuple[str, dict]] = []

    async def _run(self, payload) -> None:
        async for mode, chunk in self.graph.astream(
            payload, self.config, stream_mode=["updates", "custom"]
        ):
            self.events.append((mode, chunk))

    async def start(self) -> "Conversation":
        await self._run({"messages": []})
        return self

    async def say(self, text: str) -> dict:
        from langgraph.types import Command

        self.events.clear()
        await self._run(Command(resume=text))
        return await self.state()

    async def state(self) -> dict:
        return (await self.graph.aget_state(self.config)).values

    async def snapshot(self):
        return await self.graph.aget_state(self.config)

    def custom_events(self, kind: str) -> list[dict]:
        return [chunk for mode, chunk in self.events if mode == "custom" and chunk["type"] == kind]

    def nodes_run(self) -> list[str]:
        return [
            name
            for mode, chunk in self.events
            if mode == "updates"
            for name in chunk
            if not name.startswith("__")
        ]


@pytest.fixture
def conversation(make_graph):
    async def start(**kwargs) -> Conversation:
        return await Conversation(make_graph(**kwargs)).start()

    return start


# ------------------------------------------------------------------ database

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


async def _ensure_database(url: str) -> None:
    base, _, name = url.rpartition("/")
    async with await psycopg.AsyncConnection.connect(f"{base}/postgres", autocommit=True) as conn:
        exists = await (
            await conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
        ).fetchone()
        if not exists:
            await conn.execute(f'CREATE DATABASE "{name}"')


@pytest.fixture(scope="session")
async def db_pool() -> AsyncIterator:
    """A migrated, seeded test database. Tests using it are skipped without a server."""
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    await _ensure_database(TEST_DATABASE_URL)
    pool = create_pool(TEST_DATABASE_URL, max_size=4)
    await pool.open()
    await run_migrations(pool)
    await reseed(pool, 400)
    yield pool
    await pool.close()
