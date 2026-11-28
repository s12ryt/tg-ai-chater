"""未匹配訊息的收尾 handler：Telegram 的 `Update is not handled` 不再查無線索。

功能實作位置：
- UnhandledSession      : 假 session，記錄 GetMe / SendChatAction / SendMessage
- sticker_msg() / poll_msg() / voice_msg(): 沒有 text 也沒有 caption 的真實訊息
- TestUnhandledLogged   : 群組／私聊的無文字訊息都要留下 log，不再靜默
- TestUnhandledAnswered : 私聊與群組被 @ 時要給使用者明確回應

對應真實缺陷：log 出現 `Update id=877821261 is not handled. Duration 0 ms`，
使用者完全不知道機器人收到了什麼、為什麼不回。
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import (
    Chat,
    Message,
    MessageEntity,
    PhotoSize,
    Poll,
    PollOption,
    Sticker,
    Update,
    User,
    Voice,
)

from tgbot.bot.app import build_dispatcher

pytestmark = pytest.mark.asyncio

BOT_ID = 777
HANDLE = "cute_ai_bot"
TOKEN = "777:TESTTESTTESTTESTTESTTESTTESTTESTTES"
NOW = 1_700_000_000


class UnhandledSession(BaseSession):
    """假 session：只回最小可用物件，讓 dispatcher 能跑完。"""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[str] = []

    async def close(self) -> None:
        return None

    async def make_request(self, bot: Any, method: Any, timeout: int | None = None) -> Any:
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username=HANDLE)
        if name == "SendMessage":
            self.sent.append(method.text)
            return Message(
                message_id=2, date=NOW, chat=Chat(id=-100, type="supergroup"), text=method.text
            )
        return True

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        yield b""


class QuietSvc:
    """不該被呼叫到的 service；被呼叫就記錄下來讓測試抓到。"""

    def __init__(self) -> None:
        self.chats: list[str] = []
        self.seen: list[str] = []

    async def chat(self, chat_id: int, user_id: int | None, text: str, name: str = "") -> str:
        self.chats.append(text)
        return "好啊"

    async def observe(self, chat_id: int, user_id: int | None, name: str, text: str) -> None:
        self.seen.append(text)

    def start_text(self) -> str:
        return "開始"

    def help_text(self) -> str:
        return "說明"

    def kinds(self) -> tuple[str, ...]:
        return ()


def _chat(chat_type: str) -> Chat:
    return Chat(id=5 if chat_type == "private" else -100, type=chat_type)


def _base(chat_type: str) -> dict[str, Any]:
    return {
        "message_id": 1,
        "date": NOW,
        "chat": _chat(chat_type),
        "from_user": User(id=42, is_bot=False, first_name="小明"),
    }


def sticker_msg(chat_type: str = "supergroup") -> Message:
    """貼圖：沒有 text 也沒有 caption。"""
    return Message(
        **_base(chat_type),
        sticker=Sticker(
            file_id="s1", file_unique_id="u1", type="regular", width=512, height=512, is_animated=False, is_video=False
        ),
    )


def voice_msg(chat_type: str = "supergroup") -> Message:
    """語音：沒有 text 也沒有 caption。"""
    return Message(
        **_base(chat_type),
        voice=Voice(file_id="v1", file_unique_id="u2", duration=3),
    )


def poll_msg(chat_type: str = "supergroup") -> Message:
    """投票：沒有 text 也沒有 caption。"""
    return Message(
        **_base(chat_type),
        poll=Poll(
            id="p1",
            question="吃什麼",
            options=[
                PollOption(text="麵", voter_count=0, persistent_id="o1"),
                PollOption(text="飯", voter_count=0, persistent_id="o2"),
            ],
            total_voter_count=0,
            is_closed=False,
            is_anonymous=True,
            type="regular",
            allows_multiple_answers=False,
            allows_revoting=False,
            members_only=False,
        ),
    )


def photo_reply_to_bot(chat_type: str = "supergroup") -> Message:
    """回覆機器人的純圖片，沒有任何文字。"""
    return Message(
        **_base(chat_type),
        photo=[PhotoSize(file_id="p1", file_unique_id="u3", width=90, height=90)],
        reply_to_message=Message(
            message_id=99,
            date=NOW,
            chat=_chat(chat_type),
            from_user=User(id=BOT_ID, is_bot=True, first_name="Cute", username=HANDLE),
            text="上一句",
        ),
    )


async def _feed(message: Message, svc: Any, session: UnhandledSession) -> None:
    bot = Bot(token=TOKEN, session=session)
    dispatcher = build_dispatcher(svc)
    await dispatcher.feed_update(bot, Update(update_id=1, message=message))


class TestUnhandledLogged:
    """任何訊息都必須留下痕跡，不能像真實 log 那樣只有 is not handled。"""

    async def test_group_sticker_leaves_log(self, caplog: pytest.LogCaptureFixture) -> None:
        session, svc = UnhandledSession(), QuietSvc()
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(sticker_msg(), svc, session)
        assert any("sticker" in rec.getMessage() for rec in caplog.records)

    async def test_group_voice_leaves_log(self, caplog: pytest.LogCaptureFixture) -> None:
        session, svc = UnhandledSession(), QuietSvc()
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(voice_msg(), svc, session)
        assert any("voice" in rec.getMessage() for rec in caplog.records)

    async def test_poll_leaves_log(self, caplog: pytest.LogCaptureFixture) -> None:
        session, svc = UnhandledSession(), QuietSvc()
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(poll_msg(), svc, session)
        assert caplog.records, "投票訊息完全沒留下任何 log"

    async def test_log_carries_chat_id(self, caplog: pytest.LogCaptureFixture) -> None:
        session, svc = UnhandledSession(), QuietSvc()
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(sticker_msg(), svc, session)
        assert any("-100" in rec.getMessage() for rec in caplog.records)


class TestUnhandledAnswered:
    """使用者主動找機器人卻送了看不懂的東西時，要講清楚而不是裝死。"""

    async def test_private_sticker_gets_answer(self) -> None:
        session, svc = UnhandledSession(), QuietSvc()
        await _feed(sticker_msg("private"), svc, session)
        assert session.sent, "私聊貼圖完全沒有任何回應"

    async def test_reply_to_bot_photo_gets_answer(self) -> None:
        session, svc = UnhandledSession(), QuietSvc()
        await _feed(photo_reply_to_bot(), svc, session)
        assert session.sent, "回覆機器人的純圖片完全沒有任何回應"

    async def test_group_sticker_stays_silent(self) -> None:
        """群組沒點到機器人就別插話，只留 log。"""
        session, svc = UnhandledSession(), QuietSvc()
        await _feed(sticker_msg(), svc, session)
        assert session.sent == []

    async def test_unhandled_never_reaches_chat(self) -> None:
        """看不懂的訊息不該送進對話歷史。"""
        session, svc = UnhandledSession(), QuietSvc()
        await _feed(sticker_msg("private"), svc, session)
        assert svc.chats == []
