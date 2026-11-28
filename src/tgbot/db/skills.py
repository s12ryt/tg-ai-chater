"""Skill 持久化（AC-2.4）。

功能實作位置：
1. add_skill          L16  新增或覆寫，預設啟用
2. get_skill          L32  取單一 skill
3. list_skills        L42  列出全部或僅啟用者
4. set_skill_enabled  L53  啟停並回報是否存在
5. remove_skill       L61  移除並回報是否存在
"""

from __future__ import annotations

from typing import Any

import aiosqlite

from .models import SkillRow


async def add_skill(
    conn: aiosqlite.Connection, name: str, description: str, content: str
) -> None:
    """新增或覆寫 skill（同名視為更新，重設為啟用）。"""
    await conn.execute(
        "INSERT INTO skills(name, description, content, enabled) VALUES (?,?,?,1) "
        "ON CONFLICT(name) DO UPDATE SET description=excluded.description, "
        "content=excluded.content, enabled=1",
        (name, description, content),
    )
    await conn.commit()


def _row(row: tuple[Any, ...]) -> SkillRow:
    return SkillRow(
        name=row[0], description=row[1], content=row[2], enabled=bool(row[3]), created_at=row[4]
    )


_COLUMNS = "SELECT name, description, content, enabled, created_at FROM skills"


async def get_skill(conn: aiosqlite.Connection, name: str) -> SkillRow | None:
    cur = await conn.execute(f"{_COLUMNS} WHERE name=?", (name,))
    row = await cur.fetchone()
    return _row(row) if row else None


async def list_skills(conn: aiosqlite.Connection, enabled_only: bool = False) -> list[SkillRow]:
    sql = f"{_COLUMNS}{' WHERE enabled=1' if enabled_only else ''} ORDER BY name ASC"
    cur = await conn.execute(sql)
    return [_row(row) for row in await cur.fetchall()]


async def set_skill_enabled(conn: aiosqlite.Connection, name: str, enabled: bool) -> bool:
    cur = await conn.execute("UPDATE skills SET enabled=? WHERE name=?", (int(enabled), name))
    await conn.commit()
    return bool(cur.rowcount)


async def remove_skill(conn: aiosqlite.Connection, name: str) -> bool:
    cur = await conn.execute("DELETE FROM skills WHERE name=?", (name,))
    await conn.commit()
    return bool(cur.rowcount)
