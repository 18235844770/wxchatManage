from datetime import datetime
from zoneinfo import ZoneInfo

from app.modules.exports.service import sanitize_cell
from app.modules.statistics.metrics import activity_rate, period_change
from app.modules.subscriptions.rules import validate_rule
from app.modules.words.service import tokenize
from app.core.errors import AppError
from app.core.timeutil import is_loopback_url
import pytest


def test_tokenize_filters_noise_and_keeps_words():
    tokens = tokenize("周末一起去爬山吗 https://example.com/x 价格100 hello Ｈｅｌｌｏ")
    assert "爬山" in tokens
    assert "周末" in tokens
    assert "hello" in tokens
    assert "100" not in tokens
    assert not any("example" in token or "http" in token for token in tokens)


def test_user_word_and_exact_length():
    tokens = tokenize("群析专用词出现", user_words=["群析专用词"], min_len=2)
    assert "群析专用词" in tokens


def test_regex_rejects_nested_quantifier():
    with pytest.raises(AppError):
        validate_rule("regex", "(a+)+")


def test_formula_prefix():
    assert sanitize_cell("=1+1").startswith("'")
    assert sanitize_cell("你好") == "你好"
    assert sanitize_cell(None) == ""


def test_activity_rate_unknown_without_denominator():
    result = activity_rate(2, [], datetime(2026, 1, 5).date(), datetime(2026, 1, 8).date(), stored_messages=2, range_within_span=True)
    assert result["value"] is None
    assert result["reason"] == "unknown"


def test_period_change_when_previous_is_zero():
    result = period_change(3, 0)
    assert result["value"] is None
    assert result["reason"] == "incalculable"


def test_loopback_url_rejects_public_host():
    assert is_loopback_url("http://127.0.0.1:9/health") is True
    assert is_loopback_url("http://example.com/health") is False
    assert is_loopback_url("file:///tmp/x") is False


def test_host_must_be_loopback(monkeypatch):
    monkeypatch.setenv("GROUP_INSIGHT_HOST", "0.0.0.0")
    from pydantic import ValidationError

    from app.core.config import Settings, reset_settings

    reset_settings()
    with pytest.raises(ValidationError):
        Settings()
    reset_settings()
