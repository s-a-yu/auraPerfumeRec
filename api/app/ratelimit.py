"""In-memory sliding-window rate limits.

Render's free tier runs a single instance, so process memory is enough (no
Redis). Limits reset if the instance restarts, which is acceptable here.

Chat limits are sized to Groq's free tier: ~8k tokens/min per model and ~3k
tokens per chat turn, with three models in the fallback chain.
"""

import os
import time
from collections import deque

from fastapi import Depends, HTTPException, Request, status

from app.auth import User, current_user


class SlidingWindow:
    def __init__(self, limit: int, seconds: float):
        self.limit = limit
        self.seconds = seconds
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str, now: float | None = None) -> float | None:
        """Record a hit. Returns None if allowed, else seconds until the next slot frees up."""
        now = time.monotonic() if now is None else now
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] >= self.seconds:
            q.popleft()
        if len(q) >= self.limit:
            return self.seconds - (now - q[0])
        q.append(now)
        if len(self._hits) > 10_000:  # keep memory bounded: drop idle keys
            self._prune(now)
        return None

    def _prune(self, now: float) -> None:
        for k in [k for k, q in self._hits.items() if not q or now - q[-1] >= self.seconds]:
            del self._hits[k]

    def reset(self) -> None:
        self._hits.clear()


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


CHAT_PER_USER_MINUTE = SlidingWindow(_env_int("CHAT_LIMIT_PER_MINUTE", 4), 60)
CHAT_PER_USER_DAY = SlidingWindow(_env_int("CHAT_LIMIT_PER_DAY", 60), 24 * 3600)
CHAT_GLOBAL_MINUTE = SlidingWindow(_env_int("CHAT_LIMIT_GLOBAL_PER_MINUTE", 8), 60)
PUBLIC_PER_IP_MINUTE = SlidingWindow(_env_int("PUBLIC_LIMIT_PER_MINUTE", 60), 60)

ALL = (CHAT_PER_USER_MINUTE, CHAT_PER_USER_DAY, CHAT_GLOBAL_MINUTE, PUBLIC_PER_IP_MINUTE)


def _too_many(retry_after: float, detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        detail,
        headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
    )


def client_ip(request: Request) -> str:
    # uvicorn runs with --proxy-headers on Render, so request.client is the real client.
    return request.client.host if request.client else "unknown"


def limit_public(request: Request) -> None:
    wait = PUBLIC_PER_IP_MINUTE.hit(client_ip(request))
    if wait is not None:
        raise _too_many(wait, "Too many requests. Please slow down for a moment.")


def limit_chat(user: User = Depends(current_user)) -> User:
    # Per-user limits first, so one person can't use up the global budget.
    wait = CHAT_PER_USER_MINUTE.hit(user.id)
    if wait is not None:
        raise _too_many(wait, f"You're chatting fast! Try again in {int(wait) + 1} seconds.")
    wait = CHAT_PER_USER_DAY.hit(user.id)
    if wait is not None:
        raise _too_many(wait, "You've reached today's chat limit. It resets within 24 hours.")
    wait = CHAT_GLOBAL_MINUTE.hit("global")
    if wait is not None:
        raise _too_many(wait, "Aura is busy with other conversations. Please try again in a minute.")
    return user
