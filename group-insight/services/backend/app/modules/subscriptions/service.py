from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.timeutil import in_quiet_hours, now_ms
from app.events import bus
from app.models.tables import Message, Notification, Subscription
from app.modules.subscriptions.rules import rule_matches
from app.repositories.store import setting, timezone_name


def notify_messages(db: Session, message_ids: list[str], moment: datetime | None = None) -> int:
    if not message_ids:
        return 0
    tz_name = timezone_name(db)
    current = moment or datetime.now(tz=ZoneInfo(tz_name))
    quiet_start = setting(db, "quiet_start")
    quiet_end = setting(db, "quiet_end")
    if in_quiet_hours(current, quiet_start, quiet_end):
        return 0
    created = 0
    messages = list(db.scalars(select(Message).where(Message.id.in_(message_ids))).all())
    for message in messages:
        subscriptions = list(
            db.scalars(
                select(Subscription).where(Subscription.group_id == message.group_id, Subscription.enabled.is_(True))
            ).all()
        )
        for subscription in subscriptions:
            if not rule_matches(subscription.rule_type, subscription.pattern, message.text):
                continue
            existing = db.scalar(
                select(Notification).where(
                    Notification.subscription_id == subscription.id,
                    Notification.message_id == message.id,
                )
            )
            if existing:
                continue
            latest = db.scalar(
                select(Notification)
                .where(Notification.subscription_id == subscription.id)
                .order_by(Notification.created_at.desc())
            )
            if latest and subscription.cooldown_seconds and now_ms() - latest.created_at < subscription.cooldown_seconds * 1000:
                continue
            notice = Notification(
                subscription_id=subscription.id,
                message_id=message.id,
                created_at=now_ms(),
            )
            try:
                with db.begin_nested():
                    db.add(notice)
                    db.flush()
            except IntegrityError:
                continue
            created += 1
            bus.publish(
                "notification.created",
                {"notification_id": notice.id, "subscription_id": subscription.id, "message_id": message.id},
            )
    return created
