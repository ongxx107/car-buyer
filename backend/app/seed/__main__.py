"""Re-create the demo inventory:  python -m app.seed [--size 1500]"""

import argparse
import asyncio

from app.config import get_settings
from app.db import create_pool, run_migrations
from app.seed.generator import reseed


async def _main(size: int) -> None:
    pool = create_pool(get_settings().database_url, max_size=2)
    await pool.open()
    try:
        await run_migrations(pool)
        count = await reseed(pool, size)
        print(f"Inventory re-seeded with {count} listings.")
    finally:
        await pool.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=get_settings().seed_size)
    asyncio.run(_main(parser.parse_args().size))
