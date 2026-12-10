from __future__ import annotations

import uuid

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class DataSource(Base):
    __tablename__ = "data_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(32))
    display_name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_health_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_health: Mapped[dict] = mapped_column(JSON, default=dict)


class ChatGroup(Base):
    __tablename__ = "groups"
    __table_args__ = (UniqueConstraint("source_id", "external_id", name="uq_group_source_ext"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    external_id: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    authorization_status: Mapped[str] = mapped_column(String(32), default="pending")
    created_at: Mapped[int] = mapped_column(BigInteger)

    source: Mapped[DataSource] = relationship()


class Member(Base):
    __tablename__ = "members"
    __table_args__ = (UniqueConstraint("source_id", "external_id", name="uq_member_source_ext"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    external_id: Mapped[str] = mapped_column(String(200))
    display_name: Mapped[str] = mapped_column(String(200), default="")


class GroupMember(Base):
    __tablename__ = "group_members"

    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), primary_key=True)
    group_nickname: Mapped[str] = mapped_column(String(200), default="")
    first_seen_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_seen_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    membership_status: Mapped[str] = mapped_column(String(32), default="active")


class MembershipSnapshot(Base):
    __tablename__ = "membership_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    captured_at: Mapped[int] = mapped_column(BigInteger)
    member_count: Mapped[int] = mapped_column(Integer)
    completeness: Mapped[str] = mapped_column(String(32))


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("group_id", "external_id", name="uq_message_group_ext"),
        Index("ix_messages_group_time", "group_id", "sent_at_ms", "id"),
        Index("ix_messages_group_sender_time", "group_id", "sender_member_id", "sent_at_ms"),
        Index("ix_messages_group_type_time", "group_id", "type", "sent_at_ms"),
        Index("ix_messages_group_date", "group_id", "local_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(200))
    sender_member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id"), nullable=True)
    sent_at_ms: Mapped[int] = mapped_column(BigInteger)
    type: Mapped[str] = mapped_column(String(32))
    text: Mapped[str] = mapped_column(Text, default="")
    reply_to_external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    mention_externals: Mapped[list] = mapped_column(JSON, default=list)
    payload_hash: Mapped[str] = mapped_column(String(64))
    imported_at: Mapped[int] = mapped_column(BigInteger)
    local_date: Mapped[str] = mapped_column(String(10))
    local_hour: Mapped[int] = mapped_column(Integer)
    local_weekday: Mapped[int] = mapped_column(Integer)
    id_quality: Mapped[str] = mapped_column(String(32), default="stable")


class MessageMention(Base):
    __tablename__ = "message_mentions"

    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), primary_key=True)


class MessageAttachment(Base):
    __tablename__ = "message_attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    local_ref: Mapped[str] = mapped_column(String(500), default="")
    checksum: Mapped[str] = mapped_column(String(128), default="")
    availability: Mapped[str] = mapped_column(String(32), default="unknown")


class SyncCheckpoint(Base):
    __tablename__ = "sync_checkpoints"
    __table_args__ = (UniqueConstraint("source_id", "group_id", name="uq_checkpoint"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(ForeignKey("data_sources.id"))
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    cursor: Mapped[str] = mapped_column(String(200), default="")
    last_seen_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    coverage_start: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    coverage_end: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="idle")
    gaps: Mapped[list] = mapped_column(JSON, default=list)


class SyncJob(Base):
    __tablename__ = "sync_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("data_sources.id"), nullable=True)
    group_id: Mapped[str | None] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), nullable=True)
    mode: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="pending")
    counters: Mapped[dict] = mapped_column(JSON, default=dict)
    error_code: Mapped[str] = mapped_column(String(64), default="")
    started_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    ended_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    file_path: Mapped[str] = mapped_column(String(500), default="")
    cursor: Mapped[str] = mapped_column(String(200), default="")
    authorize_groups: Mapped[list] = mapped_column(JSON, default=list)
    authorize_all: Mapped[bool] = mapped_column(Boolean, default=False)
    notify: Mapped[bool] = mapped_column(Boolean, default=False)
    stop_after: Mapped[int | None] = mapped_column(Integer, nullable=True)


class GroupDailyStat(Base):
    __tablename__ = "group_daily_stats"
    __table_args__ = (UniqueConstraint("group_id", "local_date", name="uq_group_daily"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    local_date: Mapped[str] = mapped_column(String(10))
    messages: Mapped[int] = mapped_column(Integer, default=0)
    active_members: Mapped[int] = mapped_column(Integer, default=0)
    denominator: Mapped[int | None] = mapped_column(Integer, nullable=True)
    denominator_basis: Mapped[str] = mapped_column(String(32), default="unknown")
    text_chars: Mapped[int] = mapped_column(Integer, default=0)
    text_messages: Mapped[int] = mapped_column(Integer, default=0)
    algorithm_version: Mapped[str] = mapped_column(String(32))


class MemberDailyStat(Base):
    __tablename__ = "member_daily_stats"
    __table_args__ = (
        UniqueConstraint("group_id", "member_id", "local_date", name="uq_member_daily"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    local_date: Mapped[str] = mapped_column(String(10))
    messages: Mapped[int] = mapped_column(Integer, default=0)
    text_chars: Mapped[int] = mapped_column(Integer, default=0)
    text_messages: Mapped[int] = mapped_column(Integer, default=0)
    mentions: Mapped[int] = mapped_column(Integer, default=0)
    replies: Mapped[int] = mapped_column(Integer, default=0)


class InteractionEdge(Base):
    __tablename__ = "interaction_edges"
    __table_args__ = (
        UniqueConstraint(
            "group_id",
            "from_member_id",
            "to_member_id",
            "date_bucket",
            "type",
            name="uq_edge",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    from_member_id: Mapped[str] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    to_member_id: Mapped[str] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"))
    date_bucket: Mapped[str] = mapped_column(String(10))
    type: Mapped[str] = mapped_column(String(32))
    count: Mapped[int] = mapped_column(Integer, default=0)
    algorithm_version: Mapped[str] = mapped_column(String(32))


class WordDailyStat(Base):
    __tablename__ = "word_daily_stats"
    __table_args__ = (
        UniqueConstraint("group_id", "local_date", "token", "n", name="uq_word_daily"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    local_date: Mapped[str] = mapped_column(String(10))
    token: Mapped[str] = mapped_column(String(80))
    n: Mapped[int] = mapped_column(Integer, default=1)
    count: Mapped[int] = mapped_column(Integer, default=0)
    tokenizer_version: Mapped[str] = mapped_column(String(32))


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    rule_type: Mapped[str] = mapped_column(String(32))
    pattern: Mapped[str] = mapped_column(String(128))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    cooldown_seconds: Mapped[int] = mapped_column(Integer, default=300)
    created_at: Mapped[int] = mapped_column(BigInteger)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("subscription_id", "message_id", name="uq_notification"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    subscription_id: Mapped[str] = mapped_column(ForeignKey("subscriptions.id", ondelete="CASCADE"))
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    created_at: Mapped[int] = mapped_column(BigInteger)
    read_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    period_start: Mapped[str] = mapped_column(String(10))
    period_end: Mapped[str] = mapped_column(String(10))
    template_version: Mapped[str] = mapped_column(String(32))
    generated_at: Mapped[int] = mapped_column(BigInteger)
    local_ref: Mapped[str] = mapped_column(String(300), default="")
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"))
    scope: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32))
    granted_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    revoked_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    action: Mapped[str] = mapped_column(String(80))
    group_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    result: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[int] = mapped_column(BigInteger)
    detail: Mapped[str] = mapped_column(String(300), default="")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class DirtyDate(Base):
    __tablename__ = "dirty_dates"

    group_id: Mapped[str] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True)
    local_date: Mapped[str] = mapped_column(String(10), primary_key=True)
