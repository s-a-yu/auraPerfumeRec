from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
import logging

import psycopg

from pydantic import BaseModel, Field
from pydantic_ai.exceptions import (
    FallbackExceptionGroup, ModelAPIError, ModelRateLimitError, UnexpectedModelBehavior, UsageLimitExceeded,
)

from app import agent as aura_agent
from app import catalog, db
from app.auth import User, current_user
from app.ratelimit import limit_chat, limit_public
from app.config import get_settings
from app.embeddings import embed_query, warm_up

Gender = Literal["women", "men", "unisex"]
log = logging.getLogger("aura")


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
    expose_headers=["Retry-After"],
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


class Recommendation(Perfume):
    reason: str
    shared: dict[str, list[str]] = {}
    similar_to: str | None = None


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[aura_agent.ChatTurn] = Field(default_factory=list, max_length=40)
    exclude_ids: list[int] = Field(default_factory=list, max_length=200, description="perfumes already shown")
    gender: Gender | None = None


class ChatOut(BaseModel):
    message: str
    recommendations: list[Recommendation]


@app.get("/health")
async def health():
    async with db.pool().connection() as conn:
        await conn.execute("select 1")
    return {"status": "ok"}


@app.get("/recommend", response_model=list[Perfume], dependencies=[Depends(limit_public)])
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
        return await catalog.search_by_vector(conn, vector, limit=n, gender=gender)


@app.get("/perfumes/search", response_model=list[Perfume], dependencies=[Depends(limit_public)])
async def search_perfumes(q: str = Query(..., min_length=2, max_length=100), limit: int = Query(10, ge=1, le=50)):
    async with db.pool().connection() as conn:
        return await catalog.search_by_name(conn, q, limit)


@app.get("/favorites", response_model=list[Perfume])
async def list_favorites(user: User = Depends(current_user)):
    async with db.pool().connection() as conn:
        return await catalog.list_favorites(conn, user.id)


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


@app.post("/chat", response_model=ChatOut)
async def chat(body: ChatIn, user: User = Depends(limit_chat)):
    try:
        reply, deps = await aura_agent.chat(body.message, body.history, set(body.exclude_ids), body.gender)
    except (ModelAPIError, FallbackExceptionGroup) as e:
        errors = e.exceptions if isinstance(e, FallbackExceptionGroup) else [e]
        log.warning("LLM provider error(s): %s", "; ".join(str(x)[:200] for x in errors))
        if all(isinstance(x, ModelRateLimitError) for x in errors):
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Aura is getting a lot of requests right now. Please try again in a minute.")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The AI service had a problem. Please try again.")
    except psycopg.OperationalError as e:
        # Raised as an HTTPException so CORS headers are attached and the browser can read it.
        log.warning("database error during chat: %s", e)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Aura lost its connection to the catalog. Please try again.")
    except (UsageLimitExceeded, UnexpectedModelBehavior) as e:
        log.warning("agent gave up: %s", e)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Aura couldn't put together recommendations for that. Try rephrasing?")

    references = list(deps.references.values())
    ref_names = " + ".join(r["name"] for r in references) or None
    recs = [
        Recommendation(
            **{k: v for k, v in deps.seen[pick.perfume_id].items() if k != "embedding"},
            reason=pick.reason,
            shared=catalog.shared_notes(deps.seen[pick.perfume_id], references) if references else {},
            similar_to=ref_names,
        )
        for pick in reply.picks
    ]
    return ChatOut(message=reply.message, recommendations=recs)
