from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.constants import LOOPBACK_HOSTS


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GROUP_INSIGHT_",
        env_file=".env",
        extra="ignore",
    )

    token: str = ""
    data_dir: Path | None = None
    host: str = "127.0.0.1"
    port: int = 8000
    timezone: str = "Asia/Shanghai"
    scheduler: bool = True
    log_level: str = "INFO"
    test_hooks: bool = False
    static_dir: Path | None = None

    @field_validator("data_dir", "static_dir", mode="before")
    @classmethod
    def empty_path(cls, value):
        if value is None or value == "":
            return None
        return value

    @field_validator("host")
    @classmethod
    def host_must_be_loopback(cls, value: str) -> str:
        if value not in LOOPBACK_HOSTS:
            raise ValueError("GROUP_INSIGHT_HOST must be a loopback address")
        return value

    @field_validator("port")
    @classmethod
    def port_range(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("invalid port")
        return value


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:
    global _settings
    _settings = None


def data_dir() -> Path:
    settings = get_settings()
    path = settings.data_dir or (_repo_root() / "data")
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / "group_insight.sqlite"


def ensure_token() -> str:
    settings = get_settings()
    if settings.token:
        return settings.token
    token_path = data_dir() / "session.token"
    if token_path.exists():
        token = token_path.read_text(encoding="utf-8").strip()
        if token:
            settings.token = token
            return token
    import secrets

    token = secrets.token_urlsafe(32)
    token_path.write_text(token, encoding="utf-8")
    settings.token = token
    return token
