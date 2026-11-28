"""MCP 門面：把 spec 正規化、連線管理與工具聚合包成單一入口。

功能實作位置：
- McpHub.install()   : 連線並回傳工具名稱（AC-4.7）
- McpHub.uninstall() : 斷線釋放（AC-4.8）
- McpHub.restore()   : 啟動時把 DB 既有設定重新連上
- McpHub.registry    : 給 agent 的 ToolRegistry（AC-4.10）
"""

from __future__ import annotations

import json
from typing import Any

from .manager import McpError, McpManager, default_connector
from .registry import ToolRegistry
from .spec import ServerSpec, normalize_server


class McpHub:
    def __init__(self, *, timeout: float, connector=default_connector) -> None:
        self._manager = McpManager(connector=connector, timeout=timeout)
        self.registry = ToolRegistry(self._manager)

    async def install(self, spec: ServerSpec) -> tuple[str, ...]:
        tools = await self._manager.connect(spec)
        return tuple(t.name for t in tools)

    async def uninstall(self, name: str) -> bool:
        return await self._manager.disconnect(name)

    async def restore(self, rows: list[Any]) -> list[str]:
        failures: list[str] = []
        for row in rows:
            try:
                await self.install(normalize_server(row.name, json.loads(row.config)))
            except (McpError, ValueError, json.JSONDecodeError) as exc:
                failures.append(f"{row.name}: {exc}")
        return failures

    async def aclose(self) -> None:
        await self._manager.aclose()
