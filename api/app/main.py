from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app import db
from app.auth import User, current_user
from app.config import get_settings
from app.embeddings import embed_query, warm_up

Gender = Literal["women", "men", "unisex"]

PERFUME_COLUMNS = "id, name, brand, concentration, release_year, gender, top_notes, heart_notes, base_notes, accords"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.open_pool()
    await run_in_threadpool(warm_up)  # load the model at boot, not on the first request
    yield
    await db.close_pool()


app = FastAPI(title="Aura API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


class Perfume(BaseModel):
    id: int
    name: str
    brand: str
    concentration: str | None = None
    release_year: int | None = None
    gender: str | None = None
    top_notes: list[str] = []
    heart_notes: list[str] = []
    base_notes: list[str] = []
    accords: list[str] = []
    similarity: float | None = None

    # Fields the existing React components read.
    Name: str = ""
    Brand: str = ""
    Notes: str = ""

    def model_post_init(self, _ctx) -> None:
        self.Name = self.name
        self.Brand = self.brand
        # A note can appear in several layers (musk top, heart and base); list it once.
        self.Notes = ", ".join(dict.fromkeys(self.top_notes + self.heart_notes + self.base_notes))


class FavoriteIn(BaseModel):
    perfume_id: int


@app.get("/health")
async def health():
    async with db.pool().connection() as conn:
        await conn.execute("select 1")
    return {"status": "ok"}


@app.get("/recommend", response_model=list[Perfume])
async def recommend(
    notes: str = Query(..., min_length=1, max_length=500, description="comma-separated notes, e.g. 'vanilla, musk'"),
    n: int = Query(5, ge=1, le=50),
    gender: Gender | None = None,
):
    picked = [x.strip() for x in notes.split(",") if x.strip()]
    if not picked:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "no notes given")
    vector = await run_in_threadpool(embed_query, "A perfume with notes of " + ", ".join(picked))
    async with db.pool().connection() as conn:
        cur = await conn.execute(
            "select * from public.match_perfumes(%s, %s, '{}', %s)",
            (vector, n, gender),
        )
        return await cur.fetchall()


@app.get("/perfumes/search", response_model=list[Perfume])
async def search_perfumes(q: str = Query(..., min_length=2, max_length=100), limit: int = Query(10, ge=1, le=50)):
    async with db.pool().connection() as conn:
        cur = await conn.execute(
            f"""select {PERFUME_COLUMNS} from public.perfumes
                where name ilike %(pat)s or brand ilike %(pat)s
                order by (lower(name) = lower(%(q)s)) desc, length(name)
                limit %(limit)s""",
            {"pat": f"%{q}%", "q": q, "limit": limit},
        )
        return await cur.fetchall()


@app.get("/favorites", response_model=list[Perfume])
async def list_favorites(user: User = Depends(current_user)):
    async with db.pool().connection() as conn:
        cur = await conn.execute(
            f"""select {', '.join('p.' + c.strip() for c in PERFUME_COLUMNS.split(','))}
                from public.favorites f join public.perfumes p on p.id = f.perfume_id
                where f.user_id = %s
                order by f.created_at desc""",
            (user.id,),
        )
        return await cur.fetchall()


@app.post("/favorites", status_code=status.HTTP_201_CREATED)
async def add_favorite(body: FavoriteIn, user: User = Depends(current_user)):
    async with db.pool().connection() as conn:
        exists = await (await conn.execute("select 1 from public.perfumes where id = %s", (body.perfume_id,))).fetchone()
        if not exists:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "perfume not found")
        await conn.execute(
            "insert into public.favorites (user_id, perfume_id) values (%s, %s) on conflict do nothing",
            (user.id, body.perfume_id),
        )
    return {"perfume_id": body.perfume_id}


@app.delete("/favorites/{perfume_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_favorite(perfume_id: int, user: User = Depends(current_user)):
    async with db.pool().connection() as conn:
        await conn.execute(
            "delete from public.favorites where user_id = %s and perfume_id = %s",
            (user.id, perfume_id),
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
