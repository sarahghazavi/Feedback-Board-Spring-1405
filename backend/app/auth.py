"""Explicit admin configuration and revocable, expiring server-side sessions."""
from dataclasses import dataclass, field
import hashlib
import os
import secrets
import time

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AdminSession


@dataclass(frozen=True)
class AdminSettings:
    username: str
    password: str = field(repr=False)
    session_ttl: int = 3600


def load_admin_settings(environ=None) -> AdminSettings:
    values = os.environ if environ is None else environ
    username = values.get("ADMIN_USERNAME", "").strip()
    password = values.get("ADMIN_PASSWORD", "")
    if not username:
        raise RuntimeError("ADMIN_USERNAME must be explicitly configured")
    if len(password.strip()) < 12 or password in {"your-admin-password", "change-this-password"}:
        raise RuntimeError("ADMIN_PASSWORD must be a non-placeholder password of at least 12 characters")
    try:
        ttl = int(values.get("ADMIN_SESSION_TTL_SECONDS", "3600"))
    except ValueError as exc:
        raise RuntimeError("ADMIN_SESSION_TTL_SECONDS must be an integer") from exc
    if not 60 <= ttl <= 86400:
        raise RuntimeError("ADMIN_SESSION_TTL_SECONDS must be between 60 and 86400")
    return AdminSettings(username, password, ttl)


def now() -> int:
    return int(time.time())


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(db: Session, settings: AdminSettings) -> str:
    db.query(AdminSession).filter(AdminSession.expires_at <= now()).delete()
    token = secrets.token_urlsafe(32)
    db.add(AdminSession(token_digest=token_digest(token), expires_at=now() + settings.session_ttl))
    db.commit()
    return token


def require_admin(authorization: str | None = Header(default=None),
                  db: Session = Depends(get_db)) -> AdminSession:
    scheme, _, token = (authorization or "").partition(" ")
    session = None
    if scheme.lower() == "bearer" and token:
        session = db.get(AdminSession, token_digest(token))
    if session is not None and session.expires_at > now():
        return session
    if session is not None:
        db.delete(session)
        db.commit()
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Admin authentication is required or the session has expired.",
                        headers={"WWW-Authenticate": "Bearer"})
