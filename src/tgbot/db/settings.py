"""機器人設定（key / value）持久化（AC-19.3）。

功能實作位置：
1. CONTEXT_LIMIT : 上下文總量（tokens）的設定鍵
2. get_setting   : 取設定值，缺少回 None
3. set_setting   : 新增或覆寫設定值
"""

from __future__ import annotations

import aiosqlite

CONTEXT_LIMIT = "context_limit"


async def get_setting(conn: aiosqlite.Connection, key: str) -> str | None:
    cur = await conn.execute("SELECT value FROM bot_settings WHERE key=?", (key,))
    row = await cur.fetchone()
    return row[0] if row else None


async def set_setting(conn: aiosqlite.Connection, key: str, value: str) -> None:
    await conn.execute(
        "INSERT INTO bot_settings(key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    await conn.commit()
