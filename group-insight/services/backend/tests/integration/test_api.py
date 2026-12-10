from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from app.fixtures.sample import SECRET_TEXT, build_sample
from app.models.tables import ChatGroup, Message
from tests.conftest import AUTH, import_sample


def _demo(client):
    groups = client.get("/api/v1/groups", headers=AUTH).json()["items"]
    return next(item for item in groups if item["external_id"] == "demo-group")


def _reading(client):
    groups = client.get("/api/v1/groups", headers=AUTH).json()["items"]
    return next(item for item in groups if item["external_id"] == "reading-group")


def test_health_has_no_secrets(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "token" not in response.text.lower()
    assert client.get("/api/v1/groups").status_code == 401
    denied = client.get("/api/v1/groups", headers={"Authorization": "Bearer wrong"})
    assert denied.status_code == 401
    assert set(denied.json()) == {"code", "message", "request_id"}
    assert "traceback" not in denied.text


def test_sample_import_counters_and_authorization(client, tmp_path):
    body = import_sample(client)
    assert body["counters"]["inserted"] == 14
    assert body["counters"]["rejected_unauthorized"] == 1
    assert body["counters"]["snapshots"] == 2
    assert body["counters"]["errors"] == 0
    groups = client.get("/api/v1/groups", headers=AUTH).json()["items"]
    assert {item["external_id"] for item in groups} == {"demo-group", "reading-group"}
    log = (tmp_path / "app.log").read_text(encoding="utf-8")
    assert SECRET_TEXT not in log
    from app.core.db import SessionLocal

    db = SessionLocal()
    try:
        stored = db.scalar(select(func.count()).select_from(Message).where(Message.text.contains(SECRET_TEXT)))
        assert stored == 0
    finally:
        db.close()


def test_duplicate_import_does_not_increase_messages(client):
    import_sample(client)
    demo = _demo(client)
    before = client.get("/api/v1/stats/groups/" + demo["id"], headers=AUTH, params={"start": "2026-01-05", "end": "2026-01-08"}).json()
    second = import_sample(client)
    after = client.get("/api/v1/stats/groups/" + demo["id"], headers=AUTH, params={"start": "2026-01-05", "end": "2026-01-08"}).json()
    assert second["counters"]["inserted"] == 0
    assert second["counters"]["duplicated"] == 14
    assert before["totals"]["messages"] == after["totals"]["messages"] == 11


def test_core_metrics(client):
    import_sample(client)
    demo = _demo(client)
    params = {"start": "2026-01-05", "end": "2026-01-08"}
    stats = client.get(f"/api/v1/stats/groups/{demo['id']}", headers=AUTH, params=params).json()
    assert stats["totals"]["messages"] == 11
    assert stats["totals"]["active_members"] == 3
    assert stats["totals"]["calendar_days"] == 3
    assert stats["cache_messages"] == 11
    assert stats["activity_rate"]["value"] == 0.75
    assert stats["activity_rate"]["reliable"] is True
    assert stats["activity_rate"]["denominator"] == 4
    assert stats["coverage"]["range_within_imported_span"] is True
    assert stats["coverage"]["note"]
    types = {item["type"]: item["count"] for item in stats["type_distribution"]}
    assert types["text"] == 10
    assert types["image"] == 1
    assert types["system"] == 1
    assert len(stats["segments"]) == 6
    assert stats["segments"][0]["messages"] == 4
    assert stats["segments"][0]["participants"] == 3
    assert stats["segments"][-1]["messages"] == 3
    assert "不代表成员离线" in stats["silence"]["note"]
    sample = build_sample()
    times = sorted(
        item["sent_at_ms"]
        for item in sample["records"]
        if item.get("group_id") == "demo-group" and item.get("type") not in {None, "system"} and item.get("record_type") != "snapshot"
    )
    gaps = [right - left for left, right in zip(times, times[1:])]
    assert stats["silence"]["max_ms"] == max(gaps)

    heatmap = client.get(f"/api/v1/stats/groups/{demo['id']}/heatmap", headers=AUTH, params=params).json()
    assert heatmap["matrix"][0][10] == 4
    assert heatmap["matrix"][0][11] == 1
    assert heatmap["matrix"][1][9] == 2
    assert heatmap["matrix"][1][12] == 1
    assert heatmap["matrix"][2][15] == 3

    members = client.get(f"/api/v1/stats/groups/{demo['id']}/members", headers=AUTH, params=params).json()["members"]
    by_external = {item["external_id"]: item for item in members}
    assert by_external["member-a"]["messages"] == 5
    assert by_external["member-a"]["rank"] == 1
    assert by_external["member-b"]["messages"] == 3
    assert by_external["member-b"]["rank"] == 2
    assert by_external["member-c"]["rank"] == 2
    assert by_external["member-d"]["messages"] == 0
    assert by_external["member-d"]["rank"] == 4
    texts = [
        item["text"]
        for item in sample["records"]
        if item.get("group_id") == "demo-group" and item.get("type", "text") == "text" and str(item.get("text") or "").strip()
    ]
    assert by_external["member-a"]["text_chars"] == sum(len(text) for text in texts if text and item_sender(sample, text) == "member-a")

    graph = client.get(f"/api/v1/stats/groups/{demo['id']}/interactions", headers=AUTH, params=params).json()
    assert "不推断" in graph["disclaimer"]
    id_map = {item["id"]: item["external_id"] for item in graph["merged"]["metrics"]}
    reply = {
        (id_map[link["source"]], id_map[link["target"]]): link["value"]
        for link in graph["by_type"]["reply"]["links"]
    }
    mention = {
        (id_map[link["source"]], id_map[link["target"]]): link["value"]
        for link in graph["by_type"]["mention"]["links"]
    }
    assert reply == {("member-a", "member-b"): 2}
    assert mention == {("member-b", "member-a"): 1}
    assert "member-d" not in {item["external_id"] for item in graph["merged"]["nodes"]}

    words = client.get(f"/api/v1/stats/groups/{demo['id']}/words", headers=AUTH, params=params).json()
    tokens = {item["token"] for item in words["tokens"]}
    assert "爬山" in tokens
    assert "hello" in tokens
    assert "100" not in tokens
    assert not any("example" in token for token in tokens)

    found = client.get("/api/v1/search", headers=AUTH, params={"q": "收到", "group_id": demo["id"]}).json()
    assert len(found["items"]) == 2
    assert client.get("/api/v1/search", headers=AUTH, params={"q": "周六早上", "group_id": demo["id"]}).json()["items"]
    assert client.get("/api/v1/search", headers=AUTH, params={"q": "🙂", "group_id": demo["id"]}).json()["items"]
    assert client.get("/api/v1/search", headers=AUTH, params={"q": "hello", "group_id": demo["id"]}).json()["items"]
    assert client.get("/api/v1/search", headers=AUTH, params={"q": SECRET_TEXT}).json()["items"] == []

    pop = client.get(
        f"/api/v1/stats/groups/{demo['id']}",
        headers=AUTH,
        params={"start": "2026-01-06", "end": "2026-01-08"},
    ).json()["pop"]
    assert pop["current"] == 6
    assert pop["previous"] == 5
    assert pop["value"] == 0.2
    early = client.get(
        f"/api/v1/stats/groups/{demo['id']}",
        headers=AUTH,
        params={"start": "2026-01-05", "end": "2026-01-06"},
    ).json()["pop"]
    assert early["reason"] == "incalculable"

    wide = client.get(
        f"/api/v1/stats/groups/{demo['id']}",
        headers=AUTH,
        params={"start": "2026-01-01", "end": "2026-01-08"},
    ).json()
    assert wide["coverage"]["range_within_imported_span"] is False
    assert wide["activity_rate"]["reliable"] is False

    reading = _reading(client)
    compared = client.get(
        "/api/v1/stats/compare",
        headers=AUTH,
        params={"group_ids": f"{demo['id']},{reading['id']}", "start": "2026-01-05", "end": "2026-01-08"},
    ).json()
    assert [item["external_id"] for item in compared["common_members"]] == ["member-a"]
    assert compared["common_members_reliable"] is True
    assert any(item["token"] == "周末" for item in compared["common_tokens"])

    overview = client.get("/api/v1/stats/overview", headers=AUTH, params=params).json()
    assert overview["totals"]["messages"] == 13
    assert overview["totals"]["active_groups"] == 2
    assert overview["totals"]["active_members"] == 4


def item_sender(sample, text):
    for record in sample["records"]:
        if record.get("text") == text and record.get("group_id") == "demo-group":
            return record.get("sender_id")
    return None


def test_timezone_boundary_and_switch(client):
    sent = int(datetime(2026, 1, 5, 0, 30, tzinfo=ZoneInfo("Asia/Shanghai")).timestamp() * 1000)
    response = client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "authorize_groups": ["edge-group"],
            "records": [
                {
                    "group_id": "edge-group",
                    "external_id": "edge-1",
                    "sender_id": "member-a",
                    "sender_name": "甲",
                    "sent_at_ms": sent,
                    "type": "text",
                    "text": "跨日",
                }
            ],
        },
    )
    assert response.status_code == 200
    group = next(item for item in client.get("/api/v1/groups", headers=AUTH).json()["items"] if item["external_id"] == "edge-group")
    messages = client.get(f"/api/v1/groups/{group['id']}/messages", headers=AUTH).json()["items"]
    assert messages[0]["local_date"] == "2026-01-05"
    patched = client.patch("/api/v1/system", headers=AUTH, json={"timezone": "UTC"})
    assert patched.status_code == 200
    messages = client.get(f"/api/v1/groups/{group['id']}/messages", headers=AUTH).json()["items"]
    assert messages[0]["local_date"] == "2026-01-04"
    assert messages[0]["local_hour"] == 16


def test_activity_rate_without_snapshot_is_unknown(client):
    client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "authorize_groups": ["plain-group"],
            "records": [
                {"group_id": "plain-group", "external_id": "p1", "sender_id": "m1", "sent_at_ms": 1767225600000, "type": "text", "text": "你好"},
                {"group_id": "plain-group", "external_id": "p2", "sender_id": "m2", "sent_at_ms": 1767225660000, "type": "text", "text": "在的"},
            ],
        },
    )
    group = next(item for item in client.get("/api/v1/groups", headers=AUTH).json()["items"] if item["external_id"] == "plain-group")
    stats = client.get(f"/api/v1/stats/groups/{group['id']}", headers=AUTH, params={"start": "2025-01-01", "end": "2027-01-01"}).json()
    assert stats["totals"]["messages"] == 2
    assert stats["activity_rate"]["value"] is None
    assert stats["activity_rate"]["reason"] == "unknown"


def test_history_correction_recomputes(client):
    payload = {
        "authorize_groups": ["edit-group"],
        "records": [
            {"group_id": "edit-group", "external_id": "e1", "sender_id": "m1", "sent_at_ms": 1767225600000, "type": "text", "text": "旧词爬山"}
        ],
    }
    client.post("/api/v1/imports?wait=true", headers=AUTH, json=payload)
    payload["records"][0]["text"] = "新词观海"
    second = client.post("/api/v1/imports?wait=true", headers=AUTH, json=payload).json()
    assert second["counters"]["updated"] == 1
    group = next(item for item in client.get("/api/v1/groups", headers=AUTH).json()["items"] if item["external_id"] == "edit-group")
    assert client.get("/api/v1/search", headers=AUTH, params={"q": "观海", "group_id": group["id"]}).json()["items"]
    assert client.get("/api/v1/search", headers=AUTH, params={"q": "爬山", "group_id": group["id"]}).json()["items"] == []
    from app.core.db import SessionLocal

    db = SessionLocal()
    try:
        assert db.scalar(select(func.count()).select_from(Message).where(Message.group_id == group["id"])) == 1
        rows = db.execute(text("SELECT body FROM messages_fts")).all()
        assert any("观海" in (row[0] or "") for row in rows)
    finally:
        db.close()


def test_resume_after_pause(client):
    records = [
        {
            "group_id": "resume-group",
            "external_id": f"row-{index}",
            "sender_id": "m1",
            "sent_at_ms": 1767225600000 + index * 1000,
            "type": "text",
            "text": f"第{index}条",
        }
        for index in range(6)
    ]
    paused = client.post(
        "/api/v1/imports?wait=true",
        headers={**AUTH, "X-Test-Stop-After": "2"},
        json={"authorize_groups": ["resume-group"], "records": records},
    ).json()
    assert paused["status"] == "paused"
    assert paused["counters"]["inserted"] == 2
    resumed = client.post(f"/api/v1/sync/jobs/{paused['id']}/retry?wait=true", headers=AUTH).json()
    assert resumed["status"] == "completed"
    assert resumed["counters"]["inserted"] == 6
    group = next(item for item in client.get("/api/v1/groups", headers=AUTH).json()["items"] if item["external_id"] == "resume-group")
    stats = client.get(f"/api/v1/stats/groups/{group['id']}", headers=AUTH, params={"start": "2020-01-01", "end": "2030-01-01"}).json()
    assert stats["totals"]["messages"] == 6


def test_missing_external_id_and_same_second(client):
    sent = 1767225600000
    response = client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "authorize_groups": ["same-second"],
            "records": [
                {"group_id": "same-second", "sender_id": "m1", "sent_at_ms": sent, "type": "text", "text": "缺标识"},
                {"group_id": "same-second", "external_id": "a", "sender_id": "m1", "sent_at_ms": sent, "type": "text", "text": "收到"},
                {"group_id": "same-second", "external_id": "b", "sender_id": "m2", "sent_at_ms": sent, "type": "text", "text": "收到"},
            ],
        },
    ).json()
    assert response["counters"]["errors"] == 1
    assert response["counters"]["inserted"] == 2
    group = next(item for item in client.get("/api/v1/groups", headers=AUTH).json()["items"] if item["external_id"] == "same-second")
    found = client.get("/api/v1/search", headers=AUTH, params={"q": "收到", "group_id": group["id"]}).json()
    assert len(found["items"]) == 2


def test_revoke_delete_backup_restore(client):
    import_sample(client)
    demo = _demo(client)
    backup = client.post("/api/v1/system/backup", headers=AUTH)
    assert backup.status_code == 200
    filename = backup.json()["filename"]
    client.post(f"/api/v1/groups/{demo['id']}/permissions/revoke", headers=AUTH)
    blocked = client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "records": [
                {
                    "group_id": "demo-group",
                    "external_id": "after-revoke",
                    "sender_id": "member-a",
                    "sent_at_ms": 1767225600000,
                    "type": "text",
                    "text": "不应入库",
                }
            ]
        },
    )
    assert blocked.json()["counters"]["rejected_unauthorized"] == 1
    assert client.get(f"/api/v1/groups/{demo['id']}/messages", headers=AUTH).status_code == 403
    assert client.delete(f"/api/v1/groups/{demo['id']}/data", headers=AUTH).status_code == 200
    assert client.get("/api/v1/search", headers=AUTH, params={"q": "爬山"}).json()["items"] == []
    restored = client.post("/api/v1/system/restore", headers=AUTH, json={"filename": filename, "confirm": True})
    assert restored.status_code == 200
    groups = client.get("/api/v1/groups", headers=AUTH).json()["items"]
    assert any(item["external_id"] == "demo-group" for item in groups)


def test_subscriptions_export_and_weflow(client):
    import_sample(client)
    demo = _demo(client)
    denied = client.post(
        "/api/v1/subscriptions",
        headers=AUTH,
        json={"group_id": demo["id"], "rule_type": "regex", "pattern": "(a+)+"},
    )
    assert denied.status_code == 422
    created = client.post(
        "/api/v1/subscriptions",
        headers=AUTH,
        json={"group_id": demo["id"], "rule_type": "exact", "pattern": "收到", "cooldown_seconds": 3600},
    )
    assert created.status_code == 200
    subscription_id = created.json()["id"]
    assert client.post(f"/api/v1/subscriptions/{subscription_id}/test", headers=AUTH, json={"text": "收到"}).json()["matched"] is True
    assert client.post(f"/api/v1/subscriptions/{subscription_id}/test", headers=AUTH, json={"text": "收到啦"}).json()["matched"] is False
    first = client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "source_name": "合成样本",
            "notify": True,
            "records": [
                {"group_id": "demo-group", "external_id": "n1", "sender_id": "member-a", "sent_at_ms": 1767600000000, "type": "text", "text": "收到"}
            ],
        },
    )
    assert first.status_code == 200
    second = client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "source_name": "合成样本",
            "notify": True,
            "records": [
                {"group_id": "demo-group", "external_id": "n2", "sender_id": "member-b", "sent_at_ms": 1767600060000, "type": "text", "text": "收到"}
            ],
        },
    )
    assert second.status_code == 200
    notices = client.get("/api/v1/notifications", headers=AUTH).json()["items"]
    assert len(notices) == 1

    exported = client.post(
        "/api/v1/exports",
        headers=AUTH,
        json={
            "group_id": demo["id"],
            "kind": "messages",
            "format": "csv",
            "start": "2026-01-05",
            "end": "2026-01-09",
            "include_personal_detail": False,
        },
    )
    assert exported.status_code == 403
    from app.fixtures.sample import at

    client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "source_name": "合成样本",
            "records": [
                {
                    "group_id": "demo-group",
                    "external_id": "formula",
                    "sender_id": "member-a",
                    "sent_at_ms": at(2026, 1, 7, 16, 0),
                    "type": "text",
                    "text": "=1+1\t<script>",
                }
            ]
        },
    )
    csv_response = client.post(
        "/api/v1/exports",
        headers=AUTH,
        json={
            "group_id": demo["id"],
            "kind": "messages",
            "format": "csv",
            "start": "2026-01-05",
            "end": "2026-01-09",
            "include_personal_detail": True,
        },
    )
    assert csv_response.status_code == 200
    assert "'=1+1" in csv_response.text
    html_response = client.post(
        "/api/v1/exports",
        headers=AUTH,
        json={
            "group_id": demo["id"],
            "kind": "messages",
            "format": "html",
            "start": "2026-01-05",
            "end": "2026-01-09",
            "include_personal_detail": True,
        },
    )
    assert "<script>" not in html_response.text
    assert "&lt;script&gt;" in html_response.text

    report = client.post(
        "/api/v1/reports",
        headers=AUTH,
        json={"group_id": demo["id"], "kind": "daily", "period_start": "2026-01-05", "period_end": "2026-01-06"},
    )
    assert report.status_code == 200
    assert "不生成语义总结" in report.json()["html"]

    source = client.post("/api/v1/sources", headers=AUTH, json={"kind": "weflow", "display_name": "WeFlow", "config": {}}).json()
    health = client.get(f"/api/v1/sources/{source['id']}/health", headers=AUTH).json()
    assert health["capabilities"]["ingest_enabled"] is False
    sync = client.post("/api/v1/sync/jobs", headers=AUTH, json={"source_id": source["id"], "mode": "incremental"})
    assert sync.status_code == 422
    pull = client.post(
        f"/api/v1/sources/{source['id']}/pull",
        headers=AUTH,
        json={"authorize_groups": ["demo@chatroom"], "session_ids": ["demo@chatroom"], "wait": True},
    )
    assert pull.status_code == 409
    rejected = client.post(
        "/api/v1/sources",
        headers=AUTH,
        json={"kind": "weflow", "display_name": "公网", "config": {"base_url": "http://example.com/health"}},
    )
    assert rejected.status_code == 422


def test_unresolved_mention_and_adjacent_messages_do_not_create_edges(client):
    client.post(
        "/api/v1/imports?wait=true",
        headers=AUTH,
        json={
            "authorize_groups": ["quiet-net"],
            "records": [
                {"group_id": "quiet-net", "external_id": "a1", "sender_id": "aa", "sender_name": "甲", "sent_at_ms": 1767225600000, "type": "text", "text": "第一条"},
                {"group_id": "quiet-net", "external_id": "a2", "sender_id": "bb", "sender_name": "乙", "sent_at_ms": 1767225660000, "type": "text", "text": "第二条", "reply_to_external_id": "missing", "mentions": ["ghost"]},
                {"group_id": "quiet-net", "external_id": "a3", "sender_id": "cc", "sender_name": "丙", "sent_at_ms": 1767225720000, "type": "text", "text": "第三条"},
            ],
        },
    )
    group = next(item for item in client.get("/api/v1/groups", headers=AUTH).json()["items"] if item["external_id"] == "quiet-net")
    graph = client.get(
        f"/api/v1/stats/groups/{group['id']}/interactions",
        headers=AUTH,
        params={"start": "2020-01-01", "end": "2030-01-01"},
    ).json()
    assert graph["by_type"]["reply"]["links"] == []
    assert graph["by_type"]["mention"]["links"] == []
    members = client.get(f"/api/v1/groups/{group['id']}/members", headers=AUTH).json()["items"]
    assert "ghost" not in {item["external_id"] for item in members}
