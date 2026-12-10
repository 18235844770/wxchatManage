from __future__ import annotations

import asyncio
import json
import queue
import uuid
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.adapters.file_source import FileSourceAdapter
from app.adapters.weflow import WeFlowAdapter
from app.core.config import get_settings
from app.core.constants import APP_VERSION, GRAPH_ALGO, STATS_ALGO, TOKENIZER_VERSION, WEFLOW_CONTRACT_VERSION
from app.core.db import get_db
from app.core.errors import AppError
from app.core.timeutil import is_loopback_url, now_ms, parse_hhmm, resolve_range
from app.events import bus
from app.fixtures.sample import build_sample
from app.models.tables import ChatGroup, DataSource, GroupMember, Member, Notification, Subscription, SyncJob
from app.modules.exports.service import build_export
from app.modules.graph.service import graph_for_group
from app.modules.ingestion.service import (
    convert_upload,
    create_job,
    imports_dir,
    launch_job,
    request_cancel,
    retry_job,
    write_jsonl,
)
from app.modules.ingestion.weflow_sync import run_weflow_pull
from app.modules.messages.service import list_messages, search_messages
from app.modules.privacy.service import create_backup, delete_group_data, list_backups, restore_backup, revoke_group
from app.modules.reports.service import generate_report
from app.modules.statistics.service import (
    compare_groups,
    ensure_fresh,
    group_stats,
    heatmap,
    mark_dirty,
    member_stats,
    overview,
    recompute_local_times,
    word_stats,
)
from app.modules.subscriptions.rules import rule_matches, validate_rule
from app.modules.subscriptions.service import notify_messages
from app.repositories.store import audit, authorized_groups, ensure_defaults, get_group, set_setting, setting, timezone_name
from app.schemas.dto import (
    ExportCreate,
    GroupPatch,
    ImportJson,
    ReportCreate,
    RestoreBody,
    SettingsPatch,
    SourceCreate,
    SourcePatch,
    WeFlowPullBody,
    SubscriptionBody,
    SubscriptionPatch,
    SubscriptionTest,
    SyncCreate,
)

router = APIRouter(prefix="/api/v1")


def db_session(db: Session = Depends(get_db)) -> Session:
    ensure_defaults(db)
    return db


def _job(job: SyncJob) -> dict:
    return {
        "id": job.id,
        "source_id": job.source_id,
        "group_id": job.group_id,
        "mode": job.mode,
        "status": job.status,
        "counters": job.counters or {},
        "error_code": job.error_code,
        "started_at": job.started_at,
        "ended_at": job.ended_at,
        "cursor": job.cursor,
    }


def _group(db: Session, group: ChatGroup) -> dict:
    from app.models.tables import MembershipSnapshot, SyncCheckpoint

    checkpoint = db.scalar(select(SyncCheckpoint).where(SyncCheckpoint.group_id == group.id))
    snapshot = db.scalar(
        select(MembershipSnapshot).where(MembershipSnapshot.group_id == group.id).order_by(MembershipSnapshot.captured_at.desc())
    )
    return {
        "id": group.id,
        "source_id": group.source_id,
        "external_id": group.external_id,
        "name": group.name,
        "enabled": group.enabled,
        "authorization_status": group.authorization_status,
        "coverage_start": checkpoint.coverage_start if checkpoint else None,
        "coverage_end": checkpoint.coverage_end if checkpoint else None,
        "sync_status": checkpoint.status if checkpoint else "idle",
        "roster_completeness": snapshot.completeness if snapshot else "unknown",
        "roster_count": snapshot.member_count if snapshot else None,
    }


def _range(db: Session, start: str | None, end: str | None):
    return resolve_range(start, end, timezone_name(db))


def _stop_after(request: Request) -> int | None:
    if not get_settings().test_hooks:
        return None
    raw = request.headers.get("x-test-stop-after")
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise AppError("validation_error", "测试停止点无效", 422) from exc


@router.get("/sources")
def list_sources(db: Session = Depends(db_session)):
    rows = db.scalars(select(DataSource).order_by(DataSource.display_name)).all()
    return {"items": [_source(row) for row in rows], "next_cursor": None}


@router.post("/sources")
def create_source(body: SourceCreate, db: Session = Depends(db_session)):
    if body.kind not in {"file", "weflow"}:
        raise AppError("validation_error", "不支持的数据源类型", 422)
    config = dict(body.config or {})
    if body.kind == "weflow" and config.get("base_url") and not is_loopback_url(str(config["base_url"])):
        raise AppError("validation_error", "WeFlow 地址必须是回环地址", 422)
    source = DataSource(kind=body.kind, display_name=body.display_name[:200], config=config, enabled=True)
    db.add(source)
    audit(db, "source.create", "ok", detail=body.kind)
    db.commit()
    return _source(source)


def _merge_source_config(current: dict | None, patch: dict | None) -> dict:
    merged = dict(current or {})
    if not patch:
        return merged
    for key, value in patch.items():
        if key == "access_token" and value in ("", "***", None):
            continue
        merged[key] = value
    return merged


def _public_config(config: dict | None) -> dict:
    payload = dict(config or {})
    if payload.get("access_token"):
        payload["access_token"] = "***"
    payload.setdefault("contract", WEFLOW_CONTRACT_VERSION)
    return payload


@router.patch("/sources/{source_id}")
def patch_source(source_id: str, body: SourcePatch, db: Session = Depends(db_session)):
    source = db.get(DataSource, source_id)
    if source is None:
        raise AppError("not_found", "数据源不存在", 404)
    if body.display_name is not None:
        source.display_name = body.display_name[:200]
    if body.enabled is not None:
        source.enabled = body.enabled
    if body.config is not None:
        config = _merge_source_config(source.config, body.config)
        if source.kind == "weflow" and config.get("base_url") and not is_loopback_url(str(config["base_url"])):
            raise AppError("validation_error", "WeFlow 地址必须是回环地址", 422)
        source.config = config
    db.commit()
    return _source(source)


@router.get("/sources/{source_id}/sessions")
def list_source_sessions(source_id: str, keyword: str = "", db: Session = Depends(db_session)):
    source = db.get(DataSource, source_id)
    if source is None:
        raise AppError("not_found", "数据源不存在", 404)
    if source.kind != "weflow":
        raise AppError("validation_error", "只有 WeFlow 数据源支持会话列表", 422)
    if not source.enabled:
        raise AppError("invalid_state", "数据源已停用", 409)
    adapter = WeFlowAdapter(source.config or {})
    sessions = adapter.list_group_sessions(keyword=keyword, limit=300)
    return {"items": sessions, "contract": WEFLOW_CONTRACT_VERSION}


@router.post("/sources/{source_id}/pull")
def pull_source(source_id: str, body: WeFlowPullBody, db: Session = Depends(db_session)):
    source = db.get(DataSource, source_id)
    if source is None:
        raise AppError("not_found", "数据源不存在", 404)
    if source.kind != "weflow":
        raise AppError("validation_error", "只有 WeFlow 数据源支持在线拉取", 422)
    if not source.enabled:
        raise AppError("invalid_state", "数据源已停用", 409)
    job = run_weflow_pull(
        db,
        source=source,
        authorize_groups=body.authorize_groups,
        authorize_all=body.authorize_all,
        wait=body.wait,
        session_ids=body.session_ids or None,
    )
    return _job(job)


@router.get("/sources/{source_id}/health")
async def source_health(source_id: str, db: Session = Depends(db_session)):
    source = db.get(DataSource, source_id)
    if source is None:
        raise AppError("not_found", "数据源不存在", 404)
    if source.kind == "weflow":
        payload = await WeFlowAdapter(source.config or {}).health()
    else:
        payload = await FileSourceAdapter().health()
    source.last_health_at = now_ms()
    source.last_health = {key: value for key, value in payload.items() if key != "capabilities"}
    source.last_health["contract"] = payload.get("capabilities", {}).get("contract")
    db.commit()
    if payload.get("status") == "disconnected":
        bus.publish("source.disconnected", {"source_id": source.id, "status": payload.get("status")})
    return payload


@router.get("/groups")
def list_groups(db: Session = Depends(db_session)):
    return {"items": [_group(db, group) for group in authorized_groups(db)], "next_cursor": None}


@router.get("/groups/{group_id}")
def group_detail(group_id: str, db: Session = Depends(db_session)):
    return _group(db, get_group(db, group_id))


@router.patch("/groups/{group_id}")
def patch_group(group_id: str, body: GroupPatch, db: Session = Depends(db_session)):
    group = db.get(ChatGroup, group_id)
    if group is None:
        raise AppError("not_found", "群不存在", 404)
    if body.name is not None:
        group.name = body.name[:200]
    if body.enabled is not None:
        group.enabled = body.enabled
    if body.authorization_status is not None:
        if body.authorization_status not in {"authorized", "revoked"}:
            raise AppError("validation_error", "授权状态无效", 422)
        if body.authorization_status == "revoked":
            return _group(db, revoke_group(db, group))
        group.authorization_status = "authorized"
        group.enabled = True
        audit(db, "permission.grant", "ok", group.id, detail="manual")
    db.commit()
    return _group(db, group)


@router.get("/groups/{group_id}/members")
def group_members(group_id: str, db: Session = Depends(db_session)):
    group = get_group(db, group_id)
    rows = db.execute(
        select(Member, GroupMember)
        .join(GroupMember, GroupMember.member_id == Member.id)
        .where(GroupMember.group_id == group.id)
        .order_by(Member.display_name)
    ).all()
    return {
        "items": [
            {
                "member_id": member.id,
                "external_id": member.external_id,
                "display_name": member.display_name,
                "group_nickname": membership.group_nickname,
                "first_seen_at": membership.first_seen_at,
                "last_seen_at": membership.last_seen_at,
                "membership_status": membership.membership_status,
            }
            for member, membership in rows
        ],
        "next_cursor": None,
    }


@router.get("/groups/{group_id}/messages")
def group_messages(
    group_id: str,
    member_id: str | None = None,
    type: str | None = None,
    q: str | None = None,
    start: str | None = None,
    end: str | None = None,
    cursor: str | None = None,
    limit: int = 30,
    around: str | None = None,
    radius: int = 5,
    db: Session = Depends(db_session),
):
    group = get_group(db, group_id)
    return list_messages(
        db,
        group,
        member_id=member_id,
        type_name=type,
        query=q,
        start=start,
        end=end,
        cursor=cursor,
        limit=max(1, min(limit, 100)),
        around=around,
        radius=max(1, min(radius, 20)),
    )


@router.post("/imports")
async def import_records(request: Request, wait: bool = True, db: Session = Depends(db_session)):
    content_type = request.headers.get("content-type", "")
    notify = False
    authorize_groups: list[str] = []
    authorize_all = False
    source_name = "文件导入"
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise AppError("validation_error", "缺少文件", 422)
        data = await upload.read()
        if len(data) > 50 * 1024 * 1024:
            raise AppError("file_too_large", "文件超过 50MB", 413)
        authorize_groups = [item for item in str(form.get("authorize_groups") or "").split(",") if item]
        authorize_all = str(form.get("authorize_all") or "").lower() in {"1", "true", "yes"}
        notify = str(form.get("notify") or "").lower() in {"1", "true", "yes"}
        source_name = str(form.get("source_name") or source_name)
        file_id = uuid.uuid4().hex
        raw_path = imports_dir() / f"{file_id}.upload"
        raw_path.write_bytes(data)
        path = imports_dir() / f"{file_id}.jsonl"
        try:
            convert_upload(raw_path, path)
        except UnicodeDecodeError as exc:
            raise AppError("invalid_file", "文件不是 UTF-8 文本", 422) from exc
        finally:
            if raw_path.exists():
                raw_path.unlink()
    else:
        body = ImportJson.model_validate(await request.json())
        file_id = uuid.uuid4().hex
        path = write_jsonl(file_id, body.records)
        authorize_groups = body.authorize_groups
        authorize_all = body.authorize_all
        notify = body.notify
        source_name = body.source_name
    job = create_job(
        db,
        path=path,
        authorize_groups=authorize_groups,
        authorize_all=authorize_all,
        notify=notify,
        source_name=source_name,
        stop_after=_stop_after(request),
    )
    launch_job(db, job.id, wait)
    db.refresh(job)
    return _job(job)


@router.post("/imports/sample")
def import_sample(db: Session = Depends(db_session)):
    sample = build_sample()
    path = write_jsonl(uuid.uuid4().hex, sample["records"])
    job = create_job(
        db,
        path=path,
        authorize_groups=sample["authorize_groups"],
        authorize_all=False,
        notify=False,
        source_name="合成样本",
    )
    launch_job(db, job.id, True)
    db.refresh(job)
    return _job(job)


@router.post("/sync/jobs")
async def create_sync(body: SyncCreate, db: Session = Depends(db_session)):
    if body.mode != "incremental":
        raise AppError("validation_error", "请使用导入接口处理文件", 422)
    source = db.get(DataSource, body.source_id) if body.source_id else None
    if source is None or source.kind != "weflow":
        raise AppError("source_not_configured", "增量同步需要已配置的 WeFlow 数据源", 409)
    if not body.group_id:
        raise AppError("validation_error", "请指定要同步的群", 422)
    group = get_group(db, body.group_id)
    try:
        job = run_weflow_pull(
            db,
            source=source,
            authorize_groups=[group.external_id],
            authorize_all=False,
            wait=True,
            session_ids=[group.external_id],
        )
    except AppError as exc:
        job = SyncJob(
            source_id=source.id,
            group_id=group.id,
            mode="incremental",
            status="failed",
            counters={"received": 0, "inserted": 0, "duplicated": 0, "errors": 0, "rejected_unauthorized": 0},
            error_code=exc.code,
            started_at=now_ms(),
            ended_at=now_ms(),
        )
        db.add(job)
        db.commit()
        bus.publish("sync.failed", {"job_id": job.id, "status": "failed"})
        return _job(job)
    job.group_id = group.id
    db.commit()
    return _job(job)


@router.get("/sync/jobs")
def list_jobs(limit: int = 20, db: Session = Depends(db_session)):
    rows = db.scalars(select(SyncJob).order_by(SyncJob.started_at.desc()).limit(max(1, min(limit, 100)))).all()
    return {"items": [_job(row) for row in rows], "next_cursor": None}


@router.get("/sync/jobs/{job_id}")
def job_detail(job_id: str, db: Session = Depends(db_session)):
    job = db.get(SyncJob, job_id)
    if job is None:
        raise AppError("not_found", "任务不存在", 404)
    return _job(job)


@router.post("/sync/jobs/{job_id}/cancel")
def cancel_job(job_id: str, db: Session = Depends(db_session)):
    return _job(request_cancel(db, job_id))


@router.post("/sync/jobs/{job_id}/retry")
def retry(job_id: str, wait: bool = True, db: Session = Depends(db_session)):
    job = retry_job(db, job_id, wait)
    db.refresh(job)
    return _job(job)


@router.get("/stats/overview")
def stats_overview(start: str | None = None, end: str | None = None, db: Session = Depends(db_session)):
    start_date, end_date = _range(db, start, end)
    payload = overview(db, start_date, end_date)
    running = db.scalar(select(func.count()).select_from(SyncJob).where(SyncJob.status.in_(["pending", "running"]))) or 0
    last_success = db.scalar(select(func.max(SyncJob.ended_at)).where(SyncJob.status == "completed"))
    payload["sync"] = {"jobs_running": int(running), "last_success_at": last_success}
    return payload


@router.get("/stats/groups/{group_id}")
def stats_group(group_id: str, start: str | None = None, end: str | None = None, db: Session = Depends(db_session)):
    group = get_group(db, group_id)
    start_date, end_date = _range(db, start, end)
    return group_stats(db, group, start_date, end_date)


@router.get("/stats/groups/{group_id}/members")
def stats_members(group_id: str, start: str | None = None, end: str | None = None, db: Session = Depends(db_session)):
    group = get_group(db, group_id)
    start_date, end_date = _range(db, start, end)
    return member_stats(db, group, start_date, end_date)


@router.get("/stats/groups/{group_id}/heatmap")
def stats_heatmap(group_id: str, start: str | None = None, end: str | None = None, db: Session = Depends(db_session)):
    group = get_group(db, group_id)
    start_date, end_date = _range(db, start, end)
    return heatmap(db, group.id, start_date, end_date)


@router.get("/stats/groups/{group_id}/words")
def stats_words(
    group_id: str,
    start: str | None = None,
    end: str | None = None,
    limit: int = 50,
    n: int = 1,
    db: Session = Depends(db_session),
):
    group = get_group(db, group_id)
    start_date, end_date = _range(db, start, end)
    return word_stats(db, group.id, start_date, end_date, limit=max(1, min(limit, 200)), n=1 if n not in {1, 2} else n)


@router.get("/stats/groups/{group_id}/interactions")
def stats_graph(group_id: str, start: str | None = None, end: str | None = None, db: Session = Depends(db_session)):
    group = get_group(db, group_id)
    start_date, end_date = _range(db, start, end)
    weights = {"reply": float(setting(db, "weight_reply") or 1), "mention": float(setting(db, "weight_mention") or 1)}
    return graph_for_group(
        db,
        group.id,
        start_date,
        end_date,
        weights,
        int(float(setting(db, "graph_seed") or 42)),
        float(setting(db, "graph_resolution") or 1),
    )


@router.get("/stats/compare")
def stats_compare(group_ids: str, start: str | None = None, end: str | None = None, db: Session = Depends(db_session)):
    ids = [item for item in group_ids.split(",") if item]
    if len(ids) < 2:
        raise AppError("validation_error", "至少选择两个已授权的群", 422)
    groups = [get_group(db, group_id) for group_id in ids]
    start_date, end_date = _range(db, start, end)
    return compare_groups(db, groups, start_date, end_date)


@router.get("/search")
def search(
    q: str,
    group_id: str | None = None,
    start: str | None = None,
    end: str | None = None,
    type: str | None = None,
    cursor: str | None = None,
    limit: int = 30,
    db: Session = Depends(db_session),
):
    return search_messages(
        db,
        query=q,
        group_id=group_id,
        start=start,
        end=end,
        type_name=type,
        cursor=cursor,
        limit=max(1, min(limit, 100)),
    )


@router.get("/subscriptions")
def list_subscriptions(group_id: str | None = None, db: Session = Depends(db_session)):
    stmt = select(Subscription)
    if group_id:
        get_group(db, group_id)
        stmt = stmt.where(Subscription.group_id == group_id)
    rows = db.scalars(stmt.order_by(Subscription.created_at.desc())).all()
    return {"items": [_subscription(row) for row in rows], "next_cursor": None}


@router.post("/subscriptions")
def create_subscription(body: SubscriptionBody, db: Session = Depends(db_session)):
    group = get_group(db, body.group_id)
    validate_rule(body.rule_type, body.pattern)
    if not 0 <= body.cooldown_seconds <= 86400:
        raise AppError("validation_error", "冷却时间无效", 422)
    row = Subscription(
        group_id=group.id,
        rule_type=body.rule_type,
        pattern=body.pattern,
        enabled=body.enabled,
        cooldown_seconds=body.cooldown_seconds,
        created_at=now_ms(),
    )
    db.add(row)
    audit(db, "subscription.create", "ok", group.id, detail=body.rule_type)
    db.commit()
    return _subscription(row)


@router.patch("/subscriptions/{subscription_id}")
def patch_subscription(subscription_id: str, body: SubscriptionPatch, db: Session = Depends(db_session)):
    row = db.get(Subscription, subscription_id)
    if row is None:
        raise AppError("not_found", "订阅不存在", 404)
    get_group(db, row.group_id)
    rule_type = body.rule_type or row.rule_type
    pattern = body.pattern if body.pattern is not None else row.pattern
    validate_rule(rule_type, pattern)
    row.rule_type = rule_type
    row.pattern = pattern
    if body.enabled is not None:
        row.enabled = body.enabled
    if body.cooldown_seconds is not None:
        row.cooldown_seconds = body.cooldown_seconds
    db.commit()
    return _subscription(row)


@router.delete("/subscriptions/{subscription_id}")
def delete_subscription(subscription_id: str, db: Session = Depends(db_session)):
    row = db.get(Subscription, subscription_id)
    if row is None:
        raise AppError("not_found", "订阅不存在", 404)
    db.delete(row)
    audit(db, "subscription.delete", "ok", row.group_id)
    db.commit()
    return {"ok": True}


@router.post("/subscriptions/{subscription_id}/test")
def test_subscription(subscription_id: str, body: SubscriptionTest, db: Session = Depends(db_session)):
    row = db.get(Subscription, subscription_id)
    if row is None:
        raise AppError("not_found", "订阅不存在", 404)
    return {"matched": rule_matches(row.rule_type, row.pattern, body.text[:4000]), "notification_created": False}


@router.get("/notifications")
def list_notifications(unread: bool = False, db: Session = Depends(db_session)):
    stmt = select(Notification, Subscription.group_id).join(Subscription, Subscription.id == Notification.subscription_id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = db.execute(stmt.order_by(Notification.created_at.desc()).limit(100)).all()
    return {
        "items": [
            {
                "id": notice.id,
                "subscription_id": notice.subscription_id,
                "message_id": notice.message_id,
                "group_id": group_id,
                "created_at": notice.created_at,
                "read_at": notice.read_at,
            }
            for notice, group_id in rows
        ],
        "next_cursor": None,
    }


@router.post("/notifications/{notification_id}/read")
def read_notification(notification_id: str, db: Session = Depends(db_session)):
    row = db.get(Notification, notification_id)
    if row is None:
        raise AppError("not_found", "提醒不存在", 404)
    row.read_at = now_ms()
    db.commit()
    return {"id": row.id, "read_at": row.read_at}


@router.get("/reports")
def list_reports(group_id: str | None = None, db: Session = Depends(db_session)):
    from app.models.tables import Report

    stmt = select(Report)
    if group_id:
        get_group(db, group_id)
        stmt = stmt.where(Report.group_id == group_id)
    rows = db.scalars(stmt.order_by(Report.generated_at.desc())).all()
    return {"items": [_report(row, include_html=False) for row in rows], "next_cursor": None}


@router.post("/reports")
def create_report(body: ReportCreate, db: Session = Depends(db_session)):
    group = get_group(db, body.group_id)
    start_date, end_date = resolve_range(body.period_start, body.period_end, timezone_name(db))
    report = generate_report(db, group, body.kind, start_date, end_date)
    return _report(report, include_html=True)


@router.get("/reports/{report_id}")
def report_detail(report_id: str, db: Session = Depends(db_session)):
    from app.models.tables import Report

    report = db.get(Report, report_id)
    if report is None:
        raise AppError("not_found", "报告不存在", 404)
    get_group(db, report.group_id)
    return _report(report, include_html=True)


@router.post("/exports")
def create_export(body: ExportCreate, db: Session = Depends(db_session)):
    group = get_group(db, body.group_id)
    start_date, end_date = _range(db, body.start, body.end)
    filename, content, media = build_export(db, group, body.kind, body.format, start_date, end_date, body.include_personal_detail)
    return Response(content=content, media_type=media, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"})


@router.get("/events")
async def events():
    async def generator():
        item = bus.subscribe()
        try:
            while True:
                try:
                    event = await asyncio.to_thread(item.get, True, 15)
                except queue.Empty:
                    yield ": keepalive\n\n"
                    continue
                yield f"id: {event['event_id']}\nevent: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
        finally:
            bus.unsubscribe(item)

    return StreamingResponse(generator(), media_type="text/event-stream")


@router.post("/groups/{group_id}/permissions/revoke")
def revoke(group_id: str, db: Session = Depends(db_session)):
    group = db.get(ChatGroup, group_id)
    if group is None:
        raise AppError("not_found", "群不存在", 404)
    return _group(db, revoke_group(db, group))


@router.delete("/groups/{group_id}/data")
def delete_data(group_id: str, db: Session = Depends(db_session)):
    delete_group_data(db, group_id)
    return {"ok": True}


@router.get("/system")
def system_info(db: Session = Depends(db_session)):
    tz_name = timezone_name(db)
    today = datetime.now(tz=ZoneInfo(tz_name)).date().isoformat()
    return {
        "version": APP_VERSION,
        "bind": get_settings().host,
        "timezone": tz_name,
        "today": today,
        "algorithm_version": STATS_ALGO,
        "graph_algorithm": GRAPH_ALGO,
        "tokenizer_version": TOKENIZER_VERSION,
        "scheduler": get_settings().scheduler,
        "retention_days": setting(db, "retention_days") or None,
        "segment_gap_minutes": int(setting(db, "segment_gap_minutes") or 15),
        "silence_gap_minutes": int(setting(db, "silence_gap_minutes") or 30),
        "filter_noise": setting(db, "filter_noise") != "0",
        "min_token_len": int(setting(db, "min_token_len") or 2),
        "extra_stopwords": setting(db, "extra_stopwords"),
        "user_dict": setting(db, "user_dict"),
        "quiet_start": setting(db, "quiet_start"),
        "quiet_end": setting(db, "quiet_end"),
        "telemetry": False,
        "message_sending": False,
    }


@router.patch("/system")
def patch_system(body: SettingsPatch, db: Session = Depends(db_session)):
    timezone_changed = False
    words_changed = False
    if body.timezone is not None:
        try:
            ZoneInfo(body.timezone)
        except Exception as exc:
            raise AppError("validation_error", "时区无效", 422) from exc
        set_setting(db, "timezone", body.timezone)
        timezone_changed = True
    if body.clear_retention:
        set_setting(db, "retention_days", "")
    elif body.retention_days is not None:
        if body.retention_days < 1:
            raise AppError("validation_error", "保留天数至少为 1，留空表示不自动删除", 422)
        set_setting(db, "retention_days", str(body.retention_days))
    if body.extra_stopwords is not None:
        set_setting(db, "extra_stopwords", body.extra_stopwords)
        words_changed = True
    if body.user_dict is not None:
        set_setting(db, "user_dict", body.user_dict)
        words_changed = True
    if body.filter_noise is not None:
        set_setting(db, "filter_noise", "1" if body.filter_noise else "0")
        words_changed = True
    if body.min_token_len is not None:
        if not 1 <= body.min_token_len <= 8:
            raise AppError("validation_error", "最小词长无效", 422)
        set_setting(db, "min_token_len", str(body.min_token_len))
        words_changed = True
    if body.segment_gap_minutes is not None:
        if not 1 <= body.segment_gap_minutes <= 240:
            raise AppError("validation_error", "讨论间隔无效", 422)
        set_setting(db, "segment_gap_minutes", str(body.segment_gap_minutes))
    if body.silence_gap_minutes is not None:
        if not 1 <= body.silence_gap_minutes <= 10080:
            raise AppError("validation_error", "冷场阈值无效", 422)
        set_setting(db, "silence_gap_minutes", str(body.silence_gap_minutes))
    if body.quiet_start is not None:
        parse_hhmm(body.quiet_start)
        set_setting(db, "quiet_start", body.quiet_start)
    if body.quiet_end is not None:
        parse_hhmm(body.quiet_end)
        set_setting(db, "quiet_end", body.quiet_end)
    if body.weight_reply is not None and body.weight_reply > 0:
        set_setting(db, "weight_reply", str(body.weight_reply))
    if body.weight_mention is not None and body.weight_mention > 0:
        set_setting(db, "weight_mention", str(body.weight_mention))
    audit(db, "settings.update", "ok")
    db.commit()
    if timezone_changed:
        recompute_local_times(db)
    elif words_changed:
        rows = db.execute(select(ChatGroup.id)).all()
        from app.models.tables import Message

        pairs = db.execute(select(Message.group_id, Message.local_date).distinct()).all()
        for group_id, local_date in pairs:
            mark_dirty(db, group_id, local_date)
        db.commit()
        ensure_fresh(db)
        rows = rows
    from app.modules.privacy.service import apply_retention

    apply_retention(db)
    return system_info(db)


@router.post("/system/backup")
def backup(db: Session = Depends(db_session)):
    name = create_backup()
    audit(db, "backup.create", "ok", detail=name)
    db.commit()
    return {"filename": name}


@router.get("/system/backups")
def backups():
    return {"items": list_backups()}


@router.post("/system/restore")
def restore(body: RestoreBody, db: Session = Depends(db_session)):
    db.close()
    restore_backup(body.filename, body.confirm)
    return {"ok": True}


def _source(source: DataSource) -> dict:
    config = _public_config(source.config or {})
    capabilities = None
    if source.kind == "weflow":
        capabilities = WeFlowAdapter(source.config or {}).capabilities()
    elif source.kind == "file":
        capabilities = FileSourceAdapter().capabilities()
    return {
        "id": source.id,
        "kind": source.kind,
        "display_name": source.display_name,
        "enabled": source.enabled,
        "last_health_at": source.last_health_at,
        "contract": (source.last_health or {}).get("contract") or config.get("contract"),
        "config": config,
        "capabilities": capabilities,
    }


def _subscription(row: Subscription) -> dict:
    return {
        "id": row.id,
        "group_id": row.group_id,
        "rule_type": row.rule_type,
        "pattern": row.pattern,
        "enabled": row.enabled,
        "cooldown_seconds": row.cooldown_seconds,
        "created_at": row.created_at,
    }


def _report(report, include_html: bool) -> dict:
    payload = {
        "id": report.id,
        "group_id": report.group_id,
        "kind": report.kind,
        "period_start": report.period_start,
        "period_end": report.period_end,
        "template_version": report.template_version,
        "generated_at": report.generated_at,
        "summary": report.summary,
    }
    if include_html and report.local_ref:
        from app.core.config import data_dir

        path = data_dir() / report.local_ref
        payload["html"] = path.read_text(encoding="utf-8") if path.is_file() else ""
    return payload
