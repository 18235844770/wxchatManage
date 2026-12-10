from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
SECRET_TEXT = "UNIQUE_SECRET_TEXT_xyz"


def at(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> int:
    moment = datetime(year, month, day, hour, minute, second, tzinfo=TZ)
    return int(moment.timestamp() * 1000)


def _message(
    external_id: str,
    sender_id: str | None,
    sender_name: str,
    sent_at_ms: int,
    text: str,
    *,
    group_id: str = "demo-group",
    group_name: str = "周末活动群",
    message_type: str = "text",
    reply_to: str | None = None,
    mentions: list[str] | None = None,
    attachment: dict | None = None,
) -> dict:
    payload = {
        "record_type": "message",
        "group_id": group_id,
        "group_name": group_name,
        "external_id": external_id,
        "sent_at_ms": sent_at_ms,
        "type": message_type,
        "text": text,
        "reply_to_external_id": reply_to,
        "mentions": mentions or [],
    }
    if sender_id:
        payload["sender_id"] = sender_id
        payload["sender_name"] = sender_name
    if attachment:
        payload["attachment"] = attachment
    return payload


def build_sample() -> dict:
    captured = at(2026, 1, 5, 0, 0)
    records = [
        {
            "record_type": "snapshot",
            "group_id": "demo-group",
            "group_name": "周末活动群",
            "captured_at_ms": captured,
            "member_count": 4,
            "completeness": "complete",
            "members": [
                {"external_id": "member-a", "display_name": "甲"},
                {"external_id": "member-b", "display_name": "乙"},
                {"external_id": "member-c", "display_name": "丙"},
                {"external_id": "member-d", "display_name": "丁"},
            ],
        },
        _message("m1", "member-a", "甲", at(2026, 1, 5, 10, 0), "周末一起去爬山吗"),
        _message("m2", "member-b", "乙", at(2026, 1, 5, 10, 1), "好啊，周六见", mentions=["member-a"]),
        _message("m3", "member-a", "甲", at(2026, 1, 5, 10, 2), "那周六早上见", reply_to="m2"),
        _message("m4", "member-c", "丙", at(2026, 1, 5, 10, 5), "我也可以"),
        _message("m5", "member-a", "甲", at(2026, 1, 5, 11, 0), "记得带水 🙂"),
        _message("m6", None, "", at(2026, 1, 5, 11, 1), "甲邀请丁加入群聊", message_type="system"),
        _message("m7", "member-b", "乙", at(2026, 1, 6, 9, 0), "周六天气不错 hello"),
        _message("m8", "member-a", "甲", at(2026, 1, 6, 9, 30), "太好了", reply_to="m7"),
        _message(
            "m9",
            "member-c",
            "丙",
            at(2026, 1, 6, 12, 0),
            "",
            message_type="image",
            attachment={"kind": "image", "availability": "unknown"},
        ),
        _message("m10", "member-a", "甲", at(2026, 1, 7, 15, 0), "集合地点在山脚 https://example.com/x 价格100"),
        _message("m11", "member-b", "乙", at(2026, 1, 7, 15, 0), "收到"),
        _message("m12", "member-c", "丙", at(2026, 1, 7, 15, 0), "收到"),
        {
            "record_type": "snapshot",
            "group_id": "reading-group",
            "group_name": "读书群",
            "captured_at_ms": captured,
            "member_count": 2,
            "completeness": "complete",
            "members": [
                {"external_id": "member-a", "display_name": "甲"},
                {"external_id": "member-e", "display_name": "戊"},
            ],
        },
        _message("r1", "member-e", "戊", at(2026, 1, 5, 20, 0), "今晚读书", group_id="reading-group", group_name="读书群"),
        _message("r2", "member-a", "甲", at(2026, 1, 5, 20, 10), "周末读书计划", group_id="reading-group", group_name="读书群"),
        _message(
            "s1",
            "member-x",
            "某",
            at(2026, 1, 5, 21, 0),
            SECRET_TEXT,
            group_id="secret-group",
            group_name="未授权群",
        ),
    ]
    return {
        "records": records,
        "authorize_groups": ["demo-group", "reading-group"],
        "secret_text": SECRET_TEXT,
    }
