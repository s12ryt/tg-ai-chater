"""群組觸發判定：被 @ 或被回覆才回話，其餘視為旁觀（AC-14）。

功能實作位置：
1. Trigger / Decision   L20  判定結果型別（should_reply / is_ambient / reply_to_bot）
2. _spans               L45  找出屬於本機器人的 mention 片段（含 offset 錯位 fallback）
3. _strip               L70  剝除 @名稱並整理空白，保留換行
4. classify             L82  純函式判定（AC-14.1 ~ 14.10）
5. body_of              L106 取訊息文字：text 優先，退回 caption（圖片／貼圖／語音）
6. classify_message     L112 從 Telegram 訊息物件攤平後交給 classify
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Sequence

_PRIVATE = "private"
_GAP_RE = re.compile(r"[ \t\u3000]{2,}")


class Trigger(str, Enum):
    """訊息為何（或為何不）需要回覆。"""

    PRIVATE = "private"
    MENTION = "mention"
    REPLY = "reply"
    AMBIENT = "ambient"


@dataclass(frozen=True, slots=True)
class Decision:
    trigger: Trigger
    text: str
    reply_to_bot: bool = False

    @property
    def should_reply(self) -> bool:
        return self.trigger is not Trigger.AMBIENT

    @property
    def is_ambient(self) -> bool:
        return self.trigger is Trigger.AMBIENT


def _handle(username: str) -> str:
    return username.strip().lstrip("@").lower()


def _spans(
    text: str, entities: Iterable[Any], handle: str, bot_id: int | None
) -> list[tuple[int, int]]:
    """回傳需要剝除的區間；entity offset 不可信時改用字串搜尋。"""
    out: list[tuple[int, int]] = []
    for ent in entities or ():
        kind = getattr(ent, "type", "")
        start = getattr(ent, "offset", -1) or 0
        end = start + (getattr(ent, "length", 0) or 0)
        piece = text[start:end]
        if kind == "mention":
            if handle and piece.lstrip("@").lower() == handle:
                out.append((start, end))
            elif handle:
                found = _find(text, handle)
                if found:
                    out.append(found)
        elif kind == "text_mention":
            user = getattr(ent, "user", None)
            if bot_id is not None and getattr(user, "id", None) == bot_id:
                out.append((start, end))
    return out


def _find(text: str, handle: str) -> tuple[int, int] | None:
    at = text.lower().find(f"@{handle}")
    return (at, at + len(handle) + 1) if at >= 0 else None


def _strip(text: str, spans: Sequence[tuple[int, int]]) -> str:
    out = text
    for start, end in sorted(spans, reverse=True):
        out = out[:start] + out[end:]
    return _GAP_RE.sub(" ", out).strip()


def classify(
    *,
    chat_type: str,
    text: str | None,
    entities: Iterable[Any] = (),
    reply_to_bot: bool = False,
    bot_username: str = "",
    bot_id: int | None = None,
) -> Decision:
    """判定是否回覆並回傳已剝除 @名稱的文字。"""
    body = text or ""
    spans = _spans(body, entities, _handle(bot_username), bot_id)
    if chat_type == _PRIVATE:
        return Decision(Trigger.PRIVATE, _strip(body, spans), reply_to_bot=reply_to_bot)
    if spans:
        return Decision(Trigger.MENTION, _strip(body, spans), reply_to_bot=reply_to_bot)
    if reply_to_bot:
        return Decision(Trigger.REPLY, _strip(body, ()), reply_to_bot=True)
    return Decision(Trigger.AMBIENT, body, reply_to_bot=reply_to_bot)


def body_of(message: Any) -> str:
    """訊息文字：純文字取 text，圖片／貼圖／語音／影片取 caption。"""
    return getattr(message, "text", None) or getattr(message, "caption", None) or ""


def classify_message(
    message: Any, *, bot_id: int | None = None, bot_username: str = ""
) -> Decision:
    """從 Telegram 訊息物件取出判定所需欄位（不依賴 aiogram 型別）。

    圖片、貼圖、語音、影片的文字落在 caption，沒讀到就會整則訊息被丟棄。
    """
    parent = getattr(message, "reply_to_message", None)
    author = getattr(parent, "from_user", None) if parent else None
    return classify(
        chat_type=getattr(getattr(message, "chat", None), "type", ""),
        text=body_of(message),
        entities=getattr(message, "entities", None)
        or getattr(message, "caption_entities", None)
        or (),
        reply_to_bot=bot_id is not None and getattr(author, "id", None) == bot_id,
        bot_username=bot_username,
        bot_id=bot_id,
    )
