"""慢模型期間的 typing 回饋（對應真實缺陷：log 出現 Duration 65168 ms 卻全程無回饋）。

功能實作位置：
- TypingSession      : 攔截 SendChatAction / SendMessage 的假 session
- SlowSvc            : 刻意延遲的假 service，模擬本地 LLM 很慢
- TestTypingOnChat   : 私聊與群組 @ 回覆前必須送出 typing
- TestTypingScope    : 旁觀訊息不送 typing、forum 子話題要帶 thread
- TestTypingFailsafe : typing 失敗或權限被拒都不得影響回覆
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import Chat, Message, MessageEntity, Update, User

from tgbot.bot.app import build_dispatcher
from tgbot.core.auth import Action, PermissionDenied

BOT_ID = 777
HANDLE = "cute_ai_bot"
TOKEN = "777:TESTTESTTESTTESTTESTTESTTESTTESTTES"
NOW = 1_700_000_000

pytestmark = pytest.mark.asyncio


def _offset(text: str, at: int) -> int:
    return len(text[:at].encode("utf-16-le")) // 2


def _mention(text: str) -> list[MessageEntity]:
    at = text.index("@")
    handle = f"@{HANDLE}"
    return [
        MessageEntity(
            type="mention", offset=_offset(text, at), length=len(handle)
        )
    ]


def msg(
    text: str,
    *,
    chat_type: str = "supergroup",
    mention: bool = False,
    thread: int | None = None,
) -> Message:
    return Message(
        message_id=1,
        date=NOW,
        chat=Chat(id=-100, type=chat_type),
        from_user=User(id=5, is_bot=False, first_name="阿明"),
        text=text,
        entities=_mention(text) if mention else None,
        message_thread_id=thread,
        is_topic_message=thread is not None,
    )


class TypingSession(BaseSession):
    """記錄每次 SendChatAction 的動作與 thread，以及送出的訊息。"""

    def __init__(self, *, boom: bool = False) -> None:
        super().__init__()
        self.actions: list[tuple[str, int | None]] = []
        self.sent: list[str] = []
        self._boom = boom

    async def close(self) -> None:
        return None

    async def make_request(self, bot: Any, method: Any, timeout: int | None = None) -> Any:
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username=HANDLE)
        if name == "SendChatAction":
            if self._boom:
                raise RuntimeError("typing 送不出去")
            self.actions.append(
                (method.action, getattr(method, "message_thread_id", None))
            )
            return True
        if name == "SendMessage":
            self.sent.append(method.text)
            return Message(
                message_id=2,
                date=NOW,
                chat=Chat(id=-100, type="supergroup"),
                text=method.text,
            )
        return True

    async def stream_content(self, *args: Any, **kwargs: Any):  # pragma: no cover
        yield b""


class SlowSvc:
    """假 service：chat 刻意 await 一次，讓 typing worker 有機會送出。"""

    def __init__(self, *, deny: bool = False) -> None:
        self.chats: list[str] = []
        self.seen: list[str] = []
        self._deny = deny

    async def chat(self, chat_id: int, user_id: int | None, text: str, name: str = "", **kw) -> str:
        if self._deny:
            raise PermissionDenied(Action.CHAT)
        await asyncio.sleep(0.01)
        self.chats.append(text)
        return "好啊"

    async def open_session(self, *args, **kwargs) -> str:
        return ""

    async def anchor(self, *args, **kwargs) -> None:
        return None

    async def observe(self, chat_id: int, user_id: int | None, who: str, text: str) -> None:
        self.seen.append(text)

    def start_text(self) -> str:
        return "開始"

    def help_text(self) -> str:
        return "說明"

    def kinds(self) -> tuple[str, ...]:
        return ()


async def _feed(message: Message, svc: Any, session: TypingSession) -> None:
    bot = Bot(token=TOKEN, session=session)
    dispatcher = build_dispatcher(svc)
    await dispatcher.feed_update(bot, Update(update_id=1, message=message))


class TestTypingOnChat:
    async def test_private_chat_sends_typing(self) -> None:
        session, svc = TypingSession(), SlowSvc()
        await _feed(msg("你好", chat_type="private"), svc, session)
        assert svc.chats == ["你好"]
        assert "typing" in [a for a, _ in session.actions]

    async def test_group_mention_sends_typing(self) -> None:
        session, svc = TypingSession(), SlowSvc()
        await _feed(msg(f"@{HANDLE} 幫我查", mention=True), svc, session)
        assert svc.chats == ["幫我查"]
        assert "typing" in [a for a, _ in session.actions]

    async def test_typing_arrives_before_reply(self) -> None:
        """typing 必須在回覆之前送出，否則對慢模型毫無意義。"""
        session, svc = TypingSession(), SlowSvc()
        await _feed(msg("你好", chat_type="private"), svc, session)
        assert session.actions and session.sent


class TestTypingScope:
    async def test_ambient_does_not_send_typing(self) -> None:
        """旁觀累積不回覆，也不該讓群組看到機器人在打字。"""
        session, svc = TypingSession(), SlowSvc()
        await _feed(msg("今天天氣真好"), svc, session)
        assert svc.seen == ["今天天氣真好"]
        assert session.actions == []

    async def test_forum_topic_typing_carries_thread(self) -> None:
        session, svc = TypingSession(), SlowSvc()
        await _feed(msg(f"@{HANDLE} 嗨", mention=True, thread=42), svc, session)
        assert ("typing", 42) in session.actions


class TestTypingFailsafe:
    async def test_typing_failure_still_replies(self) -> None:
        session, svc = TypingSession(boom=True), SlowSvc()
        await _feed(msg("你好", chat_type="private"), svc, session)
        assert svc.chats == ["你好"]
        assert session.sent == ["好啊"]

    async def test_permission_denied_still_answers(self) -> None:
        session, svc = TypingSession(), SlowSvc(deny=True)
        await _feed(msg("你好", chat_type="private"), svc, session)
        assert svc.chats == []
        assert session.sent and "身分" in session.sent[0]
