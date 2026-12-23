"""Runs conversations on the graph and turns graph activity into client events."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app.agent.graph import thread_config
from app.agent.nodes import NODE_LABELS
from app.api.dto import SessionSnapshot, SessionSummary, to_message, view_fields
from app.api.sessions import SessionStore

logger = logging.getLogger(__name__)

Event = tuple[str, dict[str, Any]]
TITLE_CHARS = 60


class SessionNotFound(Exception):
    pass


class SessionBusy(Exception):
    pass


class SessionEnded(Exception):
    pass


class AgentService:
    def __init__(self, graph: CompiledStateGraph, sessions: SessionStore) -> None:
        self._graph = graph
        self._sessions = sessions
        self._turns: dict[str, asyncio.Task[None]] = {}

    async def create_session(self) -> SessionSnapshot:
        session_id = str(uuid.uuid4())
        await self._sessions.create(session_id)
        # Runs greet, then pauses at the first interrupt.
        await self._graph.ainvoke({"messages": []}, thread_config(session_id))
        return await self.snapshot(session_id)

    async def recent_sessions(self, limit: int = 20) -> list[SessionSummary]:
        return await self._sessions.recent(limit)

    async def snapshot(self, session_id: str) -> SessionSnapshot:
        if not await self._sessions.exists(session_id):
            raise SessionNotFound(session_id)
        state = await self._graph.aget_state(thread_config(session_id))
        if not state.values:
            raise SessionNotFound(session_id)
        if self._is_running(session_id):
            status = "running"
        elif state.values.get("status") == "ended" and not state.next:
            status = "ended"
        else:
            status = "awaiting_user"
        return SessionSnapshot(
            id=session_id,
            status=status,
            messages=[to_message(m) for m in state.values.get("messages", [])],
            **view_fields(state.values),
        )

    def _is_running(self, session_id: str) -> bool:
        task = self._turns.get(session_id)
        return task is not None and not task.done()

    async def begin_turn(self, session_id: str, text: str) -> AsyncIterator[Event]:
        """Validate, start the turn, and return its event stream.

        Raises before any event is produced, so the HTTP layer can still answer
        with a proper status code. The turn itself runs in a background task:
        a client that disconnects mid-turn does not cancel it, and finds the
        finished turn in the next snapshot.
        """
        snapshot = await self.snapshot(session_id)
        if snapshot.status == "ended":
            raise SessionEnded(session_id)
        # Checked after the last await: nothing can start a turn for this session
        # between this line and the task registration below.
        if self._is_running(session_id):
            raise SessionBusy(session_id)

        queue: asyncio.Queue[Event | None] = asyncio.Queue()
        task = asyncio.create_task(self._run_turn(session_id, text, queue))
        self._turns[session_id] = task
        task.add_done_callback(lambda done: self._forget(session_id, done))

        async def events() -> AsyncIterator[Event]:
            while (event := await queue.get()) is not None:
                yield event

        return events()

    def _forget(self, session_id: str, task: asyncio.Task[None]) -> None:
        if self._turns.get(session_id) is task:
            del self._turns[session_id]

    async def _run_turn(
        self, session_id: str, text: str, queue: asyncio.Queue[Event | None]
    ) -> None:
        config = thread_config(session_id)
        try:
            state = await self._graph.aget_state(config)
            if state.interrupts:
                payload: Any = Command(resume=text)
            else:
                # The previous turn died mid-run (for example the process was
                # killed). Record the new message as if wait_for_user had just
                # produced it and continue from there.
                await self._graph.aupdate_state(
                    config,
                    {"messages": [HumanMessage(content=text, id=str(uuid.uuid4()))]},
                    as_node="wait_for_user",
                )
                payload = None

            async for mode, chunk in self._graph.astream(
                payload, config, stream_mode=["updates", "custom"]
            ):
                for event in _translate(mode, chunk):
                    queue.put_nowait(event)

            await self._sessions.touch(session_id, title=text.strip()[:TITLE_CHARS])
            # Drop our own bookkeeping first so the snapshot reports the settled status.
            self._turns.pop(session_id, None)
            final = await self.snapshot(session_id)
            if final.status == "ended":
                await self._sessions.touch(session_id, status="ended")
            queue.put_nowait(("done", final.model_dump(mode="json")))
        except Exception:
            logger.exception("turn failed for session %s", session_id)
            queue.put_nowait(
                ("error", {"message": "Something went wrong while handling that message."})
            )
        finally:
            queue.put_nowait(None)


def _translate(mode: str, chunk: dict[str, Any]) -> list[Event]:
    """Map one LangGraph stream chunk to zero or more client events."""
    if mode == "custom":
        if chunk.get("type") == "step":
            node = chunk["node"]
            return [
                (
                    "step",
                    {"node": node, "label": NODE_LABELS.get(node, node), "detail": chunk["detail"]},
                )
            ]
        if chunk.get("type") == "notice":
            return [("notice", {"text": chunk["text"]})]
        return []

    events: list[Event] = []
    for node, update in chunk.items():
        if node.startswith("__") or not isinstance(update, dict):
            continue  # __interrupt__ marks the pause; the final snapshot reports it
        for message in update.get("messages", []):
            events.append(("message", to_message(message).model_dump(mode="json")))
        if view := view_fields(update):
            events.append(("state", view))
        events.append(("step_done", {"node": node}))
    return events
