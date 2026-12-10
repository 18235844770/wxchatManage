from app.modules.ingestion.chatlab import chatlab_document_to_records, expand_import_line


def test_chatlab_to_records():
    payload = {
        "meta": {"name": "周末活动群", "type": "group", "groupId": "demo@chatroom"},
        "members": [
            {"platformId": "member-a", "accountName": "甲"},
            {"platformId": "member-b", "accountName": "乙"},
        ],
        "messages": [
            {
                "sender": "member-a",
                "accountName": "甲",
                "timestamp": 1767571200,
                "type": 0,
                "content": "周末一起去爬山吗",
                "platformMessageId": "m1",
            }
        ],
    }
    records = chatlab_document_to_records(payload)
    assert any(item.get("record_type") == "snapshot" for item in records)
    message = next(item for item in records if item.get("record_type") == "message")
    assert message["external_id"] == "m1"
    assert message["group_id"] == "demo@chatroom"
    assert message["sent_at_ms"] == 1767571200000


def test_expand_import_line():
    assert len(expand_import_line({"record_type": "message", "group_id": "g", "external_id": "1", "sent_at_ms": 1, "type": "text", "sender_id": "a"})) == 1