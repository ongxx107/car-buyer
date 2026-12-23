"""Index of conversations. The conversation state itself lives in the checkpointer."""

from typing import Protocol

from psycopg_pool import AsyncConnectionPool

from app.api.dto import SessionSummary


class SessionStore(Protocol):
    async def create(self, session_id: str) -> None: ...
    async def exists(self, session_id: str) -> bool: ...
    async def touch(
        self, session_id: str, *, title: str | None = None, status: str | None = None
    ) -> None: ...
    async def recent(self, limit: int) -> list[SessionSummary]: ...


class PostgresSessionStore:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def create(self, session_id: str) -> None:
        async with self._pool.connection() as conn:
            await conn.execute("INSERT INTO sessions (id) VALUES (%s)", (session_id,))

    async def exists(self, session_id: str) -> bool:
        async with self._pool.connection() as conn:
            row = await (
                await conn.execute("SELECT 1 FROM sessions WHERE id = %s", (session_id,))
            ).fetchone()
        return row is not None

    async def touch(
        self, session_id: str, *, title: str | None = None, status: str | None = None
    ) -> None:
        # The title is set once, from the buyer's first message.
        async with self._pool.connection() as conn:
            await conn.execute(
                "UPDATE sessions SET updated_at = now(),"
                " title = coalesce(title, %(title)s),"
                " status = coalesce(%(status)s, status)"
                " WHERE id = %(id)s",
                {"id": session_id, "title": title, "status": status},
            )

    async def recent(self, limit: int) -> list[SessionSummary]:
        async with self._pool.connection() as conn:
            rows = await (
                await conn.execute(
                    "SELECT id::text, title, status, updated_at FROM sessions "
                    "WHERE title IS NOT NULL ORDER BY updated_at DESC LIMIT %s",
                    (limit,),
                )
            ).fetchall()
        return [SessionSummary.model_validate(row) for row in rows]
