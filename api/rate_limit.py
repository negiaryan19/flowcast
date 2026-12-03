"""Atomic fixed-window limits shared by API workers through the configured database."""

from __future__ import annotations

import hashlib
import math
import time

from fastapi import HTTPException

from api.db import DatabaseBackend, StorageUnavailableError


class AttemptLimiter:
    def __init__(
        self, limit: int = 10, window: int = 300, *,
        backend: DatabaseBackend | None = None, scope: str = "auth",
    ) -> None:
        if limit < 1 or window < 1:
            raise ValueError("Rate limit and window must be positive")
        self.limit, self.window = limit, window
        self.backend = backend or DatabaseBackend()
        self.scope = scope

    def check(self, client: str) -> None:
        now = time.time()
        key = hashlib.sha256(f"{self.scope}:{client}".encode()).hexdigest()
        try:
            with self.backend.session() as db:
                db.execute("DELETE FROM rate_limits WHERE reset_at <= ?", (now,))
                record = db.fetchone(
                    "INSERT INTO rate_limits (bucket_key, attempts, reset_at) VALUES (?, 1, ?) "
                    "ON CONFLICT (bucket_key) DO UPDATE SET attempts = rate_limits.attempts + 1 "
                    "WHERE rate_limits.attempts < ? RETURNING reset_at",
                    (key, now + self.window, self.limit),
                )
                if record is None:
                    current = db.fetchone(
                        "SELECT reset_at FROM rate_limits WHERE bucket_key = ?", (key,)
                    )
                    retry = max(1, math.ceil(float(current["reset_at"]) - now)) if current else 1
                else:
                    retry = 0
        except StorageUnavailableError:
            raise HTTPException(
                503, "Request protection storage is unavailable. Please try again shortly.",
                headers={"Retry-After": "5", "Cache-Control": "no-store"},
            ) from None
        if retry:
            raise HTTPException(
                429, "Too many requests. Please try again after the retry interval.",
                headers={"Retry-After": str(retry), "Cache-Control": "no-store"},
            )
