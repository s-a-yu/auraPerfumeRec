"""Conversational perfume recommender.

The agent talks with the user about scents, moods and occasions, then
recommends perfumes from the catalog. It can only recommend perfumes its tools
returned in the current turn (enforced by an output validator), and
"similar to X" explanations come with shared notes computed in code.
"""

import asyncio
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.usage import UsageLimits

from app import catalog, db
from app.embeddings import embed_query

# Comma-separated = fallback chain. On Groq's free tier each model has its own
# tokens-per-minute limit (8k for gpt-oss-120b), so falling back multiplies capacity.
DEFAULT_MODEL = "groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b,groq:qwen/qwen3.8-27b"
MAX_RESULTS = 6          # per tool call; keeps prompts small for Groq's free-tier token limits
MAX_HISTORY_TURNS = 12

# Hard ceiling per chat turn, so one conversation can't burn through the Groq quota.
USAGE_LIMITS = UsageLimits(request_limit=6, tool_calls_limit=6, total_tokens_limit=20_000)


def model_name() -> str:
    return os.environ.get("LLM_MODEL", DEFAULT_MODEL)


@lru_cache(maxsize=1)
def _groq_provider():
    from groq import AsyncGroq
    from pydantic_ai.providers.groq import GroqProvider

    # No SDK-level retries: on a 429 we want FallbackModel to switch models immediately
    # instead of the client sleeping through Groq's retry-after backoff first.
    return GroqProvider(groq_client=AsyncGroq(api_key=os.environ["GROQ_API_KEY"], max_retries=0, timeout=30))


def _one_model(name: str):
    if name.startswith("groq:"):
        from pydantic_ai.models.groq import GroqModel

        return GroqModel(name.removeprefix("groq:"), provider=_groq_provider())
    return name  # e.g. "ollama:llama3.1:8b" (uses OLLAMA_BASE_URL)


def build_model(spec: str | None = None):
    """'groq:a' -> that model; 'groq:a,groq:b' -> FallbackModel(a, b); 'ollama:llama3.1:8b' for local runs."""
    models = [_one_model(n.strip()) for n in (spec or model_name()).split(",") if n.strip()]
    return models[0] if len(models) == 1 else FallbackModel(*models)


# --- inputs / outputs ---------------------------------------------------------

class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class Pick(BaseModel):
    perfume_id: int = Field(description="id of a perfume returned by one of your tools in this turn")
    reason: str = Field(
        description=(
            "One or two sentences on why it fits, citing specific notes or accords from the tool results. "
            "If it came from similar_to, name the reference perfume and the shared notes, "
            "e.g. 'Shares the musk and amber base of Baccarat Rouge 540.'"
        )
    )


class ChatReply(BaseModel):
    message: str = Field(description="What you say to the user: a question, or a short intro to your picks")
    picks: list[Pick] = Field(default_factory=list, max_length=5, description="Empty while you are still asking questions")


@dataclass
class ChatDeps:
    exclude_ids: set[int] = field(default_factory=set)   # already shown to the user
    gender: str | None = None
    seen: dict[int, dict] = field(default_factory=dict)  # perfumes returned by tools this turn
    references: dict[int, dict] = field(default_factory=dict)  # perfumes the user said they like


INSTRUCTIONS = """\
You are Aura, a friendly perfume advisor. You help people find perfumes from Aura's catalog of ~24,000 fragrances.

How to work:
- If the user hasn't told you enough, ask ONE short question about what they like: notes, a perfume they love, the mood \
or occasion (office, date night, summer days), or the season. Ask at most two questions in the whole conversation; \
after that, recommend with what you know.
- To recommend, use your tools. Translate moods and occasions into scent language for search_by_scent \
(e.g. "cozy winter evening" -> "warm amber, vanilla, tonka, soft spices, woods").
- When the user names a perfume they like, call find_perfume, then similar_to with its id.
- Recommend 3 perfumes (up to 5 if asked), only from tool results in this turn, with their exact ids.
- Every reason must cite real notes or accords from the tool results. Never invent notes, perfumes, prices or availability.
- You have NO price, popularity, longevity or stock data. If the user asks for something cheaper, less common or longer-lasting, say briefly that you can't check that, then recommend on scent alone without claiming it's cheaper etc.
- Don't recommend a perfume the user said they already own or like.
- Keep the message short and warm. Don't list notes in the message; the app shows them with each pick.
"""

agent = Agent(
    None,  # the model is chosen per run (Groq in production, Ollama locally)
    deps_type=ChatDeps,
    output_type=ChatReply,
    instructions=INSTRUCTIONS,
    retries=2,
    defer_model_check=True,
)


def _compact(p: dict, **extra) -> dict:
    """Small, token-cheap view of a perfume for the model."""
    out = {
        "id": p["id"],
        "name": p["name"],
        "brand": p["brand"],
        "for": p.get("gender"),
        "top": p.get("top_notes") or [],
        "heart": p.get("heart_notes") or [],
        "base": p.get("base_notes") or [],
        "accords": p.get("accords") or [],
    }
    if p.get("similarity") is not None:
        out["match"] = round(float(p["similarity"]), 3)
    out.update(extra)
    return out


def _remember(ctx: RunContext[ChatDeps], rows: list[dict]) -> None:
    for r in rows:
        ctx.deps.seen[r["id"]] = r


@agent.tool
async def search_by_scent(ctx: RunContext[ChatDeps], scent: str, gender: Literal["women", "men", "unisex"] | None = None) -> list[dict]:
    """Search the catalog by what a perfume should smell like.

    Args:
        scent: scent words, e.g. "fresh citrus, bergamot, sea salt, light woods".
        gender: optional filter; unisex perfumes are always included. Only use it if the user asked.
    """
    vector = await asyncio.to_thread(embed_query, "A perfume with notes of " + scent)
    async with db.pool().connection() as conn:
        rows = await catalog.search_by_vector(
            conn, vector, limit=MAX_RESULTS, exclude_ids=ctx.deps.exclude_ids | ctx.deps.references.keys(),
            gender=gender or ctx.deps.gender,
        )
    _remember(ctx, rows)
    return [_compact(r) for r in rows]


@agent.tool
async def find_perfume(ctx: RunContext[ChatDeps], name: str) -> list[dict]:
    """Look up a perfume the user mentions by name (optionally with brand), to get its id and notes.

    Args:
        name: e.g. "Baccarat Rouge 540" or "Chanel Coco Mademoiselle".
    """
    async with db.pool().connection() as conn:
        rows = await catalog.search_by_name(conn, name.strip(), limit=5)
        if not rows and " " in name.strip():
            # "Chanel Coco Mademoiselle" -> try without the first word (often the brand)
            rows = await catalog.search_by_name(conn, name.strip().split(" ", 1)[1], limit=5)
    if not rows:
        return [{"note": f"No perfume named '{name}' in the catalog. Ask the user what they like about it instead."}]
    return [_compact(r) for r in rows]


@agent.tool
async def similar_to(ctx: RunContext[ChatDeps], perfume_ids: list[int], gender: Literal["women", "men", "unisex"] | None = None) -> list[dict]:
    """Find perfumes that smell like the given ones (ids from find_perfume). Each result lists the notes it shares with them.

    Args:
        perfume_ids: 1-3 ids of perfumes the user likes.
        gender: optional filter; only use it if the user asked.
    """
    ids = list(dict.fromkeys(perfume_ids))[:3]
    async with db.pool().connection() as conn:
        refs = await catalog.get_perfumes(conn, ids, with_embedding=True)
        if not refs:
            raise ModelRetry("None of those ids exist. Call find_perfume first and use the ids it returns.")
        ctx.deps.references.update({r["id"]: r for r in refs})
        rows = await catalog.search_by_vector(
            conn, catalog.centroid([r["embedding"] for r in refs]), limit=MAX_RESULTS,
            exclude_ids=ctx.deps.exclude_ids | ctx.deps.references.keys(), gender=gender or ctx.deps.gender,
        )
    _remember(ctx, rows)
    ref_names = " + ".join(f'{r["name"]} ({r["brand"]})' for r in refs)
    return [_compact(r, similar_to=ref_names, shared=catalog.shared_notes(r, refs)) for r in rows]


# The catalog has no prices; reasons must not claim anything about cost.
PRICE_CLAIM = re.compile(r"\b(price[sd]?|pricey|cheap\w*|afford\w*|budget|expensive|cost\w*|bargain|wallet|inexpensive)\b|\$\d", re.I)
PRICE_DISCLAIMER = re.compile(r"\b(can'?t|cannot|can not|don'?t have|no)\b[^.]{0,40}\b(price|cost|check)", re.I)


@agent.output_validator
async def only_real_perfumes(ctx: RunContext[ChatDeps], reply: ChatReply) -> ChatReply:
    priced = [p.perfume_id for p in reply.picks if PRICE_CLAIM.search(p.reason)]
    if priced or (PRICE_CLAIM.search(reply.message) and not PRICE_DISCLAIMER.search(reply.message)):
        raise ModelRetry(
            "You have no price data. Remove every claim about price, cost or affordability "
            "(you may say once in the message that you can't check prices). Base reasons on notes and accords only."
        )
    unknown = [p.perfume_id for p in reply.picks if p.perfume_id not in ctx.deps.seen]
    if unknown:
        raise ModelRetry(
            f"perfume_id {unknown} did not come from a tool result in this turn. "
            "Only recommend ids returned by search_by_scent or similar_to."
        )
    seen_ids, picks = set(), []
    for p in reply.picks:
        if p.perfume_id not in seen_ids and p.perfume_id not in ctx.deps.references:
            seen_ids.add(p.perfume_id)
            picks.append(p)
    reply.picks = picks
    return reply


def to_message_history(turns: list[ChatTurn]) -> list[ModelMessage]:
    history: list[ModelMessage] = []
    for t in turns[-MAX_HISTORY_TURNS:]:
        if t.role == "user":
            history.append(ModelRequest(parts=[UserPromptPart(content=t.content)]))
        else:
            history.append(ModelResponse(parts=[TextPart(content=t.content)]))
    return history


async def chat(message: str, history: list[ChatTurn], exclude_ids: set[int], gender: str | None, model=None):
    """Run one turn. Returns (reply, deps) so the caller can enrich picks from deps.seen."""
    deps = ChatDeps(exclude_ids=set(exclude_ids), gender=gender)
    result = await agent.run(
        message,
        deps=deps,
        message_history=to_message_history(history),
        model=model or build_model(),
        usage_limits=USAGE_LIMITS,
    )
    return result.output, deps
