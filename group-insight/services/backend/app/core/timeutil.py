from __future__ import annotations

import ipaddress
import socket
from datetime import date, datetime, time, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from app.core.errors import AppError


def now_ms() -> int:
    return int(datetime.now(tz=ZoneInfo("UTC")).timestamp() * 1000)


def local_parts(sent_at_ms: int, tz_name: str) -> tuple[str, int, int]:
    dt = datetime.fromtimestamp(sent_at_ms / 1000, ZoneInfo(tz_name))
    return dt.date().isoformat(), dt.hour, dt.weekday()


def parse_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except ValueError as exc:
        raise AppError("validation_error", f"{field} 不是有效日期", 422) from exc


def default_range(tz_name: str) -> tuple[date, date]:
    today = datetime.now(tz=ZoneInfo(tz_name)).date()
    return today - timedelta(days=6), today + timedelta(days=1)


def resolve_range(start: str | None, end: str | None, tz_name: str) -> tuple[date, date]:
    if start is None and end is None:
        return default_range(tz_name)
    if not start or not end:
        raise AppError("validation_error", "开始和结束日期需要同时提供", 422)
    start_d = parse_date(start, "start")
    end_d = parse_date(end, "end")
    if start_d >= end_d:
        raise AppError("validation_error", "日期区间必须左闭右开，结束日期要晚于开始日期", 422)
    if (end_d - start_d).days > 3660:
        raise AppError("validation_error", "日期区间过长", 422)
    return start_d, end_d


def inclusive_end(start: date, end_exclusive: date) -> date:
    return end_exclusive - timedelta(days=1)


def parse_hhmm(value: str) -> time | None:
    if not value:
        return None
    try:
        hour, minute = value.split(":")
        return time(int(hour), int(minute))
    except (ValueError, TypeError) as exc:
        raise AppError("validation_error", "静默时段格式应为 HH:MM", 422) from exc


def in_quiet_hours(moment: datetime, start: str, end: str) -> bool:
    start_t = parse_hhmm(start) if start else None
    end_t = parse_hhmm(end) if end else None
    if start_t is None or end_t is None or start_t == end_t:
        return False
    current = moment.timetz().replace(tzinfo=None)
    if start_t < end_t:
        return start_t <= current < end_t
    return current >= start_t or current < end_t


def is_loopback_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    if parsed.username or parsed.password:
        return False
    host = parsed.hostname
    if host is None:
        return False
    if host == "localhost":
        try:
            infos = socket.getaddrinfo(host, parsed.port or 80, type=socket.SOCK_STREAM)
        except socket.gaierror:
            return False
        ips = {item[4][0] for item in infos}
        return bool(ips) and all(ipaddress.ip_address(ip).is_loopback for ip in ips)
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
