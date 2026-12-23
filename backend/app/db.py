"""PostgreSQL connection pool and a small forward-only migration runner."""

import logging
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

logger = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_MIGRATION_LOCK_ID = 727_001


def create_pool(database_url: str, *, max_size: int = 10) -> AsyncConnectionPool:
    """Create the pool shared by the application and the LangGraph checkpointer.

    autocommit, dict rows and prepare_threshold=0 are what langgraph-checkpoint-postgres
    requires of connections it does not create itself.
    """
    return AsyncConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=max_size,
        open=False,
        kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
    )


async def run_migrations(pool: AsyncConnectionPool) -> list[str]:
    """Apply every migration file that has not run yet, in filename order."""
    applied: list[str] = []
    async with pool.connection() as conn:
        # Serialise concurrent starters (several workers, tests) on one advisory lock.
        await conn.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_ID,))
        try:
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version text PRIMARY KEY,"
                " applied_at timestamptz NOT NULL DEFAULT now())"
            )
            cursor = await conn.execute("SELECT version FROM schema_migrations")
            done = {row["version"] for row in await cursor.fetchall()}
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if path.stem in done:
                    continue
                async with conn.transaction():
                    # prepare=False keeps the simple query protocol, which is the
                    # only one that accepts several statements in one string.
                    await conn.execute(path.read_text(encoding="utf-8"), prepare=False)
                    await conn.execute(
                        "INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,)
                    )
                applied.append(path.stem)
                logger.info("applied migration %s", path.stem)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_LOCK_ID,))
    return applied
