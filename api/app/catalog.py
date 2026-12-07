"""Catalog queries shared by the HTTP routes and the agent's tools."""

from typing import Sequence

import numpy as np

PERFUME_COLUMNS = ["id", "name", "brand", "concentration", "release_year", "gender",
                   "top_notes", "heart_notes", "base_notes", "accords"]
_COLS = ", ".join(PERFUME_COLUMNS)
_P_COLS = ", ".join("p." + c for c in PERFUME_COLUMNS)


async def search_by_vector(conn, vector, limit: int = 5, exclude_ids: Sequence[int] = (), gender: str | None = None):
    cur = await conn.execute(
        "select * from public.match_perfumes(%s, %s, %s, %s)",
        (vector, limit, list(exclude_ids), gender),
    )
    return await cur.fetchall()


async def search_by_name(conn, q: str, limit: int = 10):
    cur = await conn.execute(
        f"""select {_COLS} from public.perfumes
            where name ilike %(pat)s or brand ilike %(pat)s or (brand || ' ' || name) ilike %(pat)s
            order by (lower(name) = lower(%(q)s)) desc, length(name)
            limit %(limit)s""",
        {"pat": f"%{q}%", "q": q, "limit": limit},
    )
    return await cur.fetchall()


async def get_perfumes(conn, ids: Sequence[int], with_embedding: bool = False):
    cols = _COLS + (", embedding" if with_embedding else "")
    cur = await conn.execute(f"select {cols} from public.perfumes where id = any(%s)", (list(ids),))
    rows = await cur.fetchall()
    by_id = {r["id"]: r for r in rows}
    return [by_id[i] for i in ids if i in by_id]  # keep the caller's order


async def list_favorites(conn, user_id: str):
    cur = await conn.execute(
        f"""select {_P_COLS}
            from public.favorites f join public.perfumes p on p.id = f.perfume_id
            where f.user_id = %s
            order by f.created_at desc""",
        (user_id,),
    )
    return await cur.fetchall()


def centroid(vectors) -> np.ndarray:
    """Average of normalized vectors, re-normalized: 'somewhere between these perfumes'."""
    arrays = [v.to_numpy() if hasattr(v, "to_numpy") else np.asarray(v, dtype=np.float32) for v in vectors]
    m = np.mean(np.stack(arrays), axis=0)
    return m / max(float(np.linalg.norm(m)), 1e-12)


def shared_notes(candidate: dict, references: Sequence[dict]) -> dict[str, list[str]]:
    """Notes/accords a candidate has in common with the reference perfumes, by layer.

    Computed in code so the agent's explanations ("similar base notes to X")
    are grounded in the catalog rather than invented.
    """
    out = {}
    for layer in ("top_notes", "heart_notes", "base_notes", "accords"):
        ref = {n.lower() for r in references for n in (r.get(layer) or [])}
        common = [n for n in (candidate.get(layer) or []) if n.lower() in ref]
        if common:
            out[layer] = list(dict.fromkeys(common))
    return out
