"""Local workspace accounts and opaque, cookie-backed sessions.

Historical traffic endpoints remain public for the demo. These accounts identify
workspace users; they do not claim email ownership verification or external SSO.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, SecretStr, field_validator

from api.db import (
    DatabaseBackend,
    DuplicateKeyError,
    StorageUnavailableError,
    load_local_env,
)
from api.rate_limit import AttemptLimiter, client_identifier

load_local_env()

COOKIE_NAME = "flowcast_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
SCRYPT_N = 2**14
MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class OriginProtectedRoute(APIRoute):
    """Enforce Origin validation before reading or validating request payloads."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()
        if not (self.methods & MUTATING_METHODS):
            return handler

        async def handle(request: Request) -> Response:
            if request.method in MUTATING_METHODS:
                try:
                    check_origin(request)
                except HTTPException as exc:
                    return JSONResponse(
                        status_code=exc.status_code,
                        content={"detail": exc.detail},
                        headers={"Cache-Control": "no-store"},
                    )
            return await handler(request)

        return handle


class RedactedValidationRoute(OriginProtectedRoute):
    """Keep credentials out of validation error responses and error logging."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                errors = [
                    {key: error[key] for key in ("type", "loc", "msg")}
                    for error in exc.errors()
                ]
                return JSONResponse(
                    status_code=422,
                    content={"detail": errors},
                    headers={"Cache-Control": "no-store"},
                )

        return handle


router = APIRouter(
    prefix="/api/v1/auth", tags=["Workspace accounts"], route_class=RedactedValidationRoute
)


class User(BaseModel):
    id: str
    name: str
    email: str


class SessionResponse(BaseModel):
    user: User | None


class SessionInfo(BaseModel):
    id: str
    current: bool
    expires_at: float


class LoginRequest(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized

    @field_validator("password")
    @classmethod
    def bounded_password(cls, value: SecretStr) -> SecretStr:
        if not 1 <= len(value.get_secret_value()) <= 128:
            raise ValueError("Password must contain between 1 and 128 characters")
        return value


class RegisterRequest(LoginRequest):
    name: str = Field(min_length=2, max_length=80)

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 2 or any(ord(char) < 32 for char in value):
            raise ValueError("Enter a name with at least two characters")
        return normalized

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 10:
            raise ValueError("Use at least 10 characters for your password")
        return value


def password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=8, p=1, dklen=32
    )


def session_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def public_session_id(token_hash: str) -> str:
    return hashlib.sha256(f"flowcast-session:{token_hash}".encode()).hexdigest()[:16]


class AccountStore:
    def __init__(self, path: Path | None = None, database_url: str | None = None) -> None:
        self.backend = DatabaseBackend(path=path, database_url=database_url)
        self.path = self.backend.path
        self.backend_name = self.backend.backend_name

    def register(self, payload: RegisterRequest) -> User:
        user = User(id=secrets.token_hex(16), name=payload.name, email=payload.email)
        salt = secrets.token_bytes(16)
        digest = password_digest(payload.password.get_secret_value(), salt)
        try:
            with self.backend.session() as db:
                db.execute(
                    "INSERT INTO users (id, name, email, salt, password_hash, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (user.id, user.name, user.email, salt, digest, time.time()),
                )
        except DuplicateKeyError as exc:
            raise HTTPException(
                status_code=409,
                detail="An account already uses this email. Sign in instead.",
            ) from exc
        return user

    def authenticate(self, payload: LoginRequest) -> User:
        with self.backend.session() as db:
            record = db.fetchone(
                "SELECT id, name, email, salt, password_hash FROM users WHERE email = ?",
                (payload.email,),
            )
        # Run the same expensive operation for unknown and known email addresses.
        salt = bytes(record["salt"]) if record else bytes(16)
        digest = password_digest(payload.password.get_secret_value(), salt)
        expected = bytes(record["password_hash"]) if record else bytes(32)
        if not hmac.compare_digest(digest, expected) or record is None:
            raise HTTPException(status_code=401, detail="Email or password is incorrect.")
        return User(id=record["id"], name=record["name"], email=record["email"])

    def create_session(self, user: User, old_token: str | None) -> str:
        token = secrets.token_urlsafe(32)
        with self.backend.session() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (time.time(),))
            if old_token:
                db.execute(
                    "DELETE FROM sessions WHERE token_hash = ?", (session_digest(old_token),)
                )
            db.execute(
                "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                (session_digest(token), user.id, time.time() + SESSION_SECONDS),
            )
        return token

    def current_user(self, token: str | None) -> User | None:
        if not token or len(token) > 128:
            return None
        with self.backend.session() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (time.time(),))
            record = db.fetchone(
                "SELECT u.id, u.name, u.email FROM users u "
                "JOIN sessions s ON s.user_id = u.id "
                "WHERE s.token_hash = ? AND s.expires_at > ?",
                (session_digest(token), time.time()),
            )
        return User(**dict(record)) if record else None

    def logout(self, token: str | None) -> None:
        if token and len(token) <= 128:
            with self.backend.session() as db:
                db.execute(
                    "DELETE FROM sessions WHERE token_hash = ?", (session_digest(token),)
                )

    def sessions(self, token: str) -> list[SessionInfo]:
        current_hash = session_digest(token)
        with self.backend.session() as db:
            current = db.fetchone(
                "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                (current_hash, time.time()),
            )
            if current is None:
                return []
            rows = db.fetchall(
                "SELECT token_hash, expires_at FROM sessions "
                "WHERE user_id = ? AND expires_at > ? ORDER BY expires_at DESC",
                (current["user_id"], time.time()),
            )
        return [
            SessionInfo(
                id=public_session_id(str(row["token_hash"])),
                current=hmac.compare_digest(str(row["token_hash"]), current_hash),
                expires_at=float(row["expires_at"]),
            )
            for row in rows
        ]

    def revoke_session(self, token: str, public_id: str) -> tuple[bool, bool]:
        current_hash = session_digest(token)
        with self.backend.session() as db:
            current = db.fetchone(
                "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                (current_hash, time.time()),
            )
            if current is None:
                return False, False
            rows = db.fetchall(
                "SELECT token_hash FROM sessions WHERE user_id = ?", (current["user_id"],)
            )
            matching = next(
                (
                    str(row["token_hash"])
                    for row in rows
                    if hmac.compare_digest(public_session_id(str(row["token_hash"])), public_id)
                ),
                None,
            )
            if matching is None:
                return False, False
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (matching,))
            return True, hmac.compare_digest(matching, current_hash)


def _configured_auth_limit() -> int:
    raw = os.getenv("FLOWCAST_AUTH_RATE_LIMIT", "").strip()
    if (
        raw
        and os.getenv("FLOWCAST_ENV", "development").lower() != "production"
        and os.getenv("FLOWCAST_DISABLE_DOTENV", "").lower() == "true"
    ):
        try:
            return max(10, int(raw))
        except ValueError:
            return 10
    return 10


auth_store = AccountStore()
attempt_limiter = AttemptLimiter(limit=_configured_auth_limit(), backend=auth_store.backend)


def check_origin(request: Request) -> None:
    """Reject browser mutations from unrelated origins, including login CSRF."""
    origin = request.headers.get("origin")
    if origin is None:
        return
    parsed = urlsplit(str(request.base_url))
    same_origin = f"{parsed.scheme}://{parsed.netloc}"
    configured = os.getenv(
        "FLOWCAST_ALLOW_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
    allowed = {entry.strip().rstrip("/") for entry in configured.split(",") if entry.strip()}
    if origin.rstrip("/") not in allowed | {same_origin}:
        raise HTTPException(status_code=403, detail="This origin cannot change your session.")


def _cookie_security() -> tuple[bool, Literal["lax", "strict", "none"]]:
    secure = os.getenv("FLOWCAST_COOKIE_SECURE", "false").lower() == "true"
    raw_samesite = os.getenv("FLOWCAST_COOKIE_SAMESITE", "strict").strip().lower()
    if raw_samesite not in {"lax", "strict", "none"}:
        raw_samesite = "strict"
    # Browsers reject SameSite=None cookies over insecure HTTP.
    if raw_samesite == "none" and not secure:
        raw_samesite = "strict"
    return secure, raw_samesite  # type: ignore[return-value]


def set_session(response: Response, request: Request, user: User) -> None:
    token = auth_store.create_session(user, request.cookies.get(COOKIE_NAME))
    secure, samesite = _cookie_security()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"


def prepare_mutation(request: Request, *, throttle: bool = True) -> None:
    check_origin(request)
    if throttle:
        attempt_limiter.check(client_identifier(request))


@router.post("/register", response_model=SessionResponse, status_code=201)
def register(payload: RegisterRequest, request: Request, response: Response) -> SessionResponse:
    prepare_mutation(request)
    try:
        user = auth_store.register(payload)
        set_session(response, request, user)
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Account storage is temporarily unavailable.") from exc
    return SessionResponse(user=user)


@router.post("/login", response_model=SessionResponse)
def login(payload: LoginRequest, request: Request, response: Response) -> SessionResponse:
    prepare_mutation(request)
    try:
        user = auth_store.authenticate(payload)
        set_session(response, request, user)
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Account storage is temporarily unavailable.") from exc
    return SessionResponse(user=user)


@router.get("/me", response_model=SessionResponse)
def me(request: Request, response: Response) -> SessionResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return SessionResponse(user=auth_store.current_user(request.cookies.get(COOKIE_NAME)))
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Account storage is temporarily unavailable.") from exc


@router.post("/logout", response_model=SessionResponse)
def logout(request: Request, response: Response) -> SessionResponse:
    prepare_mutation(request, throttle=False)
    try:
        auth_store.logout(request.cookies.get(COOKIE_NAME))
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Account storage is temporarily unavailable.") from exc
    secure, samesite = _cookie_security()
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=secure, samesite=samesite)
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(user=None)


@router.get("/sessions", response_model=list[SessionInfo])
def list_sessions(request: Request) -> list[SessionInfo]:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Sign in to manage sessions.")
    try:
        sessions = auth_store.sessions(token)
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Account storage is temporarily unavailable.") from exc
    if not sessions:
        raise HTTPException(401, "Your session has expired. Sign in again.")
    return sessions


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, request: Request, response: Response) -> dict[str, bool]:
    if not re.fullmatch(r"[0-9a-f]{16}", session_id):
        raise HTTPException(404, "Session not found.")
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Sign in to manage sessions.")
    try:
        found, revoked_current = auth_store.revoke_session(token, session_id)
    except StorageUnavailableError as exc:
        raise HTTPException(503, "Account storage is temporarily unavailable.") from exc
    if not found:
        # Avoid revealing whether an identifier belongs to another account.
        raise HTTPException(404, "Session not found.")
    if revoked_current:
        secure, samesite = _cookie_security()
        response.delete_cookie(
            COOKIE_NAME, path="/", httponly=True, secure=secure, samesite=samesite
        )
    response.headers["Cache-Control"] = "no-store"
    return {"revoked": True, "current": revoked_current}
