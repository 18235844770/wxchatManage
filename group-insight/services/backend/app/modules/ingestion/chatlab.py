from __future__ import annotations

from app.core.constants import MESSAGE_TYPES

CHATLAB_TYPE_MAP = {
    0: "text",
    1: "image",
    2: "voice",
    3: "video",
    4: "file",
    5: "sticker",
    6: "link",
    80: "system",
    10000: "system",
}


def _map_type(raw) -> str:
    if isinstance(raw, str):
        value = raw.strip().lower()
        return value if value in MESSAGE_TYPES else "unknown"
    try:
        return CHATLAB_TYPE_MAP.get(int(raw), "unknown")
    except (TypeError, ValueError):
        return "unknown"


def _mentions(message: dict) -> list[str]:
    raw = message.get("mentions") or message.get("mentionIds") or []
    if isinstance(raw, str):
        return [item for item in raw.split(";") if item]
    return [str(item).strip() for item in raw if str(item).strip()]


def _message_record(group_id: str, group_name: str, message: dict) -> dict | None:
    external_id = str(message.get("platformMessageId") or message.get("serverId") or message.get("localId") or "").strip()
    if not external_id:
        return None
    message_type = _map_type(message.get("type"))
    sender = message.get("sender") or message.get("senderUsername")
    sender_external = str(sender).strip() if sender else None
    if message_type != "system" and not sender_external:
        return None
    timestamp = message.get("timestamp") or message.get("createTime")
    try:
        sent_at_ms = int(timestamp)
    except (TypeError, ValueError):
        return None
    if sent_at_ms < 10_000_000_000:
        sent_at_ms *= 1000
    text = str(message.get("content") or message.get("parsedContent") or message.get("text") or "")
    reply = message.get("replyToMessageId")
    attachment = None
    media = message.get("mediaType") or message.get("media_type")
    if message_type != "text" or media:
        kind = str(media or message_type)
        attachment = {"kind": kind[:32], "availability": "unknown"}
    record = {
        "record_type": "message",
        "group_id": group_id,
        "group_name": group_name,
        "external_id": external_id,
        "sent_at_ms": sent_at_ms,
        "type": message_type,
        "text": text,
        "reply_to_external_id": str(reply).strip() if reply else None,
        "mentions": _mentions(message),
    }
    if sender_external:
        record["sender_id"] = sender_external
        record["sender_name"] = str(message.get("accountName") or message.get("groupNickname") or sender_external)
    if attachment:
        record["attachment"] = attachment
    return record


def snapshot_from_members(
    group_id: str,
    group_name: str,
    members: list[dict],
    *,
    captured_at_ms: int,
    completeness: str = "complete",
) -> dict:
    items = []
    for member in members:
        external_id = str(member.get("external_id") or member.get("wxid") or member.get("platformId") or "").strip()
        if not external_id:
            continue
        items.append(
            {
                "external_id": external_id,
                "display_name": str(
                    member.get("display_name")
                    or member.get("displayName")
                    or member.get("accountName")
                    or external_id
                ),
                "group_nickname": str(member.get("group_nickname") or member.get("groupNickname") or ""),
            }
        )
    return {
        "record_type": "snapshot",
        "group_id": group_id,
        "group_name": group_name,
        "captured_at_ms": captured_at_ms,
        "member_count": len(items),
        "completeness": completeness,
        "members": items,
    }


def chatlab_document_to_records(payload: dict) -> list[dict]:
    meta = payload.get("meta") or {}
    group_id = str(meta.get("groupId") or payload.get("talker") or meta.get("id") or "").strip()
    if not group_id:
        return []
    group_name = str(meta.get("name") or group_id)
    records: list[dict] = []
    members = payload.get("members") or []
    if members:
        captured = payload.get("chatlab", {}).get("exportedAt")
        try:
            captured_at_ms = int(captured) * 1000 if captured and int(captured) < 10_000_000_000 else int(captured or 0)
        except (TypeError, ValueError):
            captured_at_ms = 0
        if captured_at_ms <= 0:
            from app.core.timeutil import now_ms

            captured_at_ms = now_ms()
        records.append(
            snapshot_from_members(
                group_id,
                group_name,
                members,
                captured_at_ms=captured_at_ms,
                completeness="reliable" if meta.get("type") == "group" else "current_roster",
            )
        )
    for message in payload.get("messages") or []:
        if not isinstance(message, dict):
            continue
        item = _message_record(group_id, group_name, message)
        if item:
            records.append(item)
    return records


def expand_import_line(payload: dict) -> list[dict]:
    if not isinstance(payload, dict):
        return []
    if payload.get("record_type"):
        return [payload]
    if payload.get("messages") is not None and (payload.get("meta") or payload.get("talker")):
        return chatlab_document_to_records(payload)
    if payload.get("external_id") and payload.get("group_id"):
        payload = {**payload, "record_type": payload.get("record_type") or "message"}
        return [payload]
    return []