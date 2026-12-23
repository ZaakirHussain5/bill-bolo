"""In-process rate limits. Enough to slow a single instance; not a shared quota."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_hits: dict[str, deque[float]] = defaultdict(deque)


def client_ip(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def check(key: str, *, limit: int, window_s: float) -> None:
    now = time.monotonic()
    bucket = _hits[key]
    while bucket and now - bucket[0] > window_s:
        bucket.popleft()
    if len(bucket) >= limit:
        raise HTTPException(429, "Too many requests. Wait a moment and try again.")
    bucket.append(now)


def limit_request(request: Request, name: str, *, limit: int, window_s: float) -> None:
    check(f"{name}:{client_ip(request)}", limit=limit, window_s=window_s)
