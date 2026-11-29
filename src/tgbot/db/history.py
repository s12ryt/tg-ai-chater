"""對話歷史讀寫（AC-2.2、AC-2.7）；歷史以 session 隔離（AC-31-B）。

功能實作位置：
1. add_message    L19  寫入一筆並按 max_history 裁切（只裁同 session）
2. get_history    L45  依 chat_id + session 取時序歷史（limit 取最新 N 筆仍升冪）
3. seed           L70  把被回覆的那一則引進新 session
4. clear_history  L83  清除單一 chat 歷史與綁定，回傳刪除筆數
"""

from __future__ import annotations

import json
from typing import Any

import aiosqlite

from .models import MessageRow

_QUOTED_OPEN = "我回覆的是機器人這則訊息：「"
_QUOTED_CLOSE = "」"


async def add_message(
    conn: aiosqlite.Connection,
    chat_id: int,
    role: str,
    content: str,
    payload: dict[str, Any] | None = None,
    max_history: int | None = None,
    session_id: str = "",
) -> int:
    """寫入訊息；給定 max_history 時刪除該 chat 同 session 超出上限的舊訊息。"""
    cur = await conn.execute(
        "INSERT INTO messages(chat_id, role, content, payload, session_id) VALUES (?,?,?,?,?)",
        (
            chat_id,
            role,
            content,
            json.dumps(payload, ensure_ascii=False) if payload else None,
            session_id,
        ),
    )
    if max_history:
        await conn.execute(
            "DELETE FROM messages WHERE chat_id=? AND session_id=? AND id NOT IN ("
            " SELECT id FROM messages WHERE chat_id=? AND session_id=? "
            " ORDER BY id DESC LIMIT ?)",
            (chat_id, session_id, chat_id, session_id, max_history),
        )
    await conn.commit()
    return int(cur.lastrowid or 0)


async def get_history(
    conn: aiosqlite.Connection,
    chat_id: int,
    limit: int | None = None,
    session_id: str = "",
) -> list[MessageRow]:
    """取回該 session 的對話歷史，升冪排序；limit 代表只取最新 limit 筆。"""
    sql = (
        "SELECT id, chat_id, role, content, payload, created_at, session_id "
        "FROM messages WHERE chat_id=? AND session_id=?"
    )
    if limit:
        sql = f"SELECT * FROM ({sql} ORDER BY id DESC LIMIT {int(limit)}) ORDER BY id ASC"
    else:
        sql += " ORDER BY id ASC"
    cur = await conn.execute(sql, (chat_id, session_id))
    return [
        MessageRow(
            id=row[0],
            chat_id=row[1],
            role=row[2],
            content=row[3],
            payload=json.loads(row[4]) if row[4] else None,
            created_at=row[5],
            session_id=row[6],
        )
        for row in await cur.fetchall()
    ]


async def seed(conn: aiosqlite.Connection, row_id: int, session_id: str) -> int:
    """把被回覆的那一則以 user 角色引述進新 session；原列不在或不是回覆就回 0。"""
    cur = await conn.execute(
        "INSERT INTO messages(chat_id, role, content, payload, session_id) "
        "SELECT chat_id, 'user', ? || content || ?, NULL, ? FROM messages "
        "WHERE id=? AND role='assistant'",
        (_QUOTED_OPEN, _QUOTED_CLOSE, session_id, row_id),
    )
    await conn.commit()
    return cur.rowcount or 0


async def clear_history(conn: aiosqlite.Connection, chat_id: int) -> int:
    """刪除指定 chat 的所有歷史與訊息綁定，回傳刪除筆數。"""
    cur = await conn.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
    await conn.execute("DELETE FROM bot_messages WHERE chat_id=?", (chat_id,))
    await conn.commit()
    return cur.rowcount or 0
