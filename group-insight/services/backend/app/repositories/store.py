from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DEFAULT_SETTINGS
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutil import now_ms
from app.models.tables import AppSetting, AuditLog, ChatGroup


def setting(db: Session, key: str) -> str:
    row = db.get(AppSetting, key)
    if row is None:
        return DEFAULT_SETTINGS.get(key, "")
    return row.value


def set_setting(db: Session, key: str, value: str) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value


def ensure_defaults(db: Session) -> None:
    if db.get(AppSetting, "timezone") is not None:
        return
    for key, value in DEFAULT_SETTINGS.items():
        if key == "timezone":
            value = get_settings().timezone
        db.add(AppSetting(key=key, value=value))
    db.commit()


def timezone_name(db: Session) -> str:
    ensure_defaults(db)
    return setting(db, "timezone") or get_settings().timezone


def audit(db: Session, action: str, result: str, group_id: str | None = None, detail: str = "") -> None:
    cleaned = detail.replace("\n", " ")[:240]
    db.add(
        AuditLog(
            action=action,
            group_id=group_id,
            result=result,
            created_at=now_ms(),
            detail=cleaned,
        )
    )


def get_group(db: Session, group_id: str, *, allow_revoked: bool = False) -> ChatGroup:
    group = db.get(ChatGroup, group_id)
    if group is None or (group.authorization_status == "pending" and not allow_revoked):
        raise AppError("not_found", "群不存在或未授权", 404)
    if group.authorization_status != "authorized" and not allow_revoked:
        raise AppError("permission_revoked", "该群授权已撤销，已停止查询", 403)
    return group


def authorized_groups(db: Session) -> list[ChatGroup]:
    return list(
        db.scalars(
            select(ChatGroup).where(ChatGroup.authorization_status == "authorized").order_by(ChatGroup.name)
        )
    )
