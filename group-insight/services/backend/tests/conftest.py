import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("GROUP_INSIGHT_TOKEN", "test-token")
os.environ.setdefault("GROUP_INSIGHT_SCHEDULER", "0")
os.environ.setdefault("GROUP_INSIGHT_HOST", "127.0.0.1")
os.environ.setdefault("GROUP_INSIGHT_TEST_HOOKS", "1")

AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GROUP_INSIGHT_TOKEN", "test-token")
    monkeypatch.setenv("GROUP_INSIGHT_SCHEDULER", "0")
    monkeypatch.setenv("GROUP_INSIGHT_HOST", "127.0.0.1")
    monkeypatch.setenv("GROUP_INSIGHT_TEST_HOOKS", "1")
    monkeypatch.setenv("GROUP_INSIGHT_DATA_DIR", str(tmp_path))
    from app.core.config import reset_settings
    from app.core.db import reset_engine

    reset_settings()
    reset_engine()
    from app.main import create_app

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
    reset_engine()
    reset_settings()


def import_sample(client: TestClient) -> dict:
    response = client.post("/api/v1/imports/sample", headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert "UNIQUE_SECRET_TEXT_xyz" not in response.text
    return body
