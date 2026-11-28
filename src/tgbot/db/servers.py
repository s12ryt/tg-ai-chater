"""MCP server 設定持久化（AC-2.3）。

功能實作位置：
1. upsert_server  L17  依名稱覆寫設定
2. get_server     L28  取單一設定，缺少回 None
3. list_servers   L38  依名稱排序列出
4. remove_server  L46  依名移除並回報是否存在
"""

from __future__ import annotations

import json
from typing import Any

import aiosqlite

from .models import ServerRow


async def upsert_server(conn: aiosqlite.Connection, name: str, config: dict[str, Any]) -> None:
    """新增或覆寫 server 設定。"""
    await conn.execute(
        "INSERT INTO mcp_servers(name, config) VALUES (?,?) "
        "ON CONFLICT(name) DO UPDATE SET config=excluded.config",
        (name, json.dumps(config, ensure_ascii=False)),
    )
    await conn.commit()


def _row(row: tuple[Any, ...]) -> ServerRow:
    return ServerRow(name=row[0], config=json.loads(row[1]), created_at=row[2])


async def get_server(conn: aiosqlite.Connection, name: str) -> ServerRow | None:
    cur = await conn.execute(
        "SELECT name, config, created_at FROM mcp_servers WHERE name=?", (name,)
    )
    row = await cur.fetchone()
    return _row(row) if row else None


async def list_servers(conn: aiosqlite.Connection) -> list[ServerRow]:
    cur = await conn.execute("SELECT name, config, created_at FROM mcp_servers ORDER BY name ASC")
    return [_row(row) for row in await cur.fetchall()]


async def remove_server(conn: aiosqlite.Connection, name: str) -> bool:
    cur = await conn.execute("DELETE FROM mcp_servers WHERE name=?", (name,))
    await conn.commit()
    return bool(cur.rowcount)
