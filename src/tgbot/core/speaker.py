"""說話者身分：把名字綁在訊息上，群聊才分得出誰是誰（AC-23 / AC-28）。

純函式，不碰 DB、不碰 aiogram，所以 agent 與 service 兩層都能引用。
payload 記的是「這則訊息關聯的人」：使用者發言是說話者，機器人回覆是回給誰。

1. stamp()    L33  組出寫進 messages.payload 的身分戳記
2. name_of()  L43  從 payload 取回顯示名，壞資料回空字串
3. voiced()   L51  使用者發言冠「名字：」，機器人回覆冠 TO 的「（回名字）」
   TO L25 公開給記憶層共用，歷史標記與旁觀記錄的寫法只有這一處定義（AC-29C.7）
4. speakers() L63  數歷史裡有幾個不同的人
5. facing()   L76  本輪發話者宣告，說明現在在跟誰說話、兩種標記怎麼讀
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

_NAME = "name"
_UID = "user_id"
_USER = "user"
_BOT = "assistant"
_SEP = "："
_ANON = "?"
TO = "（回{name}）"
_FACING = (
    "現在跟你說話的是「{name}」。\n"
    "歷史裡「某人：」開頭是那個人說的話，「（回某人）」開頭是你當時回給那個人的話。"
    "別把別人的話當成「{name}」的，也別在你的回覆裡寫這些標記。"
)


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
    """冠上身分。機器人的話標回給誰，不能也用「名字：」否則它會以為那是對方說的。"""
    name = name_of(payload)
    if not name:
        return content
    if role == _USER:
        return f"{name}{_SEP}{content}"
    if role == _BOT:
        return TO.format(name=name) + content
    return content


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


def facing(name: str) -> str:
    """本輪發話者宣告；沒名字就回空字串，不在 system prompt 留空段。"""
    clean = name.strip()
    return _FACING.format(name=clean) if clean else ""
