from __future__ import annotations

from pydantic import BaseModel, Field


class ImportJson(BaseModel):
    records: list[dict]
    authorize_groups: list[str] = Field(default_factory=list)
    authorize_all: bool = False
    source_name: str = "文件导入"
    notify: bool = False


class SourceCreate(BaseModel):
    kind: str
    display_name: str
    config: dict = Field(default_factory=dict)


class SourcePatch(BaseModel):
    display_name: str | None = None
    enabled: bool | None = None
    config: dict | None = None


class WeFlowPullBody(BaseModel):
    authorize_groups: list[str] = Field(default_factory=list)
    authorize_all: bool = False
    session_ids: list[str] = Field(default_factory=list)
    wait: bool = True


class GroupPatch(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    authorization_status: str | None = None


class SubscriptionBody(BaseModel):
    group_id: str
    rule_type: str
    pattern: str
    enabled: bool = True
    cooldown_seconds: int = 300


class SubscriptionPatch(BaseModel):
    pattern: str | None = None
    enabled: bool | None = None
    cooldown_seconds: int | None = None
    rule_type: str | None = None


class SubscriptionTest(BaseModel):
    text: str


class ReportCreate(BaseModel):
    group_id: str
    kind: str
    period_start: str
    period_end: str


class ExportCreate(BaseModel):
    group_id: str
    kind: str = "summary"
    format: str = "csv"
    start: str | None = None
    end: str | None = None
    include_personal_detail: bool = False


class SettingsPatch(BaseModel):
    timezone: str | None = None
    retention_days: int | None = None
    clear_retention: bool = False
    extra_stopwords: str | None = None
    user_dict: str | None = None
    filter_noise: bool | None = None
    min_token_len: int | None = None
    segment_gap_minutes: int | None = None
    silence_gap_minutes: int | None = None
    quiet_start: str | None = None
    quiet_end: str | None = None
    weight_reply: float | None = None
    weight_mention: float | None = None


class RestoreBody(BaseModel):
    filename: str
    confirm: bool = False


class SyncCreate(BaseModel):
    group_id: str | None = None
    source_id: str | None = None
    mode: str = "incremental"
