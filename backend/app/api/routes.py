import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.dto import Meta, NewMessage, SessionSnapshot, SessionSummary
from app.api.service import AgentService, Event, SessionBusy, SessionEnded, SessionNotFound
from app.listings.models import Listing
from app.listings.repository import ListingSource

router = APIRouter(prefix="/api")


def get_service(request: Request) -> AgentService:
    return request.app.state.container.service


def get_source(request: Request) -> ListingSource:
    return request.app.state.container.source


Service = Annotated[AgentService, Depends(get_service)]
Source = Annotated[ListingSource, Depends(get_source)]


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/meta")
async def meta(request: Request) -> Meta:
    return request.app.state.container.meta


@router.post("/sessions", status_code=201)
async def create_session(service: Service) -> SessionSnapshot:
    return await service.create_session()


@router.get("/sessions")
async def list_sessions(service: Service, limit: int = 20) -> list[SessionSummary]:
    return await service.recent_sessions(max(1, min(limit, 50)))


@router.get("/sessions/{session_id}")
async def get_session(session_id: UUID, service: Service) -> SessionSnapshot:
    try:
        return await service.snapshot(str(session_id))
    except SessionNotFound:
        raise HTTPException(404, "Session not found") from None


@router.post("/sessions/{session_id}/messages")
async def post_message(session_id: UUID, body: NewMessage, service: Service) -> StreamingResponse:
    """Send a message; the reply is a Server-Sent Events stream of the agent's progress."""
    try:
        events = await service.begin_turn(str(session_id), body.text)
    except SessionNotFound:
        raise HTTPException(404, "Session not found") from None
    except SessionBusy:
        raise HTTPException(409, "The assistant is still working on the previous message") from None
    except SessionEnded:
        raise HTTPException(409, "This conversation has ended") from None
    return StreamingResponse(
        _sse(events),
        media_type="text/event-stream",
        # Tell proxies not to buffer, so events arrive as they happen.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/listings/{listing_id}")
async def get_listing(listing_id: str, source: Source) -> Listing:
    listing = await source.get(listing_id)
    if listing is None:
        raise HTTPException(404, "Listing not found")
    return listing


async def _sse(events: AsyncIterator[Event]) -> AsyncIterator[str]:
    async for name, data in events:
        yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
