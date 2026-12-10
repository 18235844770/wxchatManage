from __future__ import annotations

import base64
import json

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.tables import ChatGroup, Member, Message
from app.repositories.store import get_group


def encode_cursor(sent_at_ms: int, message_id: str) -> str:
    raw = json.dumps({"t": sent_at_ms, "id": message_id}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode()


def decode_cursor(cursor: str) -> tuple[int, str]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        return int(payload["t"]), str(payload["id"])
    except (ValueError, KeyError, json.JSONDecodeError, TypeError) as exc:
        raise AppError("validation_error", "分页游标无效", 422) from exc


def like_pattern(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def list_messages(
    db: Session,
    group: ChatGroup,
    *,
    member_id: str | None,
    type_name: str | None,
    query: str | None,
    start: str | None,
    end: str | None,
    cursor: str | None,
    limit: int,
    around: str | None,
    radius: int,
) -> dict:
    if around:
        return _around(db, group, around, radius)
    filters = [Message.group_id == group.id]
    if member_id:
        filters.append(Message.sender_member_id == member_id)
    if type_name:
        filters.append(Message.type == type_name)
    if start:
        filters.append(Message.local_date >= start)
    if end:
        filters.append(Message.local_date < end)
    if query:
        filters.append(Message.text.like(like_pattern(query), escape="\\"))
    if cursor:
        sent_at, message_id = decode_cursor(cursor)
        filters.append(or_(Message.sent_at_ms < sent_at, and_(Message.sent_at_ms == sent_at, Message.id < message_id)))
    rows = list(
        db.scalars(
            select(Message).where(*filters).order_by(Message.sent_at_ms.desc(), Message.id.desc()).limit(limit + 1)
        ).all()
    )
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = encode_cursor(last.sent_at_ms, last.id)
        rows = rows[:limit]
    return {"items": [_message_dict(db, row) for row in rows], "next_cursor": next_cursor}


def _around(db: Session, group: ChatGroup, message_id: str, radius: int) -> dict:
    center = db.get(Message, message_id)
    if center is None or center.group_id != group.id:
        raise AppError("not_found", "消息不存在", 404)
    before = list(
        db.scalars(
            select(Message)
            .where(
                Message.group_id == group.id,
                or_(
                    Message.sent_at_ms < center.sent_at_ms,
                    and_(Message.sent_at_ms == center.sent_at_ms, Message.id < center.id),
                ),
            )
            .order_by(Message.sent_at_ms.desc(), Message.id.desc())
            .limit(radius)
        ).all()
    )
    after = list(
        db.scalars(
            select(Message)
            .where(
                Message.group_id == group.id,
                or_(
                    Message.sent_at_ms > center.sent_at_ms,
                    and_(Message.sent_at_ms == center.sent_at_ms, Message.id > center.id),
                ),
            )
            .order_by(Message.sent_at_ms.asc(), Message.id.asc())
            .limit(radius)
        ).all()
    )
    rows = list(reversed(before)) + [center] + after
    return {"items": [_message_dict(db, row) for row in rows], "next_cursor": None}


def search_messages(
    db: Session,
    *,
    query: str,
    group_id: str | None,
    start: str | None,
    end: str | None,
    type_name: str | None,
    cursor: str | None,
    limit: int,
) -> dict:
    needle = query.strip()
    if not needle or len(needle) > 200:
        raise AppError("validation_error", "检索词为空或过长", 422)
    filters = [ChatGroup.authorization_status == "authorized", Message.text.like(like_pattern(needle), escape="\\")]
    if group_id:
        group = get_group(db, group_id)
        filters.append(Message.group_id == group.id)
    if start:
        filters.append(Message.local_date >= start)
    if end:
        filters.append(Message.local_date < end)
    if type_name:
        filters.append(Message.type == type_name)
    if cursor:
        sent_at, message_id = decode_cursor(cursor)
        filters.append(or_(Message.sent_at_ms < sent_at, and_(Message.sent_at_ms == sent_at, Message.id < message_id)))
    rows = list(
        db.scalars(
            select(Message)
            .join(ChatGroup, ChatGroup.id == Message.group_id)
            .where(*filters)
            .order_by(Message.sent_at_ms.desc(), Message.id.desc())
            .limit(limit + 1)
        ).all()
    )
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = encode_cursor(last.sent_at_ms, last.id)
        rows = rows[:limit]
    phrase = needle.casefold()
    items = []
    for row in rows:
        if phrase not in (row.text or "").casefold():
            continue
        items.append(_message_dict(db, row))
    return {"items": items, "next_cursor": next_cursor, "query": needle}


def _message_dict(db: Session, message: Message) -> dict:
    sender = db.get(Member, message.sender_member_id) if message.sender_member_id else None
    return {
        "id": message.id,
        "group_id": message.group_id,
        "external_id": message.external_id,
        "sender_member_id": message.sender_member_id,
        "sender_external_id": sender.external_id if sender else None,
        "sender_name": sender.display_name if sender else None,
        "sent_at_ms": message.sent_at_ms,
        "local_date": message.local_date,
        "local_hour": message.local_hour,
        "local_weekday": message.local_weekday,
        "type": message.type,
        "text": message.text,
        "reply_to_external_id": message.reply_to_external_id,
        "mentions": message.mention_externals or [],
        "id_quality": message.id_quality,
    }
