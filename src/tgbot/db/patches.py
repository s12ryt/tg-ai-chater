"""補丁紀錄與狀態機（AC-2.5、AC-2.6、AC-6.13）。

功能實作位置：
1. PatchStateError      L19  非法轉移與不存在補丁
2. create_patch         L23  建立 pending 補丁
3. get_patch/list_patches L40 查詢（可依狀態過濾，新到舊）
4. set_patch_state      L63  依 ALLOWED 表驗證後轉移
5. record_patch_result  L82  記錄快照 ref / 測試輸出 / 錯誤
"""

from __future__ import annotations

from typing import Any

import aiosqlite

from .models import ALLOWED, PatchRow, PatchState


class PatchStateError(Exception):
    """補丁不存在或狀態轉移不合法。"""


async def create_patch(
    conn: aiosqlite.Connection, chat_id: int, requester_id: int, request: str, diff: str
) -> int:
    """建立補丁紀錄，初始狀態為 pending。"""
    cur = await conn.execute(
        "INSERT INTO patches(chat_id, requester_id, request, diff, state) VALUES (?,?,?,?,?)",
        (chat_id, requester_id, request, diff, PatchState.PENDING.value),
    )
    await conn.commit()
    return int(cur.lastrowid or 0)


_COLUMNS = (
    "SELECT id, chat_id, requester_id, approver_id, request, diff, state, "
    "snapshot_ref, test_output, error, created_at FROM patches"
)


def _row(row: tuple[Any, ...]) -> PatchRow:
    return PatchRow(
        id=row[0],
        chat_id=row[1],
        requester_id=row[2],
        approver_id=row[3],
        request=row[4],
        diff=row[5],
        state=PatchState(row[6]),
        snapshot_ref=row[7],
        test_output=row[8],
        error=row[9],
        created_at=row[10],
    )


async def get_patch(conn: aiosqlite.Connection, patch_id: int) -> PatchRow | None:
    cur = await conn.execute(f"{_COLUMNS} WHERE id=?", (patch_id,))
    row = await cur.fetchone()
    return _row(row) if row else None


async def list_patches(
    conn: aiosqlite.Connection, state: PatchState | None = None
) -> list[PatchRow]:
    if state is None:
        cur = await conn.execute(f"{_COLUMNS} ORDER BY id DESC")
    else:
        cur = await conn.execute(f"{_COLUMNS} WHERE state=? ORDER BY id DESC", (state.value,))
    return [_row(row) for row in await cur.fetchall()]


async def set_patch_state(
    conn: aiosqlite.Connection,
    patch_id: int,
    state: PatchState,
    actor_id: int | None = None,
) -> None:
    """依狀態機轉移；不合法或補丁不存在時拋出 PatchStateError。"""
    row = await get_patch(conn, patch_id)
    if row is None:
        raise PatchStateError(f"補丁 {patch_id} 不存在")
    if state not in ALLOWED[row.state]:
        raise PatchStateError(f"補丁 {patch_id} 無法由 {row.state.value} 轉為 {state.value}")
    if state is PatchState.APPROVED and actor_id is not None:
        await conn.execute(
            "UPDATE patches SET state=?, approver_id=? WHERE id=?",
            (state.value, actor_id, patch_id),
        )
    else:
        await conn.execute("UPDATE patches SET state=? WHERE id=?", (state.value, patch_id))
    await conn.commit()


async def record_patch_result(
    conn: aiosqlite.Connection,
    patch_id: int,
    snapshot_ref: str | None = None,
    test_output: str | None = None,
    error: str | None = None,
) -> None:
    """記錄執行結果；未提供的欄位保留原值。"""
    updates = {"snapshot_ref": snapshot_ref, "test_output": test_output, "error": error}
    pairs = [(k, v) for k, v in updates.items() if v is not None]
    if not pairs:
        return
    clause = ", ".join(f"{k}=?" for k, _ in pairs)
    await conn.execute(
        f"UPDATE patches SET {clause} WHERE id=?", (*[v for _, v in pairs], patch_id)
    )
    await conn.commit()
