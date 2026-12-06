"""Minimal local authentication used by the MVP.

Production deployments should replace this with Keycloak/OIDC via a reverse proxy.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import SESSION_COOKIE
from .models import Session as DBSession, User


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, salt, digest = stored.split("$", 2)
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), 120_000
        ).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, TypeError):
        return False


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(DBSession(token=token, user_id=user.id))
    db.commit()
    return token


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax")


def current_user(request: Request, db: Session) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    stmt = select(User).join(DBSession).where(DBSession.token == token)
    return db.execute(stmt).scalar_one_or_none()


def require_user(request: Request, db: Session) -> User:
    user = current_user(request, db)
    if user is None:
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    return user


def require_teacher(request: Request, db: Session) -> User:
    user = require_user(request, db)
    if user.role != "teacher":
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要教师权限")
    return user
