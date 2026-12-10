from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout

from app.core.errors import AppError

_NESTED = re.compile(r"\((?:\?:)?[^()]{0,80}[+*][^()]{0,80}\)(?:[+*]|\{\d+,)")


def validate_rule(rule_type: str, pattern: str) -> None:
    if rule_type not in {"contains", "exact", "regex"}:
        raise AppError("invalid_pattern", "不支持的规则类型", 422)
    if not pattern or len(pattern) > 128:
        raise AppError("invalid_pattern", "规则为空或过长", 422)
    if rule_type != "regex":
        return
    if "(?" in pattern or re.search(r"\\[1-9]", pattern) or _NESTED.search(pattern):
        raise AppError("invalid_pattern", "正则未通过安全检查", 422)
    if pattern.count("*") + pattern.count("+") > 6:
        raise AppError("invalid_pattern", "正则未通过安全检查", 422)
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise AppError("invalid_pattern", "正则无法编译", 422) from exc
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(compiled.search, "a" * 1000).result(timeout=0.05)
    except FuturesTimeout as exc:
        raise AppError("invalid_pattern", "正则执行超时", 422) from exc
    except Exception as exc:
        raise AppError("invalid_pattern", "正则无法编译", 422) from exc


def rule_matches(rule_type: str, pattern: str, text: str) -> bool:
    body = text or ""
    if rule_type == "contains":
        return pattern in body
    if rule_type == "exact":
        return body.strip() == pattern
    compiled = re.compile(pattern)
    return compiled.search(body[:4000]) is not None
