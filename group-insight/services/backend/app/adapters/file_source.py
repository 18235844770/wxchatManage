from __future__ import annotations

from app.core.errors import AppError


class FileSourceAdapter:
    kind = "file"

    def capabilities(self) -> dict:
        return {
            "contract": "group-insight-file-v1",
            "history": True,
            "realtime": False,
            "members": "optional",
            "attachments": "metadata-only",
            "note": "文件导入不提供实时订阅。没有成员快照时，活跃率显示为未知。",
        }

    async def health(self) -> dict:
        return {"ok": True, "status": "ready", "capabilities": self.capabilities()}

    async def list_groups(self) -> list[dict]:
        return []

    async def list_members(self, group_id: str) -> list[dict]:
        return []

    async def fetch_page(self, group_id: str, cursor: str | None) -> dict:
        raise AppError("unsupported", "文件源请使用导入接口，而不是分页采集", 409)
