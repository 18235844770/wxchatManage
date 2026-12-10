from __future__ import annotations

import csv
import html
import io
import json
from datetime import date

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.tables import ChatGroup, Member, Message
from app.modules.statistics.service import group_stats, member_stats
from app.repositories.store import audit


def sanitize_cell(value) -> str:
    text = "" if value is None else str(value)
    if text[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + text
    return text


def _aliases(members: list[dict], personal: bool) -> dict[str, str]:
    if personal:
        return {item["member_id"]: item["display_name"] for item in members}
    ordered = sorted(members, key=lambda item: item["member_id"])
    return {item["member_id"]: f"成员{index}" for index, item in enumerate(ordered, start=1)}


def build_export(db: Session, group: ChatGroup, kind: str, fmt: str, start: date, end: date, personal: bool) -> tuple[str, bytes, str]:
    if fmt not in {"csv", "xlsx", "html", "json"}:
        raise AppError("validation_error", "不支持的导出格式", 422)
    if kind not in {"summary", "messages"}:
        raise AppError("validation_error", "不支持的导出内容", 422)
    if kind == "messages" and not personal:
        raise AppError("personal_detail_required", "导出消息明细需要明确确认", 403)
    stats = group_stats(db, group, start, end)
    people = member_stats(db, group, start, end)["members"]
    names = _aliases(people, personal)
    if kind == "summary":
        rows = [
            {
                "成员": names.get(item["member_id"], "未知"),
                "消息数": item["messages"],
                "占比": item["share"],
                "活跃天数": item["active_days"],
                "平均文本长度": item["avg_text_length"],
            }
            for item in people
        ]
        meta = {
            "messages": stats["totals"]["messages"],
            "active_members": stats["totals"]["active_members"],
            "activity_rate": stats["activity_rate"],
            "timezone": stats["range"]["timezone"],
            "algorithm_version": stats["algorithm_version"],
        }
    else:
        records = db.scalars(
            select(Message)
            .where(
                Message.group_id == group.id,
                Message.local_date >= start.isoformat(),
                Message.local_date < end.isoformat(),
            )
            .order_by(Message.sent_at_ms, Message.external_id)
        ).all()
        rows = []
        for record in records:
            sender = db.get(Member, record.sender_member_id) if record.sender_member_id else None
            label = names.get(record.sender_member_id, "系统") if sender else "系统"
            rows.append(
                {
                    "时间毫秒": record.sent_at_ms,
                    "本地日期": record.local_date,
                    "发送者": label,
                    "类型": record.type,
                    "正文": record.text,
                }
            )
        meta = {"count": len(rows), "personal_detail": True}
    filename = f"{group.external_id}-{kind}.{fmt if fmt != 'xlsx' else 'xlsx'}"
    audit(db, "export.create", "ok", group.id, detail=f"{kind}:{fmt}")
    db.commit()
    if fmt == "json":
        payload = {"meta": meta, "rows": [{key: _json_value(value) for key, value in row.items()} for row in rows]}
        return filename, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"), "application/json"
    if fmt == "csv":
        return filename, _csv(rows), "text/csv; charset=utf-8"
    if fmt == "xlsx":
        return filename, _xlsx(rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return filename, _html(group.name, meta, rows), "text/html; charset=utf-8"


def _json_value(value):
    if isinstance(value, str):
        return sanitize_cell(value) if False else value
    return value


def _csv(rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    if not rows:
        return b"\xef\xbb\xbf"
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    for row in rows:
        writer.writerow({key: value if isinstance(value, (int, float)) or value is None else sanitize_cell(value) for key, value in row.items()})
    return buffer.getvalue().encode("utf-8-sig")


def _xlsx(rows: list[dict]) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "export"
    if rows:
        headers = list(rows[0].keys())
        sheet.append(headers)
        for row in rows:
            values = []
            for key in headers:
                value = row[key]
                if isinstance(value, str):
                    values.append(sanitize_cell(value))
                else:
                    values.append(value)
            sheet.append(values)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _html(title: str, meta: dict, rows: list[dict]) -> bytes:
    head = "".join(f"<th>{html.escape(key)}</th>" for key in (rows[0].keys() if rows else []))
    body = []
    for row in rows:
        cells = "".join(
            f"<td>{html.escape('' if value is None else str(sanitize_cell(value) if isinstance(value, str) else value))}</td>"
            for value in row.values()
        )
        body.append(f"<tr>{cells}</tr>")
    rate = meta.get("activity_rate") or {}
    document = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>{html.escape(title)}</title></head>
<body><h1>{html.escape(title)}</h1><p>{html.escape(str(rate.get('label') or ''))}</p>
<table border="1"><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>
<p>导出内容已转义。统计不推断个人特征。</p></body></html>"""
    return document.encode("utf-8")
