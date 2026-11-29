"""資料表建立（AC-2.1、AC-15.1、NF-14：幂等）。

功能實作位置：
1. DDL          L13  八張表的 CREATE TABLE IF NOT EXISTS
2. _add_session L93  舊庫補 session_id 欄位與索引（AC-31-B.1）
3. init_schema  L104 依序執行並 commit
"""

from __future__ import annotations

import aiosqlite

DDL = (
    """
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER NOT NULL,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        payload TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        session_id TEXT NOT NULL DEFAULT ''
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id)",
    """
    CREATE TABLE IF NOT EXISTS mcp_servers (
        name TEXT PRIMARY KEY,
        config TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skills (
        name TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        content TEXT NOT NULL,
        enabled INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS patches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER NOT NULL,
        requester_id INTEGER NOT NULL,
        approver_id INTEGER,
        request TEXT NOT NULL,
        diff TEXT NOT NULL,
        state TEXT NOT NULL,
        snapshot_ref TEXT,
        test_output TEXT,
        error TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS observations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_obs_chat_user ON observations(chat_id, user_id, id)",
    """
    CREATE TABLE IF NOT EXISTS impressions (
        scope TEXT NOT NULL,
        chat_id INTEGER NOT NULL,
        subject_id INTEGER NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL,
        observed INTEGER NOT NULL DEFAULT 0,
        cursor_id INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (scope, chat_id, subject_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS bot_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS bot_messages (
        chat_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL,
        session_id TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        row_id INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (chat_id, message_id)
    )
    """,
)


async def _add_session(conn: aiosqlite.Connection) -> None:
    """舊庫的 messages 沒有 session_id：補欄位後才建索引，新庫直接跳過。"""
    columns = await conn.execute("PRAGMA table_info(messages)")
    if not any(row[1] == "session_id" for row in await columns.fetchall()):
        await conn.execute("ALTER TABLE messages ADD COLUMN session_id TEXT NOT NULL DEFAULT ''")
    await conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(chat_id, session_id, id)"
    )


async def init_schema(conn: aiosqlite.Connection) -> None:
    """建立所有資料表；重複呼叫無副作用。"""
    for statement in DDL:
        await conn.execute(statement)
    await _add_session(conn)
    await conn.commit()
