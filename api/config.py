"""Deployment checks without exposing configuration values or secrets."""

import os
from urllib.parse import parse_qs, urlsplit


def production_issues() -> list[str]:
    if os.getenv("FLOWCAST_ENV", "development").lower() != "production":
        return []
    issues = []
    if os.getenv("FLOWCAST_COOKIE_SECURE", "false").lower() != "true":
        issues.append("Production sessions require FLOWCAST_COOKIE_SECURE=true.")
    origins = os.getenv("FLOWCAST_ALLOW_ORIGINS", "").split(",")
    if any(
        not origin.strip() or not origin.strip().startswith("https://") or "*" in origin
        or not urlsplit(origin.strip()).netloc for origin in origins
    ):
        issues.append("Production requires explicit HTTPS frontend origins.")
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url.startswith(("postgresql://", "postgres://")):
        issues.append("Production workers require a shared PostgreSQL DATABASE_URL.")
    elif parse_qs(urlsplit(database_url).query).get("sslmode", ["require"])[0] not in {
        "require", "verify-ca", "verify-full",
    }:
        issues.append("Production PostgreSQL connections must require TLS.")
    if os.getenv("FLOWCAST_AUTO_MIGRATE", "false").lower() != "false":
        issues.append("Run explicit migrations before production startup; disable auto migration.")
    if os.getenv("FLOWCAST_AUTH_RATE_LIMIT"):
        issues.append("Production authentication throttling cannot be overridden.")
    return issues
