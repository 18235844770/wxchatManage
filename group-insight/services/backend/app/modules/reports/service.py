from __future__ import annotations

import html
from datetime import date

from sqlalchemy.orm import Session

from app.core.constants import REPORT_TEMPLATE
from app.core.errors import AppError
from app.core.timeutil import now_ms
from app.models.tables import ChatGroup, Report
from app.modules.statistics.service import group_stats, member_stats, word_stats
from app.repositories.store import audit


def validate_period(kind: str, start: date, end: date) -> None:
    days = (end - start).days
    if kind == "daily" and days != 1:
        raise AppError("invalid_period", "日报必须正好覆盖一个本地日期", 422)
    if kind == "weekly" and days != 7:
        raise AppError("invalid_period", "周报必须正好覆盖 7 天", 422)
    if kind == "monthly":
        if start.day != 1:
            raise AppError("invalid_period", "月报必须从当月 1 日开始", 422)
        if start.month == 12:
            nxt = date(start.year + 1, 1, 1)
        else:
            nxt = date(start.year, start.month + 1, 1)
        if end != nxt:
            raise AppError("invalid_period", "月报必须覆盖整个自然月", 422)
    elif kind == "yearly":
        if not (start.month == 1 and start.day == 1 and end == date(start.year + 1, 1, 1)):
            raise AppError("invalid_period", "年报必须覆盖整个自然年", 422)
    elif kind not in {"daily", "weekly"}:
        raise AppError("invalid_period", "不支持的报告类型", 422)


def render_html(summary: dict) -> str:
    def esc(value) -> str:
        return html.escape("" if value is None else str(value), quote=True)

    members = "".join(
        f"<li>{esc(item['display_name'])}：{esc(item['messages'])} 条</li>" for item in summary["top_members"]
    )
    words = "".join(f"<li>{esc(item['token'])}：{esc(item['count'])}</li>" for item in summary["top_words"])
    rate = summary["activity_rate"]
    rate_text = "未知" if rate.get("value") is None else f"{rate['value'] * 100:.1f}%"
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{esc(summary['title'])}</title>
<style>body{{font-family:"Segoe UI","Microsoft YaHei",sans-serif;margin:32px;color:#1a2332;background:#f7f4ee}}
main{{max-width:760px;background:#fff;padding:28px;border:1px solid #e4ddd0}} h1{{font-size:22px}} li{{margin:4px 0}}</style>
</head><body><main>
<h1>{esc(summary['title'])}</h1>
<p>{esc(summary['range_label'])}</p>
<p>消息 {esc(summary['messages'])} 条，活跃成员 {esc(summary['active_members'])}，活跃率 {esc(rate_text)}。</p>
<p>{esc(rate.get('label'))}</p>
<h2>成员</h2><ul>{members or '<li>没有可展示的成员</li>'}</ul>
<h2>关键词</h2><ul>{words or '<li>没有可展示的词</li>'}</ul>
<p>{esc(summary['disclaimer'])}</p>
<p>模板 {esc(summary['template_version'])}，口径 {esc(summary['algorithm_version'])}，时区 {esc(summary['timezone'])}。</p>
</main></body></html>"""


def generate_report(db: Session, group: ChatGroup, kind: str, start: date, end: date) -> Report:
    validate_period(kind, start, end)
    stats = group_stats(db, group, start, end)
    members = member_stats(db, group, start, end)["members"][:10]
    words = word_stats(db, group.id, start, end, limit=10)["tokens"]
    titles = {"daily": "日报", "weekly": "周报", "monthly": "月报", "yearly": "年度报告"}
    summary = {
        "title": f"{group.name}{titles.get(kind, '报告')}",
        "kind": kind,
        "range_label": f"{start.isoformat()} 至 {end.isoformat()}（不含结束日）",
        "messages": stats["totals"]["messages"],
        "active_members": stats["totals"]["active_members"],
        "activity_rate": stats["activity_rate"],
        "top_members": [
            {"display_name": item["display_name"], "messages": item["messages"], "external_id": item["external_id"]}
            for item in members
        ],
        "top_words": words,
        "coverage": stats["coverage"],
        "disclaimer": "本报告只填入可复核的计数和关键词，不生成语义总结，也不推断个人特征。",
        "template_version": REPORT_TEMPLATE,
        "algorithm_version": stats["algorithm_version"],
        "timezone": stats["range"]["timezone"],
    }
    document = render_html(summary)
    report = Report(
        group_id=group.id,
        kind=kind,
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        template_version=REPORT_TEMPLATE,
        generated_at=now_ms(),
        local_ref="",
        summary=summary,
    )
    db.add(report)
    db.flush()
    from app.core.config import data_dir

    folder = data_dir() / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    relative = f"reports/{report.id}.html"
    (data_dir() / relative).write_text(document, encoding="utf-8")
    report.local_ref = relative
    audit(db, "report.generate", "ok", group.id, detail=kind)
    db.commit()
    return report
