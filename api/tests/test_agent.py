"""Agent behaviour with a scripted model and an in-memory catalog: no LLM, no database."""

import os
from contextlib import asynccontextmanager

os.environ.setdefault("DATABASE_URL", "postgresql://test@localhost/test")
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"

import asyncio  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from pydantic_ai.messages import ModelResponse, RetryPromptPart, TextPart, ToolCallPart, ToolReturnPart  # noqa: E402
from pydantic_ai.models.function import AgentInfo, FunctionModel  # noqa: E402

from app import agent as aura  # noqa: E402
from app import catalog  # noqa: E402

BR540 = {"id": 1, "name": "Baccarat Rouge 540", "brand": "Maison Francis Kurkdjian", "gender": "unisex",
         "top_notes": ["saffron", "jasmine"], "heart_notes": ["amberwood", "ambergris"],
         "base_notes": ["fir resin", "cedar"], "accords": ["amber", "woody"], "embedding": np.ones(384) / np.sqrt(384)}
TWIN = {"id": 2, "name": "Evodia", "brand": "Nuancielo", "gender": "unisex",
        "top_notes": ["saffron", "jasmine"], "heart_notes": ["ambergris"], "base_notes": ["cedar", "musk"],
        "accords": ["amber", "warm spicy"], "similarity": 0.9}
FRESH = {"id": 3, "name": "Porto Neroli", "brand": "Maison Alhambra", "gender": "unisex",
         "top_notes": ["neroli", "lemon"], "heart_notes": [], "base_notes": ["sea salt"], "accords": ["citrus"], "similarity": 0.8}
CATALOG = {p["id"]: p for p in (BR540, TWIN, FRESH)}


@pytest.fixture(autouse=True)
def fake_catalog(monkeypatch):
    """Replace the DB pool, embeddings and catalog queries with in-memory versions."""

    class FakePool:
        @asynccontextmanager
        async def connection(self):
            yield None

    async def by_vector(conn, vector, limit=5, exclude_ids=(), gender=None):
        return [p for p in (TWIN, FRESH) if p["id"] not in set(exclude_ids)][:limit]

    async def by_name(conn, q, limit=10):
        return [p for p in CATALOG.values() if q.lower() in p["name"].lower()][:limit]

    async def by_ids(conn, ids, with_embedding=False):
        return [CATALOG[i] for i in ids if i in CATALOG]

    monkeypatch.setattr(aura.db, "pool", lambda: FakePool())
    monkeypatch.setattr(aura, "embed_query", lambda text: np.zeros(384))
    monkeypatch.setattr(catalog, "search_by_vector", by_vector)
    monkeypatch.setattr(catalog, "search_by_name", by_name)
    monkeypatch.setattr(catalog, "get_perfumes", by_ids)


def scripted(*steps):
    """A FunctionModel that plays back one response per model request."""
    calls = []

    def fn(messages, info: AgentInfo):
        calls.append(messages)
        step = steps[min(len(calls), len(steps)) - 1]
        return step(info) if callable(step) else step

    return FunctionModel(fn), calls


def tool(_tool_name, **args):
    return ModelResponse(parts=[ToolCallPart(_tool_name, args)])


def final(message, picks):
    return lambda info: ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"message": message, "picks": picks})])


def run(model, message="hi", exclude=()):
    return asyncio.run(aura.chat(message, [], set(exclude), None, model=model))


def tool_returns(calls, name):
    return [p.content for msgs in calls for m in msgs for p in getattr(m, "parts", [])
            if isinstance(p, ToolReturnPart) and p.tool_name == name]


def test_asks_a_question_without_picks():
    model, _ = scripted(final("What scents do you usually like?", []))
    reply, _ = run(model)
    assert reply.picks == [] and "?" in reply.message


def test_invented_perfume_id_is_rejected_and_retried():
    model, calls = scripted(
        tool("search_by_scent", scent="saffron amber"),
        final("Try these", [{"perfume_id": 999, "reason": "made up"}]),          # not from a tool -> retry
        final("Try these", [{"perfume_id": 2, "reason": "Saffron and ambergris."}]),
    )
    reply, deps = run(model)
    assert [p.perfume_id for p in reply.picks] == [2]
    feedback = [str(p.content) for m in calls[-1] for p in getattr(m, "parts", [])
                if isinstance(p, (RetryPromptPart, ToolReturnPart))]
    assert any("999" in f and "did not come from a tool" in f for f in feedback)


def test_price_claims_are_rejected():
    model, calls = scripted(
        tool("search_by_scent", scent="saffron amber"),
        final("Here you go", [{"perfume_id": 2, "reason": "Same vibe at a friendlier price."}]),
        final("Here you go", [{"perfume_id": 2, "reason": "Shares the saffron and ambergris."}]),
    )
    reply, _ = run(model)
    assert "price" not in reply.picks[0].reason
    assert len(calls) == 3


def test_similar_to_returns_computed_shared_notes_and_excludes_reference():
    model, calls = scripted(
        tool("find_perfume", name="Baccarat Rouge"),
        tool("similar_to", perfume_ids=[1]),
        final("Similar picks", [{"perfume_id": 2, "reason": "Shares saffron and jasmine."}]),
    )
    reply, deps = run(model, "I love Baccarat Rouge 540")
    results = tool_returns(calls, "similar_to")[0]
    assert 1 not in [r["id"] for r in results]                       # never recommends the reference itself
    twin = next(r for r in results if r["id"] == 2)
    assert twin["shared"] == {"top_notes": ["saffron", "jasmine"], "heart_notes": ["ambergris"],
                              "base_notes": ["cedar"], "accords": ["amber"]}
    assert "Baccarat Rouge 540" in twin["similar_to"]
    assert 1 in deps.references


def test_already_shown_perfumes_are_excluded():
    model, calls = scripted(
        tool("search_by_scent", scent="anything"),
        final("More", [{"perfume_id": 3, "reason": "Neroli and lemon."}]),
    )
    run(model, exclude={2})
    assert [r["id"] for r in tool_returns(calls, "search_by_scent")[0]] == [3]


def test_duplicate_picks_are_collapsed():
    model, _ = scripted(
        tool("search_by_scent", scent="citrus"),
        final("Fresh", [{"perfume_id": 3, "reason": "Neroli."}, {"perfume_id": 3, "reason": "Lemon."}]),
    )
    reply, _ = run(model)
    assert [p.perfume_id for p in reply.picks] == [3]


def test_history_is_converted_and_truncated():
    turns = [aura.ChatTurn(role="user" if i % 2 == 0 else "assistant", content=f"m{i}") for i in range(30)]
    history = aura.to_message_history(turns)
    assert len(history) == aura.MAX_HISTORY_TURNS
    assert isinstance(history[-1], ModelResponse) and isinstance(history[-1].parts[0], TextPart)


def test_build_model_parses_fallback_chain(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    aura._groq_provider.cache_clear()
    single = aura.build_model("groq:openai/gpt-oss-120b")
    chain = aura.build_model("groq:openai/gpt-oss-120b, groq:openai/gpt-oss-20b")
    assert single.model_name == "openai/gpt-oss-120b"
    assert [m.model_name for m in chain.models] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    assert aura.build_model("ollama:llama3.1:8b") == "ollama:llama3.1:8b"
