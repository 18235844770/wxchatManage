from __future__ import annotations

from typing import Protocol


class ChatDataSource(Protocol):
    kind: str

    async def health(self) -> dict: ...

    async def list_groups(self) -> list[dict]: ...

    async def list_members(self, group_id: str) -> list[dict]: ...

    async def fetch_page(self, group_id: str, cursor: str | None) -> dict: ...

    def capabilities(self) -> dict: ...
