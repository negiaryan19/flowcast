"""Atomic fixed-window limits shared by API workers through the configured database."""

from __future__ import annotations

import hashlib
import ipaddress
import math
import os
import time

from fastapi import HTTPException, Request

from api.db import DatabaseBackend, StorageUnavailableError

ProxyNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def parse_trusted_proxies(raw: str | None = None) -> tuple[ProxyNetwork, ...]:
    """Parse explicit trusted proxy IPs/CIDRs; reject wildcards so XFF cannot be spoofed."""
    configured = os.getenv("FLOWCAST_TRUSTED_PROXIES", "") if raw is None else raw
    entries = [entry.strip() for entry in configured.split(",") if entry.strip()]
    networks: list[ProxyNetwork] = []
    for entry in entries:
        if "*" in entry:
            raise ValueError("Wildcard trusted proxies are not permitted.")
        networks.append(ipaddress.ip_network(entry, strict=False))
    return tuple(networks)


def _parse_forwarded_ip(raw_token: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    token = raw_token.strip().strip('"')
    if not token:
        return None
    if token.startswith("["):
        closing = token.find("]")
        if closing == -1:
            return None
        token = token[1:closing]
    elif token.count(":") == 1 and "." in token:
        token = token.split(":", 1)[0]
    try:
        return ipaddress.ip_address(token)
    except ValueError:
        return None


def client_identifier(request: Request, trusted_proxies_raw: str | None = None) -> str:
    """Resolve client IP without trusting X-Forwarded-For from untrusted peers.

    When the TCP peer belongs to a configured trusted proxy CIDR, walk X-Forwarded-For
    right-to-left and stop at the first non-trusted IP so attacker-prepended headers
    on the left cannot spoof the rate-limit bucket.
    """
    peer_host = request.client.host if request.client else "unknown"
    try:
        peer_ip = ipaddress.ip_address(peer_host)
    except ValueError:
        return peer_host
    try:
        trusted = parse_trusted_proxies(trusted_proxies_raw)
    except ValueError:
        return str(peer_ip)
    if not trusted or not any(peer_ip in net for net in trusted):
        return str(peer_ip)
    forwarded_for = request.headers.get("x-forwarded-for", "")
    if not forwarded_for.strip():
        return str(peer_ip)
    for hop in reversed(forwarded_for.split(",")):
        hop_ip = _parse_forwarded_ip(hop)
        if hop_ip is None:
            return str(peer_ip)
        if not any(hop_ip in net for net in trusted):
            return str(hop_ip)
    return str(peer_ip)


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
