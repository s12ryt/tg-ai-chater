"""用真實 aiogram Bot + Dispatcher 餵真實 Update，驗證群組 @ 能走到 chat（RED）。

功能實作位置：
1. FakeSession   L28  假 BaseSession，攔截所有 Telegram API 呼叫並記錄
2. make_bot      L70  真實 Bot 綁假 session
3. make_update   L80  真實 Update/Message/MessageEntity（UTF-16 offset）
4. TestDispatch  L120 私聊、群組 @、群組回覆、群組閒聊四條路徑
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.methods import TelegramMethod
from aiogram.types import Chat, Message, MessageEntity, Update, User

from tgbot.bot.app import build_dispatcher

pytestmark = pytest.mark.asyncio

BOT_ID = 777
BOT_NAME = "cute_ai_bot"
GROUP = -1001234567890
USER = 42


class FakeSession(BaseSession):
    """回應 getMe，記錄 sendMessage，其餘方法回 True。"""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[str] = []

    async def close(self) -> None:
        return None

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None):
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username=BOT_NAME)
        if name == "SendMessage":
            self.sent.append(method.text)
            return Message(
                message_id=99,
                date=datetime.now(timezone.utc),
                chat=Chat(id=method.chat_id, type="supergroup"),
                from_user=User(id=BOT_ID, is_bot=True, first_name="Cute"),
                text=method.text,
            )
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""


class FakeSvc:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    async def chat(self, chat_id, user_id, text, name="", **kw):
        self.calls.append(("chat", text))
        return "聊天回覆"

    async def open_session(self, *args, **kwargs):
        return ""

    async def anchor(self, *args, **kwargs):
        return None

    async def observe(self, chat_id, user_id, name, text):
        self.calls.append(("observe", text))

    def start_text(self):
        return "START"

    def help_text(self):
        return "HELP"

    def kinds(self) -> list[str]:
        return [name for name, _ in self.calls]


def make_bot(session: FakeSession) -> Bot:
    return Bot(token="777:TESTTESTTESTTESTTESTTESTTESTTESTTES", session=session)


def make_update(
    text: str, *, chat_type: str = "supergroup", mention: bool = False, reply_from: int | None = None
) -> Update:
    entities = []
    if mention:
        token = f"@{BOT_NAME}"
        at = text.find(token)
        prefix = len(text[:at].encode("utf-16-le")) // 2
        entities.append(
            MessageEntity(type="mention", offset=prefix, length=len(token.encode("utf-16-le")) // 2)
        )
    reply = None
    if reply_from is not None:
        reply = Message(
            message_id=1,
            date=datetime.now(timezone.utc),
            chat=Chat(id=GROUP, type=chat_type),
            from_user=User(id=reply_from, is_bot=reply_from == BOT_ID, first_name="B"),
            text="先前訊息",
        )
    message = Message(
        message_id=2,
        date=datetime.now(timezone.utc),
        chat=Chat(id=GROUP, type=chat_type),
        from_user=User(id=USER, is_bot=False, first_name="愛麗絲"),
        text=text,
        entities=entities or None,
        reply_to_message=reply,
    )
    return Update(update_id=1, message=message)


@pytest.fixture
def svc():
    return FakeSvc()


@pytest.fixture
def stack(svc):
    session = FakeSession()
    return make_bot(session), build_dispatcher(svc), session


class TestDispatch:
    async def test_private_text_reaches_chat(self, stack, svc):
        bot, dp, session = stack
        await dp.feed_update(bot, make_update("你好", chat_type="private"))
        assert svc.kinds() == ["chat"]
        assert session.sent == ["聊天回覆"]

    async def test_group_mention_reaches_chat(self, stack, svc):
        bot, dp, session = stack
        await dp.feed_update(bot, make_update(f"@{BOT_NAME} 你好", mention=True))
        assert svc.kinds() == ["chat"], "群組 @ 機器人必須走到 chat"
        assert session.sent == ["聊天回覆"]

    async def test_group_reply_reaches_chat(self, stack, svc):
        bot, dp, session = stack
        await dp.feed_update(bot, make_update("再說一點", reply_from=BOT_ID))
        assert svc.kinds() == ["chat"]
        assert session.sent == ["聊天回覆"]

    async def test_group_plain_only_observes(self, stack, svc):
        bot, dp, session = stack
        await dp.feed_update(bot, make_update("今天好熱"))
        assert svc.kinds() == ["observe"]
        assert session.sent == []

    async def test_allowed_updates_include_message(self, stack):
        _, dp, _ = stack
        assert "message" in dp.resolve_used_update_types()
