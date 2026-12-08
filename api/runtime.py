"""Safe runtime build metadata shared by health and monitoring responses."""

from __future__ import annotations

import os
import re

SERVICE_VERSION = "0.4.0"
_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")


def commit_sha() -> str | None:
    """Return a sanitized deployment commit without exposing host configuration."""
    for key in ("FLOWCAST_GIT_SHA", "RENDER_GIT_COMMIT", "GITHUB_SHA"):
        value = os.getenv(key, "").strip()
        if _SHA_RE.fullmatch(value):
            return value.lower()
    return None


def build_metadata() -> dict[str, str | None]:
    return {
        "service_version": SERVICE_VERSION,
        "commit_sha": commit_sha(),
        "environment": os.getenv("FLOWCAST_ENV", "development").strip().lower(),
    }
