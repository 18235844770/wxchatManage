from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from app.core.constants import MESSAGE_TYPES
from app.core.errors import AppError


@dataclass
class NormalizedMessage:
    group_external_id: str
    group_name: str
    external_id: str
    sender_external_id: str | None
    sender_name: str
    sent_at_ms: int
    type: str
    text: str
    reply_to_external_id: str | None
    mentions: list[str] = field(default_factory=list)
    attachment_kind: str | None = None
    attachment_availability: str = "unknown"


def payload_hash(message: NormalizedMessage) -> str:
    body = {
        "mentions": sorted(message.mentions),
        "reply": message.reply_to_external_id or "",
        "sender": message.sender_external_id or "",
        "sent_at_ms": message.sent_at_ms,
        "text": message.text,
        "type": message.type,
    }
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _as_int(value, field_name: str) -> int:
    if isinstance(value, bool) or value is None:
        raise AppError("invalid_row", f"缺少{field_name}", 422)
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise AppError("invalid_row", f"{field_name}无效", 422) from exc
    if number < 0:
        raise AppError("invalid_row", f"{field_name}无效", 422)
    return number


def normalize_message(payload: dict) -> NormalizedMessage:
    group_external_id = str(payload.get("group_id") or payload.get("group_external_id") or "").strip()
    external_id = str(payload.get("external_id") or "").strip()
    if not group_external_id or not external_id:
        raise AppError("invalid_row", "缺少稳定的群或消息标识", 422)
    message_type = str(payload.get("type") or "unknown").strip().lower()
    if message_type not in MESSAGE_TYPES:
        message_type = "unknown"
    sender = payload.get("sender_id") or payload.get("sender_external_id")
    sender_external_id = str(sender).strip() if sender else None
    if message_type != "system" and not sender_external_id:
        raise AppError("invalid_row", "缺少发送者标识", 422)
    mentions_raw = payload.get("mentions") or []
    if isinstance(mentions_raw, str):
        mentions_raw = [item for item in mentions_raw.split(";") if item]
    mentions = [str(item).strip() for item in mentions_raw if str(item).strip()]
    reply = payload.get("reply_to_external_id")
    reply_to = str(reply).strip() if reply else None
    attachment = payload.get("attachment") or {}
    attachment_kind = None
    availability = "unknown"
    if isinstance(attachment, dict) and attachment.get("kind"):
        attachment_kind = str(attachment.get("kind"))[:32]
        availability = str(attachment.get("availability") or "unknown")[:32]
    return NormalizedMessage(
        group_external_id=group_external_id,
        group_name=str(payload.get("group_name") or group_external_id)[:200],
        external_id=external_id[:200],
        sender_external_id=sender_external_id[:200] if sender_external_id else None,
        sender_name=str(payload.get("sender_name") or "")[:200],
        sent_at_ms=_as_int(payload.get("sent_at_ms"), "sent_at_ms"),
        type=message_type,
        text=str(payload.get("text") or ""),
        reply_to_external_id=reply_to[:200] if reply_to else None,
        mentions=mentions,
        attachment_kind=attachment_kind,
        attachment_availability=availability,
    )
