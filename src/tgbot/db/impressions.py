"""印象側寫存取（AC-15.5 ~ 15.8）。

功能實作位置：
1. upsert_impression   L22  依 (scope, chat_id, subject_id) 覆寫
2. get_impression      L56  單筆查詢，查無回 None
3. list_impressions    L70  依 scope + subject 列出，更新時間新到舊
4. remove_impressions  L90  清除某人所有 scope 的側寫
"""

from __future__ import annotations

import aiosqlite

from .models import ImpressionRow, Scope

_COLUMNS = "scope, chat_id, subject_id, name, summary, observed, cursor_id, updated_at"
_NOW = "strftime('%Y-%m-%d %H:%M:%f','now')"


def _row(values: tuple) -> ImpressionRow:
    return ImpressionRow(Scope(values[0]), *values[1:])


async def upsert_impression(
    conn: aiosqlite.Connection,
    *,
    scope: Scope,
    chat_id: int,
    subject_id: int,
    summary: str,
    name: str = "",
    observed: int = 0,
    cursor_id: int = 0,
    updated_at: str | None = None,
) -> None:
    """新增或覆寫一筆側寫；updated_at 省略時使用資料庫當下時間。"""
    stamp = "?" if updated_at else _NOW
    params: tuple = (scope.value, chat_id, subject_id, name, summary, observed, cursor_id)
    if updated_at:
        params += (updated_at,)
    await conn.execute(
        f"INSERT INTO impressions({_COLUMNS})"
        f" VALUES (?,?,?,?,?,?,?,{stamp})"
        " ON CONFLICT(scope, chat_id, subject_id) DO UPDATE SET"
        "  name=excluded.name, summary=excluded.summary, observed=excluded.observed,"
        "  cursor_id=excluded.cursor_id, updated_at=excluded.updated_at",
        params,
    )
    await conn.commit()


async def get_impression(
    conn: aiosqlite.Connection, *, scope: Scope, chat_id: int, subject_id: int
) -> ImpressionRow | None:
    """取單筆側寫；不存在回 None。"""
    cur = await conn.execute(
        f"SELECT {_COLUMNS} FROM impressions WHERE scope=? AND chat_id=? AND subject_id=?",
        (scope.value, chat_id, subject_id),
    )
    row = await cur.fetchone()
    return _row(tuple(row)) if row else None


async def list_impressions(
    conn: aiosqlite.Connection, *, scope: Scope, subject_id: int, limit: int | None = None
) -> list[ImpressionRow]:
    """列出某人在該 scope 下的全部側寫，更新時間新到舊。"""
    sql = (
        f"SELECT {_COLUMNS} FROM impressions WHERE scope=? AND subject_id=?"
        " ORDER BY updated_at DESC, chat_id DESC"
    )
    if limit:
        sql += f" LIMIT {int(limit)}"
    cur = await conn.execute(sql, (scope.value, subject_id))
    return [_row(tuple(row)) for row in await cur.fetchall()]


async def remove_impressions(conn: aiosqlite.Connection, subject_id: int) -> int:
    """刪除某人所有 scope 的側寫，回傳刪除筆數。"""
    cur = await conn.execute("DELETE FROM impressions WHERE subject_id=?", (subject_id,))
    await conn.commit()
    return cur.rowcount or 0
