"""Application factory: wires the database, the agent graph and the HTTP routes."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from anthropic import AsyncAnthropic
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph

from app.agent.brain import Brain, BrainError
from app.agent.claude import ClaudeBrain
from app.agent.graph import build_graph
from app.agent.nodes import NODE_LABELS, AgentDeps
from app.agent.offline import OfflineBrain
from app.api.dto import BrainInfo, Meta, WorkflowNode
from app.api.routes import router
from app.api.service import AgentService
from app.api.sessions import PostgresSessionStore
from app.config import Settings, get_settings
from app.db import create_pool, run_migrations
from app.listings.repository import ListingSource, PostgresInventory
from app.research import KeylessWebSearch, PostgresResearchCache, Researcher
from app.seed.generator import seed_if_empty

logger = logging.getLogger(__name__)


@dataclass
class Container:
    """Everything a request handler needs. Tests build one from fakes."""

    service: AgentService
    source: ListingSource
    meta: Meta


async def choose_brain(
    settings: Settings, offline: OfflineBrain
) -> tuple[Brain, Brain | None, BrainInfo]:
    """Pick the brain for this process: (primary, fallback, description)."""
    if settings.agent_brain == "offline":
        return offline, None, BrainInfo(mode="offline", note="Offline mode is selected.")

    claude = ClaudeBrain(
        AsyncAnthropic(timeout=60.0, max_retries=1),
        model=settings.anthropic_model,
        effort=settings.anthropic_effort,
        fallbacks=settings.anthropic_fallbacks,
    )
    try:
        await claude.check()
    except BrainError as exc:
        if settings.agent_brain == "claude":
            raise RuntimeError(f"AGENT_BRAIN=claude, but {exc.reason}") from exc
        logger.warning("Claude is unavailable (%s); running on the offline rules", exc.reason)
        note = f"Claude is not available ({exc.reason}), so the built-in rules are answering."
        return offline, None, BrainInfo(mode="offline", note=note)
    return claude, offline, BrainInfo(mode="claude", model=settings.anthropic_model)


async def describe_app(
    graph: CompiledStateGraph, source: ListingSource, brain: BrainInfo, web_search: bool
) -> Meta:
    facets = await source.facets()
    return Meta(
        brain=brain,
        web_search=web_search,
        inventory_size=facets.total,
        makes=len(facets.makes),
        workflow=[WorkflowNode(id=node, label=label) for node, label in NODE_LABELS.items()],
        mermaid=graph.get_graph().draw_mermaid(),
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    # HTTP client libraries log every request at INFO; that drowns out the agent's own lines.
    for noisy in ("httpx2", "primp"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    pool = create_pool(settings.database_url)
    await pool.open(wait=True, timeout=30)
    try:
        await run_migrations(pool)
        if settings.auto_seed and (seeded := await seed_if_empty(pool, settings.seed_size)):
            logger.info("seeded the inventory with %d listings", seeded)

        # Conversation state is checkpointed in the same database as the inventory.
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()

        source = PostgresInventory(pool)
        brain, fallback, brain_info = await choose_brain(settings, OfflineBrain(source.facets))
        researcher = Researcher(
            KeylessWebSearch(settings.search_engines) if settings.web_search else None,
            PostgresResearchCache(pool),
        )
        graph = build_graph(AgentDeps(brain, source, researcher, fallback), checkpointer)

        app.state.container = Container(
            service=AgentService(graph, PostgresSessionStore(pool)),
            source=source,
            meta=await describe_app(graph, source, brain_info, researcher.enabled),
        )
        logger.info("agent ready: brain=%s model=%s", brain_info.mode, brain_info.model)
        yield
    finally:
        await pool.close()


def create_app(container: Container | None = None) -> FastAPI:
    """Build the app. Passing a container skips the database-backed startup."""
    app = FastAPI(
        title="Car Buyer Agent",
        version="0.1.0",
        lifespan=None if container else lifespan,
    )
    if container:
        app.state.container = container
    app.include_router(router)
    return app


app = create_app()
