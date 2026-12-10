from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.adapters.weflow import WeFlowAdapter
from app.core.errors import AppError
from app.core.timeutil import now_ms
from app.events import bus
from app.models.tables import DataSource, SyncJob
from app.modules.ingestion.service import blank_counters, create_job, launch_job, run_import_job, write_jsonl
from app.repositories.store import audit


def run_weflow_pull(
    db: Session,
    *,
    source: DataSource,
    authorize_groups: list[str],
    authorize_all: bool,
    wait: bool = True,
    session_ids: list[str] | None = None,
) -> SyncJob:
    adapter = WeFlowAdapter(source.config or {})
    sessions = adapter.list_group_sessions(limit=500)
    selected = set(authorize_groups)
    if session_ids:
        allow = set(session_ids)
        targets = [item for item in sessions if item["id"] in allow]
    elif authorize_all:
        targets = sessions
    else:
        targets = [item for item in sessions if item["id"] in selected]
    if not targets:
        raise AppError("validation_error", "没有可拉取的群。请先在 WeFlow 启用 API 并选择群。", 422)
    if not authorize_all:
        for item in targets:
            if item["id"] not in selected:
                raise AppError("permission_denied", f"群 {item['id']} 未授权", 403)
    records: list[dict] = []
    for session in targets:
        try:
            records.extend(adapter.iter_session_records(session["id"], session["name"]))
        except AppError:
            raise
        except Exception as exc:
            raise AppError("source_unreachable", f"拉取 {session['name']} 失败", 502) from exc
    if not records:
        raise AppError("source_unreachable", "WeFlow 没有返回可导入的消息", 502)
    path: Path = write_jsonl(uuid.uuid4().hex, records)
    granted = [item["id"] for item in targets] if not authorize_all else [item["id"] for item in targets]
    job = create_job(
        db,
        path=path,
        authorize_groups=granted,
        authorize_all=authorize_all,
        notify=False,
        source_name=source.display_name,
        source=source,
    )
    job.mode = "weflow_pull"
    job.started_at = now_ms()
    db.commit()
    audit(db, "weflow.pull", "ok", detail=f"groups={len(targets)}")
    db.commit()
    if wait:
        run_import_job(db, job.id)
        db.refresh(job)
        return job
    launch_job(db, job.id, False)
    bus.publish("sync.progress", {"job_id": job.id, "status": "running"})
    db.refresh(job)
    return job