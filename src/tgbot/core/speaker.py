"""說話者身分：把名字綁在訊息上，群聊才分得出誰是誰。

純函式，不碰 DB、不碰 aiogram，所以 agent 與 service 兩層都能引用。

1. stamp()    L22  組出寫進 messages.payload 的身分戳記
2. name_of()  L32  從 payload 取回顯示名，壞資料回空字串
3. voiced()   L40  只替使用者的發言加上「名字：」前綴
4. speakers() L48  數歷史裡有幾個不同的人
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

_NAME = "name"
_UID = "user_id"
_USER = "user"
_SEP = "："
_ANON = "?"


def stamp(name: str, user_id: int | None) -> dict[str, Any] | None:
    """組身分戳記；名字與 id 都沒有就回 None，不在 payload 留垃圾。"""
    mark: dict[str, Any] = {}
    if clean := name.strip():
        mark[_NAME] = clean
    if user_id is not None:
        mark[_UID] = user_id
    return mark or None


def name_of(payload: Any) -> str:
    """取回顯示名。payload 可能是 None、字串或任何舊資料，一律降級為空字串。"""
    if not isinstance(payload, dict):
        return ""
    name = payload.get(_NAME)
    return name if isinstance(name, str) else ""


def voiced(role: str, content: str, payload: Any) -> str:
    """替使用者的發言冠上名字。機器人自己的話不加，否則它會以為那是別人說的。"""
    if role != _USER:
        return content
    name = name_of(payload)
    return f"{name}{_SEP}{content}" if name else content


def speakers(rows: Sequence[Any]) -> int:
    """歷史裡有幾個不同的人；有 id 用 id，沒 id 用名字，都沒有算同一個無名者。"""
    seen: set[object] = set()
    for row in rows:
        if row.role != _USER:
            continue
        payload = row.payload if isinstance(row.payload, dict) else {}
        uid = payload.get(_UID)
        name = name_of(payload)
        seen.add(uid if uid is not None else f"{_SEP}{name}" if name else _ANON)
    return len(seen)
