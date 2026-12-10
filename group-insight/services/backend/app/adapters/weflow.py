from __future__ import annotations

from typing import Any
from urllib.parse import quote, urljoin

import httpx

from app.core.constants import WEFLOW_CONTRACT_LOCKED, WEFLOW_CONTRACT_VERSION
from app.core.errors import AppError
from app.core.timeutil import is_loopback_url
from app.modules.ingestion.chatlab import chatlab_document_to_records, snapshot_from_members


class WeFlowAdapter:
    """WeFlow localhost HTTP API (documented contract weflow-http-api-v1)."""

    kind = "weflow"

    def __init__(self, config: dict | None = None):
        self.config = config or {}

    def capabilities(self) -> dict:
        configured = bool(self.config.get("base_url") and self.config.get("access_token"))
        return {
            "contract": WEFLOW_CONTRACT_VERSION,
            "contract_locked": WEFLOW_CONTRACT_LOCKED,
            "history": configured,
            "realtime": False,
            "members": configured,
            "attachments": "metadata-only",
            "ingest_enabled": configured and WEFLOW_CONTRACT_LOCKED,
            "note": "通过本机 WeFlow API 读取已导出会话。只访问回环地址，令牌仅存本地配置。",
        }

    def _base_url(self) -> str:
        base = str(self.config.get("base_url") or "http://127.0.0.1:5031").strip()
        if not base:
            raise AppError("source_not_configured", "未配置 WeFlow 地址", 409)
        if not is_loopback_url(base):
            raise AppError("validation_error", "WeFlow 地址必须是回环地址", 422)
        return base if base.endswith("/") else base + "/"

    def _token(self) -> str:
        token = str(self.config.get("access_token") or "").strip()
        if not token:
            raise AppError("source_not_configured", "未配置 WeFlow API Token", 409)
        return token

    def _request(self, path: str, *, params: dict | None = None) -> dict[str, Any]:
        if not WEFLOW_CONTRACT_LOCKED:
            raise AppError("source_unverified", "WeFlow 契约未锁定，已拒绝采集", 409)
        url = urljoin(self._base_url(), path.lstrip("/"))
        headers = {"Authorization": f"Bearer {self._token()}"}
        with httpx.Client(timeout=30.0, trust_env=False, follow_redirects=False) as client:
            response = client.get(url, params=params, headers=headers)
        if response.status_code == 401:
            raise AppError("source_auth_failed", "WeFlow API Token 无效", 401)
        if response.status_code >= 400:
            raise AppError("source_unreachable", f"WeFlow 请求失败（{response.status_code}）", 502)
        try:
            return response.json()
        except ValueError as exc:
            raise AppError("source_unreachable", "WeFlow 返回非 JSON 响应", 502) from exc

    async def health(self) -> dict:
        capabilities = self.capabilities()
        if not self.config.get("base_url"):
            return {"ok": False, "status": "not_configured", "capabilities": capabilities}
        if not is_loopback_url(str(self.config.get("base_url"))):
            return {"ok": False, "status": "rejected", "reason": "仅允许回环地址", "capabilities": capabilities}
        try:
            base = self._base_url()
            with httpx.Client(timeout=2.0, trust_env=False, follow_redirects=False) as client:
                response = client.get(urljoin(base, "health"))
            if response.status_code != 200:
                return {"ok": False, "status": "disconnected", "capabilities": capabilities}
            if self.config.get("access_token"):
                probe = self._request("api/v1/sessions", params={"limit": 1, "format": "chatlab"})
                if probe.get("sessions") is None and probe.get("success") is False:
                    return {"ok": False, "status": "auth_failed", "capabilities": capabilities}
            return {"ok": True, "status": "ready", "contract": WEFLOW_CONTRACT_VERSION, "capabilities": capabilities}
        except AppError as exc:
            return {"ok": False, "status": exc.code, "capabilities": capabilities}
        except httpx.HTTPError:
            return {"ok": False, "status": "disconnected", "capabilities": capabilities}

    def list_group_sessions(self, *, keyword: str = "", limit: int = 200) -> list[dict]:
        payload = self._request("api/v1/sessions", params={"format": "chatlab", "keyword": keyword or None, "limit": limit})
        sessions = payload.get("sessions") or []
        groups = []
        for item in sessions:
            if not isinstance(item, dict):
                continue
            session_id = str(item.get("id") or item.get("username") or "").strip()
            if not session_id:
                continue
            session_type = str(item.get("type") or "").lower()
            if session_type and session_type not in {"group"} and not session_id.endswith("@chatroom"):
                continue
            if not session_id.endswith("@chatroom") and session_type != "group":
                continue
            groups.append(
                {
                    "id": session_id,
                    "name": str(item.get("name") or item.get("displayName") or session_id),
                    "message_count": int(item.get("messageCount") or 0),
                    "last_message_at": item.get("lastMessageAt"),
                }
            )
        return groups

    def fetch_group_members(self, chatroom_id: str) -> list[dict]:
        payload = self._request(
            "api/v1/group-members",
            params={"chatroomId": chatroom_id, "forceRefresh": 1},
        )
        return list(payload.get("members") or [])

    def pull_session_page(self, session_id: str, *, offset: int = 0, since: int | None = None, limit: int = 5000) -> dict:
        encoded = quote(session_id, safe="")
        params: dict[str, Any] = {"limit": min(max(limit, 1), 5000), "offset": max(offset, 0)}
        if since is not None:
            params["since"] = since
        return self._request(f"api/v1/sessions/{encoded}/messages", params=params)

    def iter_session_records(self, session_id: str, group_name: str) -> list[dict]:
        offset = 0
        since: int | None = None
        records: list[dict] = []
        members_fetched = False
        while True:
            page = self.pull_session_page(session_id, offset=offset, since=since)
            if not members_fetched:
                members = page.get("members") or []
                if not members:
                    members = self.fetch_group_members(session_id)
                if members:
                    from app.core.timeutil import now_ms

                    records.append(
                        snapshot_from_members(
                            session_id,
                            group_name,
                            members,
                            captured_at_ms=now_ms(),
                            completeness="complete",
                        )
                    )
                members_fetched = True
            records.extend(chatlab_document_to_records({**page, "meta": {**(page.get("meta") or {}), "groupId": session_id, "name": group_name}}))
            sync = page.get("sync") or {}
            if not sync.get("hasMore"):
                break
            next_offset = sync.get("nextOffset")
            next_since = sync.get("nextSince")
            if next_since is not None:
                since = int(next_since)
            if next_offset is not None:
                offset = int(next_offset)
            else:
                offset += 5000
        return records

    async def list_groups(self) -> list[dict]:
        return self.list_group_sessions()

    async def list_members(self, group_id: str) -> list[dict]:
        return self.fetch_group_members(group_id)

    async def fetch_page(self, group_id: str, cursor: str | None) -> dict:
        raise AppError("unsupported", "请使用 sources pull 接口从 WeFlow 导入", 409)