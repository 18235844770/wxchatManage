from __future__ import annotations

from datetime import date, datetime, timedelta


WEEKDAY_LABELS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def date_strings(start: date, end: date) -> list[str]:
    days: list[str] = []
    cursor = start
    while cursor < end:
        days.append(cursor.isoformat())
        cursor += timedelta(days=1)
    return days


def empty_heatmap() -> list[list[int]]:
    return [[0 for _ in range(24)] for _ in range(7)]


def competition_ranks(items: list[dict], key: str = "messages") -> None:
    items.sort(key=lambda item: (-item.get(key, 0), item.get("external_id") or ""))
    last_value = None
    last_rank = 0
    for index, item in enumerate(items, start=1):
        value = item.get(key, 0)
        if value != last_value:
            last_rank = index
            last_value = value
        item["rank"] = last_rank


def rate_payload(
    *,
    value: float | None,
    numerator: int | None,
    denominator: int | None,
    basis: str,
    reliable: bool,
    reason: str | None,
    label: str,
    partial: bool = False,
) -> dict:
    return {
        "value": value,
        "numerator": numerator,
        "denominator": denominator,
        "basis": basis,
        "reliable": reliable,
        "reason": reason,
        "label": label,
        "partial": partial,
    }


def unknown_rate(reason: str, label: str, numerator: int | None = None, denominator: int | None = None) -> dict:
    return rate_payload(
        value=None,
        numerator=numerator,
        denominator=denominator,
        basis="unknown" if reason != "membership_changed" else "mixed",
        reliable=False,
        reason=reason,
        label=label,
    )


def activity_rate(
    active: int,
    snapshots: list[dict],
    start: date,
    end: date,
    *,
    stored_messages: int,
    range_within_span: bool,
) -> dict:
    """snapshots: captured_date, member_count, completeness, captured_at."""

    def as_date(value: date | datetime | str) -> date:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return date.fromisoformat(str(value)[:10])

    snapshots = [{**item, "captured_date": as_date(item["captured_date"])} for item in snapshots]
    if stored_messages == 0 and not range_within_span:
        return unknown_rate("no_coverage", "该范围没有已导入数据，活跃率未知", numerator=0)

    complete = [
        item
        for item in snapshots
        if item["completeness"] in {"complete", "reliable"} and item["captured_date"] < end
    ]
    current = [
        item
        for item in snapshots
        if item["completeness"] == "current_roster" and item["captured_date"] < end
    ]
    complete.sort(key=lambda item: item["captured_at"])
    current.sort(key=lambda item: item["captured_at"])

    partial = not range_within_span
    partial_note = "；所选范围超出已入库区间，数值只基于已入库消息" if partial else ""

    if complete:
        in_window = [item for item in complete if item["captured_date"] >= start]
        if in_window:
            counts = {item["member_count"] for item in in_window}
            if len(counts) != 1:
                return unknown_rate("membership_changed", "周期内成员快照不一致，活跃率未知", numerator=active)
            denominator = in_window[-1]["member_count"]
            label = "按周期内一致的完整成员快照计算" + partial_note
        else:
            denominator = complete[-1]["member_count"]
            label = "按区间开始前最近的完整成员快照计算" + partial_note
        basis = "snapshot"
        reliable = not partial
    elif current:
        denominator = current[-1]["member_count"]
        basis = "current_roster"
        reliable = False
        label = "缺少历史快照，以下按当前名单估算，不能当作当时的活跃率" + partial_note
    else:
        return unknown_rate("unknown", "缺少可靠成员总数，活跃率未知", numerator=active)

    if denominator == 0:
        return unknown_rate("denominator_zero", "成员总数为 0，活跃率未知", numerator=active, denominator=0)
    return rate_payload(
        value=active / denominator,
        numerator=active,
        denominator=denominator,
        basis=basis,
        reliable=reliable,
        reason=None,
        label=label,
        partial=partial,
    )


def period_change(current: int, previous: int) -> dict:
    if previous == 0:
        return {
            "value": None,
            "current": current,
            "previous": previous,
            "reason": "incalculable",
            "label": "前一周期消息数为 0，环比不可计算",
        }
    return {
        "value": (current - previous) / previous,
        "current": current,
        "previous": previous,
        "reason": None,
        "label": "与前一等长周期相比",
    }


def silence_stats(timestamps: list[int], threshold_ms: int) -> dict:
    gaps = [right - left for left, right in zip(timestamps, timestamps[1:])]
    return {
        "note": "冷场时长是相邻有效消息的时间间隔，不代表成员离线。",
        "gap_count": len(gaps),
        "max_ms": max(gaps) if gaps else None,
        "mean_ms": (sum(gaps) / len(gaps)) if gaps else None,
        "long_gap_count": sum(1 for gap in gaps if gap >= threshold_ms),
        "threshold_ms": threshold_ms,
    }


def discussion_segments(rows: list[dict], gap_ms: int) -> list[dict]:
    """rows sorted by time: sent_at_ms, sender_member_id."""
    if not rows:
        return []
    groups: list[list[dict]] = [[rows[0]]]
    for row in rows[1:]:
        if row["sent_at_ms"] - groups[-1][-1]["sent_at_ms"] > gap_ms:
            groups.append([row])
        else:
            groups[-1].append(row)
    segments = []
    for chunk in groups:
        participants = {item["sender_member_id"] for item in chunk if item.get("sender_member_id")}
        segments.append(
            {
                "start_ms": chunk[0]["sent_at_ms"],
                "end_ms": chunk[-1]["sent_at_ms"],
                "duration_ms": chunk[-1]["sent_at_ms"] - chunk[0]["sent_at_ms"],
                "messages": len(chunk),
                "participants": len(participants),
            }
        )
    return segments
