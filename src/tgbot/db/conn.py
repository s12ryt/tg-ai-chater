"""資料庫連線（建立父目錄、啟用 WAL 與外鍵、初始化 schema）。

功能實作位置：
1. open_db  L15  建立目錄 -> 連線 -> PRAGMA -> init_schema
"""

from __future__ import annotations

from pathlib import Path

import aiosqlite

from .schema import init_schema


async def open_db(path: str | Path) -> aiosqlite.Connection:
    """開啟 SQLite 連線並確保 schema 就緒。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(target)
    await conn.execute("PRAGMA journal_mode=WAL")
    await conn.execute("PRAGMA foreign_keys=ON")
    await init_schema(conn)
    return conn
