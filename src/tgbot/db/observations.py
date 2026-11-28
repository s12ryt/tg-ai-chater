"""旁觀訊息原文存取（AC-15.1 ~ 15.4、NF-16：不碰 messages 表）。

功能實作位置：
1. add_observation       L22  寫入一筆並按 window 裁切該 (chat, user)
2. recent_observations   L48  取時序觀察（可只取某人、可只取最新 N 筆）
3. pending_count         L70  以游標計算未摘要筆數
4. latest_observation_id L80  目前最大 id（游標推進用）
5. clear_observations    L90  清除單一 chat 的觀察
"""

from __future__ import annotations

import aiosqlite

from .models import ObservationRow

_COLUMNS = "id, chat_id, user_id, name, content, created_at"


async def add_observation(
    conn: aiosqlite.Connection,
    chat_id: int,
    user_id: int,
    name: str,
    content: str,
    *,
    window: int | None = None,
) -> int:
    """寫入觀察；給定 window 時只保留該 (chat, user) 最近 window 筆。"""
    cur = await conn.execute(
        "INSERT INTO observations(chat_id, user_id, name, content) VALUES (?,?,?,?)",
        (chat_id, user_id, name, content),
    )
    if window:
        await conn.execute(
            "DELETE FROM observations WHERE chat_id=? AND user_id=? AND id NOT IN ("
            " SELECT id FROM observations WHERE chat_id=? AND user_id=?"
            " ORDER BY id DESC LIMIT ?)",
            (chat_id, user_id, chat_id, user_id, window),
        )
    await conn.commit()
    return int(cur.lastrowid or 0)


async def recent_observations(
    conn: aiosqlite.Connection,
    chat_id: int,
    *,
    user_id: int | None = None,
    limit: int | None = None,
) -> list[ObservationRow]:
    """升冪回傳觀察；limit 代表只取最新 limit 筆（仍升冪）。"""
    where = "chat_id=?"
    params: tuple[int, ...] = (chat_id,)
    if user_id is not None:
        where += " AND user_id=?"
        params += (user_id,)
    sql = f"SELECT {_COLUMNS} FROM observations WHERE {where}"
    if limit:
        sql = f"SELECT * FROM ({sql} ORDER BY id DESC LIMIT {int(limit)}) ORDER BY id ASC"
    else:
        sql += " ORDER BY id ASC"
    cur = await conn.execute(sql, params)
    return [ObservationRow(*row) for row in await cur.fetchall()]


async def pending_count(
    conn: aiosqlite.Connection, chat_id: int, *, user_id: int | None = None, after: int = 0
) -> int:
    """回傳 id 大於 after 的觀察筆數。"""
    where = "chat_id=? AND id>?"
    params: tuple[int, ...] = (chat_id, after)
    if user_id is not None:
        where += " AND user_id=?"
        params += (user_id,)
    cur = await conn.execute(f"SELECT COUNT(*) FROM observations WHERE {where}", params)
    row = await cur.fetchone()
    return int(row[0] if row else 0)


async def latest_observation_id(
    conn: aiosqlite.Connection, chat_id: int, *, user_id: int | None = None
) -> int:
    """回傳最大 observation id；無資料回 0。"""
    where = "chat_id=?"
    params: tuple[int, ...] = (chat_id,)
    if user_id is not None:
        where += " AND user_id=?"
        params += (user_id,)
    cur = await conn.execute(f"SELECT MAX(id) FROM observations WHERE {where}", params)
    row = await cur.fetchone()
    return int(row[0] or 0) if row else 0


async def clear_observations(conn: aiosqlite.Connection, chat_id: int) -> int:
    """刪除指定 chat 的所有觀察，回傳刪除筆數。"""
    cur = await conn.execute("DELETE FROM observations WHERE chat_id=?", (chat_id,))
    await conn.commit()
    return cur.rowcount or 0
