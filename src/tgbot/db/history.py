"""對話歷史讀寫（AC-2.2、AC-2.7）。

功能實作位置：
1. add_message    L18  寫入一筆並按 max_history 裁切
2. get_history    L40  依 chat_id 取時序歷史（limit 取最新 N 筆仍升冪）
3. clear_history  L58  清除單一 chat 歷史並回傳刪除筆數
"""

from __future__ import annotations

import json
from typing import Any

import aiosqlite

from .models import MessageRow


async def add_message(
    conn: aiosqlite.Connection,
    chat_id: int,
    role: str,
    content: str,
    payload: dict[str, Any] | None = None,
    max_history: int | None = None,
) -> int:
    """寫入訊息；給定 max_history 時刪除該 chat 超出上限的舊訊息。"""
    cur = await conn.execute(
        "INSERT INTO messages(chat_id, role, content, payload) VALUES (?,?,?,?)",
        (chat_id, role, content, json.dumps(payload, ensure_ascii=False) if payload else None),
    )
    if max_history:
        await conn.execute(
            "DELETE FROM messages WHERE chat_id=? AND id NOT IN ("
            " SELECT id FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?)",
            (chat_id, chat_id, max_history),
        )
    await conn.commit()
    return int(cur.lastrowid or 0)


async def get_history(
    conn: aiosqlite.Connection, chat_id: int, limit: int | None = None
) -> list[MessageRow]:
    """取回對話歷史，升冪排序；limit 代表只取最新 limit 筆。"""
    sql = "SELECT id, chat_id, role, content, payload, created_at FROM messages WHERE chat_id=?"
    if limit:
        sql = f"SELECT * FROM ({sql} ORDER BY id DESC LIMIT {int(limit)}) ORDER BY id ASC"
    else:
        sql += " ORDER BY id ASC"
    cur = await conn.execute(sql, (chat_id,))
    return [
        MessageRow(
            id=row[0],
            chat_id=row[1],
            role=row[2],
            content=row[3],
            payload=json.loads(row[4]) if row[4] else None,
            created_at=row[5],
        )
        for row in await cur.fetchall()
    ]


async def clear_history(conn: aiosqlite.Connection, chat_id: int) -> int:
    """刪除指定 chat 的所有歷史，回傳刪除筆數。"""
    cur = await conn.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
    await conn.commit()
    return cur.rowcount or 0
