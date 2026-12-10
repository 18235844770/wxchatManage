from __future__ import annotations

import csv
import json
import threading
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import data_dir
from app.core.db import SessionLocal, cancel_events, write_lock
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.timeutil import local_parts, now_ms
from app.events import bus
from app.models.tables import (
    ChatGroup,
    DataSource,
    GroupMember,
    Member,
    MembershipSnapshot,
    Message,
    MessageAttachment,
    Permission,
    SyncCheckpoint,
    SyncJob,
    new_id,
)
from app.modules.ingestion.chatlab import expand_import_line
from app.modules.ingestion.normalize import normalize_message, payload_hash
from app.modules.statistics.service import ensure_fresh, mark_dirty, mark_group_dirty
from app.modules.subscriptions.service import notify_messages
from app.modules.words.service import tokenize, word_config_from_settings
from app.repositories.store import audit, setting, timezone_name

BLANK_COUNTERS = {
    "received": 0,
    "inserted": 0,
    "updated": 0,
    "duplicated": 0,
    "errors": 0,
    "rejected_unauthorized": 0,
    "snapshots": 0,
}


def blank_counters() -> dict:
    return dict(BLANK_COUNTERS)


def imports_dir() -> Path:
    path = data_dir() / "imports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _inside(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    resolved.relative_to(root.resolve())
    return resolved


def get_or_create_source(db: Session, name: str) -> DataSource:
    source = db.scalar(select(DataSource).where(DataSource.kind == "file", DataSource.display_name == name))
    if source:
        return source
    source = DataSource(kind="file", display_name=name[:200], config={"contract": "group-insight-file-v1"}, enabled=True)
    db.add(source)
    db.flush()
    return source


def write_jsonl(job_id: str, records: list[dict]) -> Path:
    path = imports_dir() / f"{job_id}.jsonl"
    lines = [json.dumps(record, ensure_ascii=False) for record in records]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return path


def convert_upload(source: Path, dest: Path) -> None:
    raw = source.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    text_value = raw.decode("utf-8")
    stripped = text_value.lstrip()
    records: list[dict]
    if source.suffix.lower() == ".csv" or (stripped and not stripped.startswith(("{", "[")) and "external_id" in stripped.splitlines()[0]):
        reader = csv.DictReader(text_value.splitlines())
        if not reader.fieldnames or "external_id" not in reader.fieldnames:
            raise AppError("invalid_file", "CSV 缺少 external_id 列", 422)
        records = []
        for row in reader:
            if not any((value or "").strip() for value in row.values()):
                continue
            mentions = row.get("mentions") or ""
            records.append(
                {
                    "group_id": row.get("group_id") or row.get("group_external_id"),
                    "group_name": row.get("group_name") or "",
                    "external_id": row.get("external_id"),
                    "sender_id": row.get("sender_id") or "",
                    "sender_name": row.get("sender_name") or "",
                    "sent_at_ms": row.get("sent_at_ms"),
                    "type": row.get("type") or "text",
                    "text": row.get("text") or "",
                    "reply_to_external_id": row.get("reply_to_external_id") or None,
                    "mentions": [item for item in mentions.split(";") if item],
                }
            )
    else:
        parsed = None
        try:
            parsed = json.loads(text_value)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            records = [item for item in parsed if isinstance(item, dict)]
        elif isinstance(parsed, dict):
            body = parsed.get("records", [parsed])
            records = [item for item in body if isinstance(item, dict)]
        else:
            dest.write_text(text_value if text_value.endswith("\n") else text_value + "\n", encoding="utf-8")
            return
    dest.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8")


def create_job(
    db: Session,
    *,
    path: Path,
    authorize_groups: list[str],
    authorize_all: bool,
    notify: bool,
    source_name: str,
    stop_after: int | None = None,
    source: DataSource | None = None,
) -> SyncJob:
    source = source or get_or_create_source(db, source_name)
    job = SyncJob(
        source_id=source.id,
        mode="file_import",
        status="pending",
        counters=blank_counters(),
        file_path=str(path),
        authorize_groups=authorize_groups,
        authorize_all=authorize_all,
        notify=notify,
        stop_after=stop_after,
        cursor="0",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def launch_job(db: Session, job_id: str, wait: bool) -> SyncJob:
    if wait:
        run_import_job(db, job_id)
        return db.get(SyncJob, job_id)
    cancel_events[job_id] = threading.Event()

    def worker() -> None:
        session = SessionLocal()
        try:
            run_import_job(session, job_id)
        finally:
            session.close()
            cancel_events.pop(job_id, None)

    threading.Thread(target=worker, daemon=True).start()
    return db.get(SyncJob, job_id)


def request_cancel(db: Session, job_id: str) -> SyncJob:
    job = db.get(SyncJob, job_id)
    if job is None:
        raise AppError("not_found", "任务不存在", 404)
    if job.status in {"completed", "failed", "cancelled"}:
        raise AppError("invalid_state", "任务已结束", 409)
    event = cancel_events.get(job_id)
    if event:
        event.set()
    if job.status == "pending":
        job.status = "cancelled"
        job.ended_at = now_ms()
        job.error_code = "cancelled"
        db.commit()
    return job


def recover_interrupted_jobs(db: Session) -> None:
    jobs = list(db.scalars(select(SyncJob).where(SyncJob.status == "running")).all())
    for job in jobs:
        job.status = "paused"
        job.error_code = "interrupted"
    if jobs:
        audit(db, "sync.recover", "paused", detail=f"jobs={len(jobs)}")


def retry_job(db: Session, job_id: str, wait: bool = True) -> SyncJob:
    job = db.get(SyncJob, job_id)
    if job is None:
        raise AppError("not_found", "任务不存在", 404)
    if job.status not in {"paused", "failed", "cancelled"}:
        raise AppError("invalid_state", "当前状态不能继续", 409)
    if not job.file_path:
        raise AppError("invalid_state", "任务没有可恢复的文件", 409)
    job.status = "pending"
    job.error_code = ""
    job.stop_after = None
    db.commit()
    return launch_job(db, job_id, wait)


def _upsert_member(db: Session, source_id: str, external_id: str, display_name: str) -> Member:
    member = db.scalar(select(Member).where(Member.source_id == source_id, Member.external_id == external_id))
    if member is None:
        member = Member(source_id=source_id, external_id=external_id, display_name=display_name or external_id)
        db.add(member)
        db.flush()
    elif display_name and member.display_name != display_name:
        member.display_name = display_name
    return member


def _grant_group(db: Session, source: DataSource, external_id: str, name: str) -> ChatGroup | None:
    group = db.scalar(select(ChatGroup).where(ChatGroup.source_id == source.id, ChatGroup.external_id == external_id))
    if group and group.authorization_status == "revoked":
        return None
    if group is None:
        group = ChatGroup(
            source_id=source.id,
            external_id=external_id,
            name=name or external_id,
            enabled=True,
            authorization_status="authorized",
            created_at=now_ms(),
        )
        db.add(group)
        db.flush()
        db.add(Permission(group_id=group.id, scope="analyze", status="granted", granted_at=now_ms()))
        audit(db, "permission.grant", "ok", group.id, detail=external_id[:80])
    else:
        if group.authorization_status != "authorized":
            group.authorization_status = "authorized"
            db.add(Permission(group_id=group.id, scope="analyze", status="granted", granted_at=now_ms()))
            audit(db, "permission.grant", "ok", group.id, detail=external_id[:80])
        if name and group.name != name and name != external_id:
            group.name = name
    return group


def _allowed_group(db: Session, source: DataSource, external_id: str, name: str, authorize_groups: set[str], authorize_all: bool) -> ChatGroup | None:
    existing = db.scalar(select(ChatGroup).where(ChatGroup.source_id == source.id, ChatGroup.external_id == external_id))
    if existing and existing.authorization_status == "revoked":
        return None
    if external_id in authorize_groups or authorize_all or (existing and existing.authorization_status == "authorized"):
        return _grant_group(db, source, external_id, name)
    return None


def _touch_membership(db: Session, group_id: str, member_id: str, seen_at: int, nickname: str = "", status: str | None = None) -> None:
    row = db.get(GroupMember, (group_id, member_id))
    if row is None:
        for obj in db.new:
            if isinstance(obj, GroupMember) and obj.group_id == group_id and obj.member_id == member_id:
                row = obj
                break
    if row is None:
        db.add(
            GroupMember(
                group_id=group_id,
                member_id=member_id,
                group_nickname=nickname,
                first_seen_at=seen_at,
                last_seen_at=seen_at,
                membership_status=status or "active",
            )
        )
        return
    if seen_at and (row.first_seen_at is None or seen_at < row.first_seen_at):
        row.first_seen_at = seen_at
    if seen_at and (row.last_seen_at is None or seen_at > row.last_seen_at):
        row.last_seen_at = seen_at
    if nickname:
        row.group_nickname = nickname
    if status:
        row.membership_status = status


def _upsert_fts(db: Session, message: Message) -> None:
    config = word_config_from_settings(
        {key: setting(db, key) for key in ("extra_stopwords", "user_dict", "filter_noise", "min_token_len")}
    )
    tokens = tokenize(
        message.text,
        extra_stopwords=config["extra_stopwords"],
        user_words=config["user_words"],
        min_len=config["min_len"],
        filter_noise=config["filter_noise"],
    )
    raw = message.text or ""
    body = " ".join(dict.fromkeys(tokens))
    if raw and raw not in body:
        body = f"{body} {raw}".strip()
    db.execute(text("DELETE FROM messages_fts WHERE message_id = :id"), {"id": message.id})
    db.execute(
        text("INSERT INTO messages_fts(message_id, group_id, body) VALUES (:id, :group_id, :body)"),
        {"id": message.id, "group_id": message.group_id, "body": body},
    )


def _apply_snapshot(db: Session, source: DataSource, payload: dict, authorize_groups: set[str], authorize_all: bool, counters: dict, rejected: set[str]) -> None:
    external_id = str(payload.get("group_id") or "").strip()
    if not external_id:
        counters["errors"] += 1
        return
    group = _allowed_group(db, source, external_id, str(payload.get("group_name") or external_id), authorize_groups, authorize_all)
    if group is None:
        counters["rejected_unauthorized"] += 1
        rejected.add(external_id)
        return
    completeness = str(payload.get("completeness") or "unknown")
    if completeness not in {"complete", "reliable", "current_roster", "partial", "unknown"}:
        completeness = "unknown"
    try:
        member_count = int(payload.get("member_count"))
    except (TypeError, ValueError):
        counters["errors"] += 1
        return
    captured_at = payload.get("captured_at_ms") or now_ms()
    try:
        captured_at = int(captured_at)
    except (TypeError, ValueError):
        counters["errors"] += 1
        return
    db.add(
        MembershipSnapshot(
            group_id=group.id,
            captured_at=captured_at,
            member_count=member_count,
            completeness=completeness,
        )
    )
    for item in payload.get("members") or []:
        if not isinstance(item, dict) or not item.get("external_id"):
            continue
        member = _upsert_member(db, source.id, str(item["external_id"]), str(item.get("display_name") or ""))
        _touch_membership(
            db,
            group.id,
            member.id,
            captured_at,
            nickname=str(item.get("group_nickname") or ""),
            status=str(item.get("membership_status") or "active"),
        )
    mark_group_dirty(db, group.id)
    counters["snapshots"] += 1


def _apply_message(db: Session, source: DataSource, payload: dict, authorize_groups: set[str], authorize_all: bool, counters: dict, rejected: set[str], inserted_ids: list[str], tz_name: str) -> None:
    group_external = str(payload.get("group_id") or payload.get("group_external_id") or "").strip()
    if not group_external:
        counters["errors"] += 1
        return
    try:
        normalized = normalize_message(payload)
    except AppError:
        counters["errors"] += 1
        return
    group = _allowed_group(db, source, normalized.group_external_id, normalized.group_name, authorize_groups, authorize_all)
    if group is None:
        counters["rejected_unauthorized"] += 1
        rejected.add(normalized.group_external_id)
        return
    sender_id = None
    if normalized.sender_external_id:
        member = _upsert_member(db, source.id, normalized.sender_external_id, normalized.sender_name)
        sender_id = member.id
        _touch_membership(db, group.id, member.id, normalized.sent_at_ms, nickname=normalized.sender_name)
    digest = payload_hash(normalized)
    local_date, hour, weekday = local_parts(normalized.sent_at_ms, tz_name)
    existing = db.scalar(select(Message).where(Message.group_id == group.id, Message.external_id == normalized.external_id))
    if existing and existing.payload_hash == digest:
        counters["duplicated"] += 1
        return
    if existing:
        mark_dirty(db, group.id, existing.local_date)
        existing.sender_member_id = sender_id
        existing.sent_at_ms = normalized.sent_at_ms
        existing.type = normalized.type
        existing.text = normalized.text
        existing.reply_to_external_id = normalized.reply_to_external_id
        existing.mention_externals = normalized.mentions
        existing.payload_hash = digest
        existing.local_date = local_date
        existing.local_hour = hour
        existing.local_weekday = weekday
        mark_dirty(db, group.id, local_date)
        _upsert_fts(db, existing)
        counters["updated"] += 1
        target = existing
    else:
        target = Message(
            group_id=group.id,
            external_id=normalized.external_id,
            sender_member_id=sender_id,
            sent_at_ms=normalized.sent_at_ms,
            type=normalized.type,
            text=normalized.text,
            reply_to_external_id=normalized.reply_to_external_id,
            mention_externals=normalized.mentions,
            payload_hash=digest,
            imported_at=now_ms(),
            local_date=local_date,
            local_hour=hour,
            local_weekday=weekday,
            id_quality="stable",
        )
        db.add(target)
        db.flush()
        mark_dirty(db, group.id, local_date)
        _upsert_fts(db, target)
        counters["inserted"] += 1
        inserted_ids.append(target.id)
    if normalized.attachment_kind and not existing:
        db.add(
            MessageAttachment(
                message_id=target.id,
                kind=normalized.attachment_kind,
                availability=normalized.attachment_availability,
            )
        )


def _refresh_coverage(db: Session, source_id: str, group_id: str, cursor: str, status: str) -> None:
    row = db.execute(
        select(func.min(Message.sent_at_ms), func.max(Message.sent_at_ms)).where(Message.group_id == group_id)
    ).one()
    checkpoint = db.scalar(select(SyncCheckpoint).where(SyncCheckpoint.source_id == source_id, SyncCheckpoint.group_id == group_id))
    if checkpoint is None:
        checkpoint = SyncCheckpoint(source_id=source_id, group_id=group_id, gaps=[])
        db.add(checkpoint)
    checkpoint.cursor = cursor
    checkpoint.coverage_start = row[0]
    checkpoint.coverage_end = row[1]
    checkpoint.last_seen_at = now_ms()
    checkpoint.status = status


def run_import_job(db: Session, job_id: str, stop_after: int | None = None) -> None:
    with write_lock:
        job = db.get(SyncJob, job_id)
        if job is None:
            raise AppError("not_found", "任务不存在", 404)
        if job.status == "completed":
            return
        source = db.get(DataSource, job.source_id) if job.source_id else None
        if source is None:
            job.status = "failed"
            job.error_code = "missing_source"
            db.commit()
            return
        path = Path(job.file_path)
        try:
            _inside(path, imports_dir())
        except ValueError:
            job.status = "failed"
            job.error_code = "invalid_path"
            job.ended_at = now_ms()
            db.commit()
            return
        job.status = "running"
        job.started_at = job.started_at or now_ms()
        db.commit()
        counters = dict(job.counters or blank_counters())
        for key in BLANK_COUNTERS:
            counters.setdefault(key, 0)
        authorize_groups = set(job.authorize_groups or [])
        limit = stop_after if stop_after is not None else job.stop_after
        cursor = int(job.cursor or "0")
        inserted_ids: list[str] = []
        rejected: set[str] = set()
        processed = 0
        paused = False
        cancelled = False
        from app.repositories.store import ensure_defaults

        ensure_defaults(db)
        tz_name = timezone_name(db)
        event = cancel_events.setdefault(job_id, threading.Event())
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            batch: list[tuple[int, str]] = []

            def flush(last_line: int) -> None:
                nonlocal counters
                for line_no, raw in batch:
                    if not raw.strip():
                        continue
                    counters["received"] += 1
                    try:
                        payload = json.loads(raw)
                    except json.JSONDecodeError:
                        counters["errors"] += 1
                        continue
                    if not isinstance(payload, dict):
                        counters["errors"] += 1
                        continue
                    expanded = expand_import_line(payload)
                    if not expanded:
                        counters["errors"] += 1
                        continue
                    for item in expanded:
                        record_type = item.get("record_type") or "message"
                        if record_type == "snapshot":
                            _apply_snapshot(db, source, item, authorize_groups, job.authorize_all, counters, rejected)
                        elif record_type == "message":
                            _apply_message(
                                db,
                                source,
                                item,
                                authorize_groups,
                                job.authorize_all,
                                counters,
                                rejected,
                                inserted_ids,
                                tz_name,
                            )
                        else:
                            counters["errors"] += 1
                group_ids = list(db.scalars(select(ChatGroup.id).where(ChatGroup.source_id == source.id)).all())
                for group_id in group_ids:
                    _refresh_coverage(db, source.id, group_id, str(last_line), "syncing")
                job.cursor = str(last_line)
                job.counters = dict(counters)
                db.commit()
                bus.publish("sync.progress", {"job_id": job.id, "status": job.status, "counters": dict(counters)})

            for index, raw in enumerate(lines, start=1):
                if index <= cursor:
                    continue
                batch.append((index, raw))
                processed += 1
                should_flush = len(batch) >= 200 or (limit is not None and processed >= limit)
                if should_flush:
                    flush(index)
                    batch = []
                    if event.is_set():
                        cancelled = True
                        break
                    if limit is not None and processed >= limit:
                        paused = True
                        break
            if batch and not cancelled and not paused:
                flush(len(lines))
            for external_id in rejected:
                audit(db, "import.rejected", "denied", detail=external_id[:80])
            if cancelled:
                job.status = "cancelled"
                job.error_code = "cancelled"
            elif paused:
                job.status = "paused"
                job.error_code = "paused"
            else:
                job.status = "completed"
                job.error_code = ""
            job.ended_at = now_ms()
            job.counters = dict(counters)
            db.commit()
            ensure_fresh(db)
            if job.notify and inserted_ids and job.status == "completed":
                notify_messages(db, inserted_ids)
                db.commit()
            group_ids = [row[0] for row in db.execute(select(SyncCheckpoint.group_id).where(SyncCheckpoint.source_id == source.id)).all()]
            for group_id in group_ids:
                checkpoint = db.scalar(
                    select(SyncCheckpoint).where(SyncCheckpoint.source_id == source.id, SyncCheckpoint.group_id == group_id)
                )
                if checkpoint:
                    checkpoint.status = job.status
            db.commit()
            event_name = {"completed": "sync.completed", "paused": "sync.progress", "cancelled": "sync.failed"}.get(job.status, "sync.failed")
            bus.publish(event_name, {"job_id": job.id, "status": job.status, "counters": dict(counters)})
            if job.status == "completed":
                bus.publish("stats.updated", {"job_id": job.id})
            get_logger().info("import finished job=%s status=%s inserted=%s", job.id, job.status, counters.get("inserted"))
        except Exception as exc:
            db.rollback()
            failed = db.get(SyncJob, job_id)
            if failed:
                failed.status = "failed"
                failed.error_code = exc.__class__.__name__[:64]
                failed.ended_at = now_ms()
                db.commit()
            get_logger().error("import failed job=%s %s", job_id, exc.__class__.__name__)
            bus.publish("sync.failed", {"job_id": job_id, "status": "failed"})
