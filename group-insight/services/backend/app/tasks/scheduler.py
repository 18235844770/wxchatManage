from __future__ import annotations

from app.core.db import session_scope
from app.core.logging import get_logger
from app.modules.privacy.service import apply_retention
from app.repositories.store import ensure_defaults


def start_scheduler():
    from apscheduler.schedulers.background import BackgroundScheduler

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(_run_retention, "interval", hours=24, id="retention", replace_existing=True)
    scheduler.start()
    return scheduler


def _run_retention() -> None:
    try:
        with session_scope() as db:
            ensure_defaults(db)
            apply_retention(db)
    except Exception as exc:
        get_logger().error("retention failed %s", exc.__class__.__name__)
