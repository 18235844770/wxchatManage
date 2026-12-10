from __future__ import annotations

import re
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.core.config import data_dir, database_path
from app.core.db import init_db, reset_engine, write_lock
from app.core.errors import AppError
from app.core.timeutil import now_ms
from app.models.tables import (
    ChatGroup,
    GroupMember,
    MembershipSnapshot,
    Message,
    Permission,
    Report,
    Subscription,
    SyncCheckpoint,
    SyncJob,
)
from app.repositories.store import audit, setting, timezone_name

_BACKUP_RE = re.compile(r"^group-insight-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\.sqlite$")


def revoke_group(db: Session, group: ChatGroup) -> ChatGroup:
    with write_lock:
        group.authorization_status = "revoked"
        group.enabled = False
        for permission in db.scalars(select(Permission).where(Permission.group_id == group.id, Permission.revoked_at.is_(None))).all():
            permission.status = "revoked"
            permission.revoked_at = now_ms()
        for job in db.scalars(select(SyncJob).where(SyncJob.group_id == group.id, SyncJob.status.in_(["pending", "running", "paused"]))).all():
            job.status = "cancelled"
            job.error_code = "revoked"
            job.ended_at = now_ms()
        audit(db, "permission.revoke", "ok", group.id)
        db.commit()
        return group


def delete_group_data(db: Session, group_id: str) -> None:
    with write_lock:
        group = db.get(ChatGroup, group_id)
        if group is None:
            raise AppError("not_found", "群不存在", 404)
        db.execute(text("DELETE FROM messages_fts WHERE group_id = :group_id"), {"group_id": group_id})
        reports = list(db.scalars(select(Report).where(Report.group_id == group_id)).all())
        for report in reports:
            if report.local_ref:
                target = data_dir() / report.local_ref
                if target.is_file():
                    target.unlink()
        from app.models.tables import (
            DirtyDate,
            GroupDailyStat,
            InteractionEdge,
            MemberDailyStat,
            Notification,
            WordDailyStat,
        )

        sub_ids = list(db.scalars(select(Subscription.id).where(Subscription.group_id == group_id)).all())
        if sub_ids:
            db.execute(delete(Notification).where(Notification.subscription_id.in_(sub_ids)))
        db.execute(delete(Report).where(Report.group_id == group_id))
        db.execute(delete(Subscription).where(Subscription.group_id == group_id))
        db.execute(delete(Message).where(Message.group_id == group_id))
        db.execute(delete(GroupDailyStat).where(GroupDailyStat.group_id == group_id))
        db.execute(delete(MemberDailyStat).where(MemberDailyStat.group_id == group_id))
        db.execute(delete(WordDailyStat).where(WordDailyStat.group_id == group_id))
        db.execute(delete(InteractionEdge).where(InteractionEdge.group_id == group_id))
        db.execute(delete(DirtyDate).where(DirtyDate.group_id == group_id))
        db.execute(delete(GroupMember).where(GroupMember.group_id == group_id))
        db.execute(delete(MembershipSnapshot).where(MembershipSnapshot.group_id == group_id))
        db.execute(delete(SyncCheckpoint).where(SyncCheckpoint.group_id == group_id))
        db.execute(delete(SyncJob).where(SyncJob.group_id == group_id))
        db.execute(delete(Permission).where(Permission.group_id == group_id))
        db.delete(group)
        audit(db, "group.delete", "ok", None, detail="derived-data-removed")
        db.commit()


def apply_retention(db: Session) -> int:
    raw = setting(db, "retention_days")
    if not raw:
        return 0
    days = int(raw)
    tz_name = timezone_name(db)
    cutoff = (datetime.now(tz=ZoneInfo(tz_name)).date() - timedelta(days=days)).isoformat()
    messages = list(db.scalars(select(Message).where(Message.local_date < cutoff)).all())
    if not messages:
        return 0
    ids = [item.id for item in messages]
    group_ids = {item.group_id for item in messages}
    for message_id in ids:
        db.execute(text("DELETE FROM messages_fts WHERE message_id = :id"), {"id": message_id})
    for message in messages:
        db.delete(message)
    from app.models.tables import GroupDailyStat, InteractionEdge, MemberDailyStat, WordDailyStat

    db.execute(delete(GroupDailyStat).where(GroupDailyStat.local_date < cutoff))
    db.execute(delete(MemberDailyStat).where(MemberDailyStat.local_date < cutoff))
    db.execute(delete(WordDailyStat).where(WordDailyStat.local_date < cutoff))
    db.execute(delete(InteractionEdge).where(InteractionEdge.date_bucket < cutoff))
    audit(db, "retention.purge", "ok", detail=f"messages={len(messages)};groups={len(group_ids)}")
    db.commit()
    return len(messages)


def create_backup() -> str:
    with write_lock:
        folder = data_dir() / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(tz=ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")
        name = f"group-insight-{stamp}-{uuid.uuid4().hex[:8]}.sqlite"
        dest = folder / name
        source = sqlite3.connect(database_path())
        try:
            source.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            target = sqlite3.connect(dest)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
        return name


def list_backups() -> list[dict]:
    folder = data_dir() / "backups"
    if not folder.exists():
        return []
    items = []
    for path in sorted(folder.glob("group-insight-*.sqlite")):
        if _BACKUP_RE.match(path.name):
            items.append({"filename": path.name, "bytes": path.stat().st_size})
    return items


def restore_backup(filename: str, confirm: bool) -> None:
    if not confirm:
        raise AppError("confirmation_required", "恢复数据库需要确认", 422)
    if not _BACKUP_RE.match(filename):
        raise AppError("invalid_backup", "备份文件名无效", 422)
    source = data_dir() / "backups" / filename
    if not source.is_file():
        raise AppError("not_found", "备份不存在", 404)
    with write_lock:
        reset_engine()
        target = database_path()
        for suffix in ("-wal", "-shm"):
            side = Path(str(target) + suffix)
            if side.exists():
                side.unlink()
        shutil.copyfile(source, target)
        init_db()
