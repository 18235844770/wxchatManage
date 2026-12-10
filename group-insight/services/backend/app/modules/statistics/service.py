from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import and_, case, delete, func, select
from sqlalchemy.orm import Session

from app.core.constants import GRAPH_ALGO, STATS_ALGO
from app.core.timeutil import local_parts
from app.models.tables import (
    ChatGroup,
    DirtyDate,
    GroupDailyStat,
    GroupMember,
    InteractionEdge,
    Member,
    MemberDailyStat,
    MembershipSnapshot,
    Message,
    MessageMention,
    WordDailyStat,
)
from app.modules.statistics.metrics import (
    WEEKDAY_LABELS,
    activity_rate,
    date_strings,
    discussion_segments,
    empty_heatmap,
    period_change,
    silence_stats,
)
from app.modules.words.service import bigrams, tokenize, word_config_from_settings
from app.repositories.store import authorized_groups, setting, timezone_name

URL_RE = re.compile(r"https?://[^\s<>\"']+")


def mark_dirty(db: Session, group_id: str, local_date: str | None) -> None:
    if not local_date:
        return
    if db.get(DirtyDate, (group_id, local_date)) is not None:
        return
    for obj in db.new:
        if isinstance(obj, DirtyDate) and obj.group_id == group_id and obj.local_date == local_date:
            return
    db.add(DirtyDate(group_id=group_id, local_date=local_date))


def mark_group_dirty(db: Session, group_id: str) -> None:
    dates = db.scalars(select(Message.local_date).where(Message.group_id == group_id).distinct()).all()
    for local_date in dates:
        mark_dirty(db, group_id, local_date)


def _word_config(db: Session) -> dict:
    keys = ["extra_stopwords", "user_dict", "filter_noise", "min_token_len"]
    return word_config_from_settings({key: setting(db, key) for key in keys})


def _latest_snapshot_for_day(snapshots: list[MembershipSnapshot], day: str, tz_name: str):
    chosen = None
    for snap in snapshots:
        snap_day, _, _ = local_parts(snap.captured_at, tz_name)
        if snap_day <= day and (chosen is None or snap.captured_at >= chosen.captured_at):
            chosen = snap
    return chosen


def rebuild_group_dates(db: Session, group_id: str, dates: set[str]) -> None:
    if not dates:
        return
    tz_name = timezone_name(db)
    config = _word_config(db)
    group = db.get(ChatGroup, group_id)
    if group is None:
        return
    messages = list(
        db.scalars(select(Message).where(Message.group_id == group_id, Message.local_date.in_(dates))).all()
    )
    message_ids = [item.id for item in messages]
    db.execute(delete(GroupDailyStat).where(GroupDailyStat.group_id == group_id, GroupDailyStat.local_date.in_(dates)))
    db.execute(delete(MemberDailyStat).where(MemberDailyStat.group_id == group_id, MemberDailyStat.local_date.in_(dates)))
    db.execute(delete(WordDailyStat).where(WordDailyStat.group_id == group_id, WordDailyStat.local_date.in_(dates)))
    db.execute(delete(InteractionEdge).where(InteractionEdge.group_id == group_id, InteractionEdge.date_bucket.in_(dates)))
    if message_ids:
        db.execute(delete(MessageMention).where(MessageMention.message_id.in_(message_ids)))

    members = list(db.scalars(select(Member).where(Member.source_id == group.source_id)).all())
    by_external = {member.external_id: member.id for member in members}
    reply_rows = db.execute(
        select(Message.external_id, Message.sender_member_id).where(Message.group_id == group_id)
    ).all()
    reply_sender = {external_id: sender_id for external_id, sender_id in reply_rows}
    snapshots = list(
        db.scalars(
            select(MembershipSnapshot)
            .where(MembershipSnapshot.group_id == group_id)
            .order_by(MembershipSnapshot.captured_at)
        ).all()
    )
    by_date: dict[str, list[Message]] = defaultdict(list)
    for message in messages:
        by_date[message.local_date].append(message)

    for day in dates:
        day_messages = by_date.get(day, [])
        valid = [item for item in day_messages if item.type != "system"]
        senders = {item.sender_member_id for item in valid if item.sender_member_id}
        text_messages = [item for item in valid if item.type == "text" and item.text.strip()]
        snap = _latest_snapshot_for_day(snapshots, day, tz_name)
        denominator = None
        basis = "unknown"
        if snap is not None:
            if snap.completeness in {"complete", "reliable"}:
                denominator = snap.member_count
                basis = "snapshot"
            elif snap.completeness == "current_roster":
                denominator = snap.member_count
                basis = "current_roster"
        db.add(
            GroupDailyStat(
                group_id=group_id,
                local_date=day,
                messages=len(valid),
                active_members=len(senders),
                denominator=denominator,
                denominator_basis=basis,
                text_chars=sum(len(item.text) for item in text_messages),
                text_messages=len(text_messages),
                algorithm_version=STATS_ALGO,
            )
        )
        per_member: dict[str, dict] = defaultdict(lambda: {"messages": 0, "text_chars": 0, "text_messages": 0, "mentions": 0, "replies": 0})
        word_counts: dict[tuple[str, int], int] = defaultdict(int)
        edge_counts: dict[tuple[str, str, str], int] = defaultdict(int)
        for message in valid:
            sender = message.sender_member_id
            if sender:
                bucket = per_member[sender]
                bucket["messages"] += 1
                if message.type == "text" and message.text.strip():
                    bucket["text_chars"] += len(message.text)
                    bucket["text_messages"] += 1
                    tokens = tokenize(message.text, extra_stopwords=config["extra_stopwords"], user_words=config["user_words"], min_len=config["min_len"], filter_noise=config["filter_noise"])
                    for token in tokens:
                        word_counts[(token, 1)] += 1
                    for token in bigrams(tokens):
                        word_counts[(token, 2)] += 1
            if sender and message.reply_to_external_id:
                target = reply_sender.get(message.reply_to_external_id)
                if target and target != sender:
                    edge_counts[(sender, target, "reply")] += 1
                    per_member[sender]["replies"] += 1
            for external_id in dict.fromkeys(message.mention_externals or []):
                target = by_external.get(external_id)
                if not sender or not target or target == sender:
                    continue
                db.add(MessageMention(message_id=message.id, member_id=target))
                edge_counts[(sender, target, "mention")] += 1
                per_member[sender]["mentions"] += 1
        for member_id, bucket in per_member.items():
            db.add(
                MemberDailyStat(
                    group_id=group_id,
                    member_id=member_id,
                    local_date=day,
                    messages=bucket["messages"],
                    text_chars=bucket["text_chars"],
                    text_messages=bucket["text_messages"],
                    mentions=bucket["mentions"],
                    replies=bucket["replies"],
                )
            )
        for (token, n), count in word_counts.items():
            db.add(
                WordDailyStat(
                    group_id=group_id,
                    local_date=day,
                    token=token[:80],
                    n=n,
                    count=count,
                    tokenizer_version=config["tokenizer_version"],
                )
            )
        for (source, target, edge_type), count in edge_counts.items():
            db.add(
                InteractionEdge(
                    group_id=group_id,
                    from_member_id=source,
                    to_member_id=target,
                    date_bucket=day,
                    type=edge_type,
                    count=count,
                    algorithm_version=GRAPH_ALGO,
                )
            )
    db.execute(delete(DirtyDate).where(DirtyDate.group_id == group_id, DirtyDate.local_date.in_(dates)))


def ensure_fresh(db: Session, group_id: str | None = None) -> None:
    stmt = select(DirtyDate)
    if group_id:
        stmt = stmt.where(DirtyDate.group_id == group_id)
    rows = list(db.scalars(stmt).all())
    grouped: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        grouped[row.group_id].add(row.local_date)
    for gid, dates in grouped.items():
        rebuild_group_dates(db, gid, dates)
    if grouped:
        db.commit()


def recompute_local_times(db: Session) -> None:
    tz_name = timezone_name(db)
    messages = list(db.scalars(select(Message)).all())
    touched: dict[str, set[str]] = defaultdict(set)
    for message in messages:
        touched[message.group_id].add(message.local_date)
        local_date, hour, weekday = local_parts(message.sent_at_ms, tz_name)
        message.local_date = local_date
        message.local_hour = hour
        message.local_weekday = weekday
        touched[message.group_id].add(local_date)
    for group_id, dates in touched.items():
        for local_date in dates:
            mark_dirty(db, group_id, local_date)
    db.commit()
    ensure_fresh(db)


def _count_messages(db: Session, group_ids: list[str], start: date, end: date) -> int:
    if not group_ids:
        return 0
    return int(
        db.scalar(
            select(func.count())
            .select_from(Message)
            .where(
                Message.group_id.in_(group_ids),
                Message.type != "system",
                Message.local_date >= start.isoformat(),
                Message.local_date < end.isoformat(),
            )
        )
        or 0
    )


def _snapshots(db: Session, group_id: str, tz_name: str) -> list[dict]:
    rows = db.scalars(select(MembershipSnapshot).where(MembershipSnapshot.group_id == group_id)).all()
    payload = []
    for row in rows:
        captured_date, _, _ = local_parts(row.captured_at, tz_name)
        payload.append(
            {
                "captured_date": date.fromisoformat(captured_date),
                "captured_at": row.captured_at,
                "member_count": row.member_count,
                "completeness": row.completeness,
            }
        )
    return payload


def _span(db: Session, group_id: str) -> dict:
    row = db.execute(
        select(func.min(Message.sent_at_ms), func.max(Message.sent_at_ms), func.min(Message.local_date), func.max(Message.local_date)).where(
            Message.group_id == group_id
        )
    ).one()
    return {
        "start_ms": row[0],
        "end_ms": row[1],
        "start_date": row[2],
        "end_date": row[3],
        "gap_detection": "not_available",
        "note": "覆盖范围是已入库消息的最早和最晚时间，不能证明区间内没有缺失。",
    }


def _within_span(span: dict, start: date, end: date) -> bool:
    if not span["start_date"] or not span["end_date"]:
        return False
    last_day = (end - timedelta(days=1)).isoformat()
    return span["start_date"] <= start.isoformat() and span["end_date"] >= last_day


def _active_members(db: Session, group_id: str, start: date, end: date) -> int:
    return int(
        db.scalar(
            select(func.count(func.distinct(Message.sender_member_id))).where(
                Message.group_id == group_id,
                Message.type != "system",
                Message.sender_member_id.is_not(None),
                Message.local_date >= start.isoformat(),
                Message.local_date < end.isoformat(),
            )
        )
        or 0
    )


def group_activity_rate(db: Session, group: ChatGroup, start: date, end: date, tz_name: str) -> dict:
    stored = _count_messages(db, [group.id], start, end)
    span = _span(db, group.id)
    return activity_rate(
        _active_members(db, group.id, start, end),
        _snapshots(db, group.id, tz_name),
        start,
        end,
        stored_messages=stored,
        range_within_span=_within_span(span, start, end),
    )


def overview(db: Session, start: date, end: date) -> dict:
    ensure_fresh(db)
    tz_name = timezone_name(db)
    groups = authorized_groups(db)
    ids = [group.id for group in groups]
    total = _count_messages(db, ids, start, end)
    days = date_strings(start, end)
    trend_map = {day: {"date": day, "messages": 0, "active_members": 0} for day in days}
    if ids:
        rows = db.execute(
            select(Message.local_date, func.count(), func.count(func.distinct(Message.sender_member_id)))
            .where(
                Message.group_id.in_(ids),
                Message.type != "system",
                Message.local_date >= start.isoformat(),
                Message.local_date < end.isoformat(),
            )
            .group_by(Message.local_date)
        ).all()
        for local_date, messages, active in rows:
            if local_date in trend_map:
                trend_map[local_date] = {"date": local_date, "messages": messages, "active_members": active}
    active_members = 0
    active_groups = 0
    if ids:
        active_members = int(
            db.scalar(
                select(func.count(func.distinct(Message.sender_member_id))).where(
                    Message.group_id.in_(ids),
                    Message.type != "system",
                    Message.sender_member_id.is_not(None),
                    Message.local_date >= start.isoformat(),
                    Message.local_date < end.isoformat(),
                )
            )
            or 0
        )
        active_groups = int(
            db.scalar(
                select(func.count(func.distinct(Message.group_id))).where(
                    Message.group_id.in_(ids),
                    Message.type != "system",
                    Message.local_date >= start.isoformat(),
                    Message.local_date < end.isoformat(),
                )
            )
            or 0
        )
    previous_start = start - timedelta(days=len(days))
    previous = _count_messages(db, ids, previous_start, start)
    ranks = []
    for group in groups:
        messages = _count_messages(db, [group.id], start, end)
        ranks.append(
            {
                "group_id": group.id,
                "name": group.name,
                "external_id": group.external_id,
                "messages": messages,
                "active_members": _active_members(db, group.id, start, end),
                "activity_rate": group_activity_rate(db, group, start, end, tz_name),
            }
        )
    ranks.sort(key=lambda item: (-item["messages"], item["name"]))
    return {
        "range": {"start": start.isoformat(), "end": end.isoformat(), "timezone": tz_name, "closed_open": True},
        "algorithm_version": STATS_ALGO,
        "totals": {
            "messages": total,
            "active_groups": active_groups,
            "active_members": active_members,
            "daily_average": (total / len(days)) if days else None,
            "calendar_days": len(days),
        },
        "pop": period_change(total, previous),
        "trend": [trend_map[day] for day in days],
        "group_rank": ranks,
        "notes": [
            "消息总量默认不含系统消息。",
            "活跃成员是时间范围内至少发送过一条有效消息的不同成员。",
            "日均消息按所选日历天数计算，包含没有消息的日期。",
        ],
    }


def _member_rows(db: Session, group_id: str, start: date, end: date) -> list[dict]:
    text_case = and_(Message.type == "text", func.trim(Message.text) != "")
    rows = db.execute(
        select(
            Message.sender_member_id,
            func.count(),
            func.sum(case((text_case, func.length(Message.text)), else_=0)),
            func.sum(case((text_case, 1), else_=0)),
            func.count(func.distinct(Message.local_date)),
            func.min(Message.sent_at_ms),
            func.max(Message.sent_at_ms),
        )
        .where(
            Message.group_id == group_id,
            Message.type != "system",
            Message.sender_member_id.is_not(None),
            Message.local_date >= start.isoformat(),
            Message.local_date < end.isoformat(),
        )
        .group_by(Message.sender_member_id)
    ).all()
    daily = db.execute(
        select(
            MemberDailyStat.member_id,
            func.sum(MemberDailyStat.mentions),
            func.sum(MemberDailyStat.replies),
            func.sum(MemberDailyStat.text_chars),
            func.sum(MemberDailyStat.text_messages),
        )
        .where(
            MemberDailyStat.group_id == group_id,
            MemberDailyStat.local_date >= start.isoformat(),
            MemberDailyStat.local_date < end.isoformat(),
        )
        .group_by(MemberDailyStat.member_id)
    ).all()
    extra = {member_id: (mentions or 0, replies or 0, chars or 0, texts or 0) for member_id, mentions, replies, chars, texts in daily}
    members = {
        member.id: member
        for member in db.scalars(
            select(Member).join(GroupMember, GroupMember.member_id == Member.id).where(GroupMember.group_id == group_id)
        ).all()
    }
    payload = []
    seen = set()
    total_messages = _count_messages(db, [group_id], start, end)
    for member_id, messages, _sql_chars, _sql_texts, active_days, first_at, last_at in rows:
        member = db.get(Member, member_id)
        if member is None:
            continue
        mentions, replies, chars, texts = extra.get(member_id, (0, 0, 0, 0))
        payload.append(
            {
                "member_id": member_id,
                "external_id": member.external_id,
                "display_name": member.display_name or member.external_id,
                "messages": int(messages),
                "share": (messages / total_messages) if total_messages else None,
                "active_days": int(active_days or 0),
                "first_sent_at": first_at,
                "last_sent_at": last_at,
                "avg_text_length": (chars / texts) if texts else None,
                "text_chars": int(chars),
                "text_messages": int(texts),
                "mentions": int(mentions),
                "replies": int(replies),
            }
        )
        seen.add(member_id)
    for member_id, member in members.items():
        if member_id in seen:
            continue
        payload.append(
            {
                "member_id": member_id,
                "external_id": member.external_id,
                "display_name": member.display_name or member.external_id,
                "messages": 0,
                "share": 0 if total_messages else None,
                "active_days": 0,
                "first_sent_at": None,
                "last_sent_at": None,
                "avg_text_length": None,
                "text_chars": 0,
                "text_messages": 0,
                "mentions": 0,
                "replies": 0,
            }
        )
    from app.modules.statistics.metrics import competition_ranks

    competition_ranks(payload)
    return payload


def heatmap(db: Session, group_id: str, start: date, end: date) -> dict:
    ensure_fresh(db, group_id)
    matrix = empty_heatmap()
    rows = db.execute(
        select(Message.local_weekday, Message.local_hour, func.count())
        .where(
            Message.group_id == group_id,
            Message.type != "system",
            Message.local_date >= start.isoformat(),
            Message.local_date < end.isoformat(),
        )
        .group_by(Message.local_weekday, Message.local_hour)
    ).all()
    for weekday, hour, count in rows:
        if 0 <= weekday <= 6 and 0 <= hour <= 23:
            matrix[weekday][hour] = int(count)
    return {
        "weekday_labels": WEEKDAY_LABELS,
        "hours": list(range(24)),
        "matrix": matrix,
        "timezone": timezone_name(db),
        "algorithm_version": STATS_ALGO,
        "note": "按配置时区的星期和小时计数，空档补零。系统消息不计入。",
    }


def word_stats(db: Session, group_id: str, start: date, end: date, limit: int = 50, n: int = 1) -> dict:
    ensure_fresh(db, group_id)
    rows = db.execute(
        select(WordDailyStat.token, func.sum(WordDailyStat.count))
        .where(
            WordDailyStat.group_id == group_id,
            WordDailyStat.n == n,
            WordDailyStat.local_date >= start.isoformat(),
            WordDailyStat.local_date < end.isoformat(),
        )
        .group_by(WordDailyStat.token)
        .order_by(func.sum(WordDailyStat.count).desc(), WordDailyStat.token)
        .limit(limit)
    ).all()
    tokens = [{"token": token, "count": int(count), "n": n} for token, count in rows]
    top = [item["token"] for item in tokens[:5]]
    trend = []
    if top:
        trend_rows = db.execute(
            select(WordDailyStat.local_date, WordDailyStat.token, func.sum(WordDailyStat.count))
            .where(
                WordDailyStat.group_id == group_id,
                WordDailyStat.n == n,
                WordDailyStat.token.in_(top),
                WordDailyStat.local_date >= start.isoformat(),
                WordDailyStat.local_date < end.isoformat(),
            )
            .group_by(WordDailyStat.local_date, WordDailyStat.token)
            .order_by(WordDailyStat.local_date)
        ).all()
        trend = [{"date": day, "token": token, "count": int(count)} for day, token, count in trend_rows]
    return {
        "tokens": tokens,
        "trend": trend,
        "tokenizer_version": word_config_from_settings({})["tokenizer_version"],
        "algorithm_version": STATS_ALGO,
        "note": "词频来自分词、停用词和噪声过滤，不是语义总结。",
    }


def group_stats(db: Session, group: ChatGroup, start: date, end: date) -> dict:
    ensure_fresh(db, group.id)
    tz_name = timezone_name(db)
    messages = _count_messages(db, [group.id], start, end)
    days = date_strings(start, end)
    trend_rows = db.scalars(
        select(GroupDailyStat).where(
            GroupDailyStat.group_id == group.id,
            GroupDailyStat.local_date >= start.isoformat(),
            GroupDailyStat.local_date < end.isoformat(),
        )
    ).all()
    trend_map = {row.local_date: row for row in trend_rows}
    trend = []
    for day in days:
        row = trend_map.get(day)
        trend.append(
            {
                "date": day,
                "messages": row.messages if row else 0,
                "active_members": row.active_members if row else 0,
            }
        )
    type_rows = db.execute(
        select(Message.type, func.count())
        .where(Message.group_id == group.id, Message.local_date >= start.isoformat(), Message.local_date < end.isoformat())
        .group_by(Message.type)
    ).all()
    timed = db.execute(
        select(Message.sent_at_ms, Message.sender_member_id, Message.external_id)
        .where(
            Message.group_id == group.id,
            Message.type != "system",
            Message.local_date >= start.isoformat(),
            Message.local_date < end.isoformat(),
        )
        .order_by(Message.sent_at_ms, Message.external_id)
    ).all()
    gap_minutes = int(setting(db, "segment_gap_minutes") or 15)
    silence_minutes = int(setting(db, "silence_gap_minutes") or 30)
    segment_rows = [
        {"sent_at_ms": sent_at, "sender_member_id": sender}
        for sent_at, sender, _external in timed
    ]
    span = _span(db, group.id)
    previous_start = start - timedelta(days=len(days))
    text_row = db.execute(
        select(func.sum(GroupDailyStat.text_chars), func.sum(GroupDailyStat.text_messages)).where(
            GroupDailyStat.group_id == group.id,
            GroupDailyStat.local_date >= start.isoformat(),
            GroupDailyStat.local_date < end.isoformat(),
        )
    ).one()
    chars = int(text_row[0] or 0)
    texts = int(text_row[1] or 0)
    links = []
    link_rows = db.execute(
        select(Message.id, Message.text).where(
            Message.group_id == group.id,
            Message.local_date >= start.isoformat(),
            Message.local_date < end.isoformat(),
            Message.text.like("%http%"),
        )
    ).all()
    for message_id, text in link_rows:
        for url in URL_RE.findall(text or "")[:5]:
            if len(links) < 50:
                links.append({"message_id": message_id, "url": url})
    return {
        "group_id": group.id,
        "name": group.name,
        "external_id": group.external_id,
        "range": {"start": start.isoformat(), "end": end.isoformat(), "timezone": tz_name, "closed_open": True},
        "algorithm_version": STATS_ALGO,
        "coverage": {**span, "range_within_imported_span": _within_span(span, start, end), "message_id_quality": "stable"},
        "totals": {
            "messages": messages,
            "active_members": _active_members(db, group.id, start, end),
            "daily_average": (messages / len(days)) if days else None,
            "calendar_days": len(days),
            "avg_text_length": (chars / texts) if texts else None,
        },
        "activity_rate": group_activity_rate(db, group, start, end, tz_name),
        "pop": period_change(messages, _count_messages(db, [group.id], previous_start, start)),
        "trend": trend,
        "type_distribution": [{"type": kind, "count": int(count)} for kind, count in type_rows],
        "silence": silence_stats([row[0] for row in timed], silence_minutes * 60 * 1000),
        "segments": discussion_segments(segment_rows, gap_minutes * 60 * 1000),
        "segment_note": "讨论片段只按时间间隔切开，不表示识别出了真实话题。",
        "resources": {
            "counts": {kind: int(count) for kind, count in type_rows if kind != "text"},
            "links": links,
            "note": "只索引已入库消息里的类型和链接文本，不下载附件。",
        },
        "cache_messages": sum(item["messages"] for item in trend),
    }


def member_stats(db: Session, group: ChatGroup, start: date, end: date) -> dict:
    ensure_fresh(db, group.id)
    return {
        "group_id": group.id,
        "range": {"start": start.isoformat(), "end": end.isoformat(), "timezone": timezone_name(db), "closed_open": True},
        "algorithm_version": STATS_ALGO,
        "tie_policy": "competition",
        "members": _member_rows(db, group.id, start, end),
        "note": "排名按有效消息数，相同数量使用竞赛名次。未发言不代表退群。",
    }


def compare_groups(db: Session, groups: list[ChatGroup], start: date, end: date) -> dict:
    ensure_fresh(db)
    tz_name = timezone_name(db)
    summaries = []
    member_sets = []
    token_maps = []
    complete = True
    for group in groups:
        messages = _count_messages(db, [group.id], start, end)
        days = date_strings(start, end)
        trend_rows = db.execute(
            select(Message.local_date, func.count())
            .where(
                Message.group_id == group.id,
                Message.type != "system",
                Message.local_date >= start.isoformat(),
                Message.local_date < end.isoformat(),
            )
            .group_by(Message.local_date)
        ).all()
        trend_map = {day: count for day, count in trend_rows}
        snaps = _snapshots(db, group.id, tz_name)
        if not any(item["completeness"] in {"complete", "reliable"} for item in snaps):
            complete = False
        members = db.execute(
            select(Member.source_id, Member.external_id, Member.display_name)
            .join(GroupMember, GroupMember.member_id == Member.id)
            .where(GroupMember.group_id == group.id)
        ).all()
        identities = {(source_id, external_id): display_name for source_id, external_id, display_name in members}
        member_sets.append(identities)
        words = word_stats(db, group.id, start, end, limit=100, n=1)
        token_maps.append({item["token"]: item["count"] for item in words["tokens"]})
        summaries.append(
            {
                "group_id": group.id,
                "name": group.name,
                "messages": messages,
                "active_members": _active_members(db, group.id, start, end),
                "daily_average": (messages / len(days)) if days else None,
                "activity_rate": group_activity_rate(db, group, start, end, tz_name),
                "trend": [{"date": day, "messages": int(trend_map.get(day, 0))} for day in days],
            }
        )
    if member_sets:
        shared_keys = set(member_sets[0])
        for identities in member_sets[1:]:
            shared_keys &= set(identities)
    else:
        shared_keys = set()
    common_members = [
        {
            "source_id": source_id,
            "external_id": external_id,
            "display_name": member_sets[0][(source_id, external_id)],
        }
        for source_id, external_id in sorted(shared_keys)
    ]
    shared_tokens = set(token_maps[0]) if token_maps else set()
    for token_map in token_maps[1:]:
        shared_tokens &= set(token_map)
    common_tokens = [
        {"token": token, "counts": {summaries[index]["group_id"]: token_maps[index].get(token, 0) for index in range(len(groups))}}
        for token in sorted(shared_tokens)
    ]
    return {
        "range": {"start": start.isoformat(), "end": end.isoformat(), "timezone": tz_name, "closed_open": True},
        "algorithm_version": STATS_ALGO,
        "groups": summaries,
        "common_members": common_members,
        "common_members_reliable": complete,
        "common_tokens": common_tokens,
        "notes": [
            "共同成员只按同一数据源内的稳定外部标识取交集，不按昵称猜测身份。",
            "共同词只反映分词后的表层重合，不是主题判断。",
        ],
    }
