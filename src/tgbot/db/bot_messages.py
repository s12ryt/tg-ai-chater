"""機器人訊息 → session 綁定表讀寫（AC-31-B.5 ~ B.7）。

功能實作位置：
1. bind       L17  把送出的 Telegram 訊息綁到 session，並記下對應的 assistant 列
2. target_of  L33  被回覆的訊息屬於哪個 session；沒綁定回 None
"""

from __future__ import annotations

from collections.abc import Iterable

import aiosqlite

from .models import BotMessageRow


async def bind(
    conn: aiosqlite.Connection,
    chat_id: int,
    message_ids: Iterable[int],
    session_id: str,
    user_id: int,
) -> None:
    """綁定多筆送出的訊息；row_id 指向該 session 最後一則回覆，供他人回覆時引述。"""
    cur = await conn.execute(
        "SELECT id FROM messages WHERE chat_id=? AND session_id=? AND role='assistant' "
        "ORDER BY id DESC LIMIT 1",
        (chat_id, session_id),
    )
    row = await cur.fetchone()
    row_id = int(row[0]) if row else 0
    await conn.executemany(
        "INSERT OR REPLACE INTO bot_messages(chat_id, message_id, session_id, user_id, row_id) "
        "VALUES (?,?,?,?,?)",
        [(chat_id, int(mid), session_id, user_id, row_id) for mid in message_ids],
    )
    await conn.commit()


async def target_of(
    conn: aiosqlite.Connection, chat_id: int, message_id: int
) -> BotMessageRow | None:
    """查被回覆的機器人訊息屬於哪個 session。"""
    cur = await conn.execute(
        "SELECT chat_id, message_id, session_id, user_id, row_id FROM bot_messages "
        "WHERE chat_id=? AND message_id=?",
        (chat_id, message_id),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    return BotMessageRow(
        chat_id=row[0], message_id=row[1], session_id=row[2], user_id=row[3], row_id=row[4]
    )
