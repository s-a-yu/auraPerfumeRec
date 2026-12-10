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
    # Supabase drops idle connections, so: test each connection before handing it out
    # (check), retire idle ones ourselves first (max_idle), and use TCP keepalives
    # so a silently dead socket errors quickly instead of hanging.
    _pool = AsyncConnectionPool(
        get_settings().database_url,
        min_size=1,
        max_size=4,
        max_idle=120,
        check=AsyncConnectionPool.check_connection,
        kwargs={
            "row_factory": dict_row,
            "connect_timeout": 10,
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
        },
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
