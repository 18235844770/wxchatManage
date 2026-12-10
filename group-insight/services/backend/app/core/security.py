from __future__ import annotations

import secrets

from fastapi import Request

from app.core.config import ensure_token
from app.core.errors import AppError


def safe_compare(left: str, right: str) -> bool:
    if len(left) != len(right):
        return False
    return secrets.compare_digest(left, right)


def verify_authorization(header: str | None) -> None:
    expected = ensure_token()
    if not header or not header.startswith("Bearer "):
        raise AppError("unauthorized", "需要本地访问令牌", 401)
    presented = header.removeprefix("Bearer ").strip()
    if not safe_compare(presented, expected):
        raise AppError("unauthorized", "访问令牌无效", 401)


def request_id_from(request: Request) -> str:
    return getattr(request.state, "request_id", "")
