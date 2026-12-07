from pgvector.psycopg import register_vector_async
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import get_settings

_pool: AsyncConnectionPool | None = None


async def _configure(conn) -> None:
    await register_vector_async(conn)


async def open_pool() -> None:
    global _pool
    # Small pool: Supabase's free session pooler allows only a handful of clients.
    _pool = AsyncConnectionPool(
        get_settings().database_url,
        min_size=1,
        max_size=4,
        kwargs={"row_factory": dict_row},
        configure=_configure,
        open=False,
    )
    await _pool.open()


async def close_pool() -> None:
    if _pool is not None:
        await _pool.close()


def pool() -> AsyncConnectionPool:
    if _pool is None:
        raise RuntimeError("database pool is not open")
    return _pool
