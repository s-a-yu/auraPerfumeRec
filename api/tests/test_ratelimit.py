import os

os.environ.setdefault("DATABASE_URL", "postgresql://test@localhost/test")
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import agent as aura_agent  # noqa: E402
from app import ratelimit  # noqa: E402
from app.auth import User, current_user  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_limits():
    for w in ratelimit.ALL:
        w.reset()
    yield
    app.dependency_overrides.clear()


def test_sliding_window_allows_up_to_limit_then_frees_slots():
    w = ratelimit.SlidingWindow(limit=2, seconds=60)
    assert w.hit("a", now=0) is None
    assert w.hit("a", now=1) is None
    assert w.hit("a", now=2) == pytest.approx(58)   # full: wait until the first hit expires
    assert w.hit("b", now=2) is None                # keys are independent
    assert w.hit("a", now=60.5) is None             # first hit expired


def test_chat_requires_login():
    r = client.post("/chat", json={"message": "hi"})
    assert r.status_code == 401


def _logged_in_as(user_id):
    app.dependency_overrides[current_user] = lambda: User(id=user_id, email=None)


@pytest.fixture
def fake_agent(monkeypatch):
    async def fake_chat(message, history, exclude_ids, gender, model=None):
        return aura_agent.ChatReply(message="What do you like?", picks=[]), aura_agent.ChatDeps()

    monkeypatch.setattr(aura_agent, "chat", fake_chat)


def test_chat_per_user_limit_returns_429_with_retry_after(fake_agent):
    _logged_in_as("user-1")
    limit = ratelimit.CHAT_PER_USER_MINUTE.limit
    for _ in range(limit):
        assert client.post("/chat", json={"message": "hi"}).status_code == 200
    r = client.post("/chat", json={"message": "hi"})
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    assert "seconds" in r.json()["detail"]

    _logged_in_as("user-2")  # another user is unaffected
    assert client.post("/chat", json={"message": "hi"}).status_code == 200


def test_chat_global_limit_protects_groq_quota(fake_agent, monkeypatch):
    monkeypatch.setattr(ratelimit, "CHAT_GLOBAL_MINUTE", ratelimit.SlidingWindow(limit=3, seconds=60))
    for i in range(3):
        _logged_in_as(f"user-{i}")
        assert client.post("/chat", json={"message": "hi"}).status_code == 200
    _logged_in_as("user-99")
    r = client.post("/chat", json={"message": "hi"})
    assert r.status_code == 429 and "busy" in r.json()["detail"]


def test_public_endpoints_are_limited_per_ip(monkeypatch):
    monkeypatch.setattr(ratelimit, "PUBLIC_PER_IP_MINUTE", ratelimit.SlidingWindow(limit=2, seconds=60))
    # Invalid params (422) still count; no database needed for this test.
    codes = [client.get("/recommend", params={"notes": "rose", "n": 500}).status_code for _ in range(3)]
    assert codes[-1] == 429
