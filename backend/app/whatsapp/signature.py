"""X-Hub-Signature-256. HMAC-SHA256 of the raw body, keyed with the app secret."""

from __future__ import annotations

import hashlib
import hmac


def sign(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def signatures_match(body: bytes, header: str | None, secret: str) -> bool:
    """Constant-time compare of the full ``sha256=<hex>`` header value."""
    if not secret or not header:
        return False
    expected = sign(body, secret)
    got = header.strip()
    if len(got) != len(expected):
        return False
    return hmac.compare_digest(expected, got)
