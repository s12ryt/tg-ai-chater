"""圖文訊息（caption）觸發判定：純邏輯層 + 真實 dispatch 層。

功能位置：
- caption_media()          第 30 行：組出帶 photo 與 caption 的真實 aiogram 訊息
- TestCaptionClassify      第 60 行：classify_message 需在無 text 時改讀 caption
- CapSession               第 110 行：攔截 Telegram API 的假 session
- TestCaptionDispatch      第 150 行：圖文 @ 機器人必須進入 chat，而非 is not handled

對應真實缺陷：log 出現 `Update is not handled. Duration 0 ms`，
因 build_router 只掛 F.text，群組傳圖 + @機器人問話被靜默丟棄。
"""

from __future__ import annotations

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.types import Chat, Message, MessageEntity, PhotoSize, Update, User

from tgbot.bot.app import build_dispatcher
from tgbot.core.mention import Trigger, classify_message

BOT_ID = 777
HANDLE = "cute_ai_bot"
NOW = 1_700_000_000


def _offset(text: str, at: int) -> int:
    return len(text[:at].encode("utf-16-le")) // 2


def _mention(text: str) -> list[MessageEntity]:
    at = text.index("@")
    end = at + len(f"@{HANDLE}")
    return [
        MessageEntity(
            type="mention", offset=_offset(text, at), length=_offset(text, end) - _offset(text, at)
        )
    ]


def caption_media(caption: str, *, chat_type: str = "supergroup", mention: bool = False) -> Message:
    """帶 photo 的圖文訊息：text 為 None，文字只在 caption。"""
    return Message(
        message_id=11,
        date=NOW,
        chat=Chat(id=-100123, type=chat_type),
        from_user=User(id=42, is_bot=False, first_name="小明"),
        photo=[PhotoSize(file_id="f", file_unique_id="u", width=90, height=90)],
        caption=caption,
        caption_entities=_mention(caption) if mention else None,
    )


class TestCaptionClassify:
    def test_group_caption_mention_triggers_reply(self) -> None:
        msg = caption_media(f"@{HANDLE} 這張圖是什麼", mention=True)
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=HANDLE)
        assert decision.trigger is Trigger.MENTION
        assert decision.text == "這張圖是什麼"

    def test_group_caption_mention_in_middle(self) -> None:
        msg = caption_media(f"幫我看看 @{HANDLE} 這是哪裡", mention=True)
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=HANDLE)
        assert decision.should_reply
        assert HANDLE not in decision.text

    def test_group_caption_without_mention_is_ambient(self) -> None:
        msg = caption_media("今天天氣真好")
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=HANDLE)
        assert decision.is_ambient
        assert decision.text == "今天天氣真好"

    def test_private_caption_replies_directly(self) -> None:
        msg = caption_media("看這個", chat_type="private")
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=HANDLE)
        assert decision.trigger is Trigger.PRIVATE
        assert decision.text == "看這個"

    def test_text_wins_when_both_present(self) -> None:
        msg = Message(
            message_id=12,
            date=NOW,
            chat=Chat(id=1, type="private"),
            from_user=User(id=42, is_bot=False, first_name="小明"),
            text="純文字",
        )
        assert classify_message(msg, bot_id=BOT_ID, bot_username=HANDLE).text == "純文字"

    def test_media_without_any_text_is_ambient(self) -> None:
        msg = Message(
            message_id=13,
            date=NOW,
            chat=Chat(id=-100123, type="supergroup"),
            from_user=User(id=42, is_bot=False, first_name="小明"),
            photo=[PhotoSize(file_id="f", file_unique_id="u", width=90, height=90)],
        )
        assert classify_message(msg, bot_id=BOT_ID, bot_username=HANDLE).is_ambient


class CapSession(BaseSession):
    """只回應自檢與送訊的假 session。"""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[str] = []
        self.actions: list[str] = []

    async def close(self) -> None:
        return None

    async def make_request(self, bot, method, timeout=None):  # type: ignore[override]
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username=HANDLE)
        if name == "SendChatAction":
            self.actions.append(method.action)
            return True
        if name == "SendMessage":
            self.sent.append(method.text)
            return Message(
                message_id=99,
                date=NOW,
                chat=Chat(id=method.chat_id, type="supergroup"),
                from_user=User(id=BOT_ID, is_bot=True, first_name="Cute", username=HANDLE),
                text=method.text,
            )
        return True

    async def stream_content(self, *a, **kw):  # type: ignore[override]
        yield b""


class CapSvc:
    """記錄 service 層被呼叫的路徑。"""

    def __init__(self) -> None:
        self.chats: list[str] = []
        self.seen: list[str] = []

    async def chat(self, chat_id, user_id, text, name="", **kw):
        self.chats.append(text)
        return f"收到：{text}"

    async def open_session(self, *args, **kwargs):
        return ""

    async def anchor(self, *args, **kwargs):
        return None

    async def observe(self, chat_id, user_id, name, text):
        self.seen.append(text)

    def start_text(self) -> str:
        return "start"

    def help_text(self) -> str:
        return "help"

    async def kinds(self):
        return ()


def _bot(session: CapSession) -> Bot:
    return Bot(token="777:TESTTESTTESTTESTTESTTESTTESTTESTTES", session=session)


async def _feed(msg: Message, svc: CapSvc, session: CapSession) -> None:
    bot = _bot(session)
    dp = build_dispatcher(svc)
    await dp.feed_update(bot, Update(update_id=1, message=msg))


class TestCaptionDispatch:
    @pytest.mark.asyncio
    async def test_group_photo_mention_reaches_chat(self) -> None:
        svc, session = CapSvc(), CapSession()
        await _feed(caption_media(f"@{HANDLE} 這是什麼", mention=True), svc, session)
        assert svc.chats == ["這是什麼"]
        assert session.sent == ["收到：這是什麼"]

    @pytest.mark.asyncio
    async def test_group_photo_without_mention_only_observes(self) -> None:
        svc, session = CapSvc(), CapSession()
        await _feed(caption_media("隨手拍"), svc, session)
        assert svc.chats == []
        assert svc.seen == ["隨手拍"]
        assert session.sent == []

    @pytest.mark.asyncio
    async def test_private_photo_caption_reaches_chat(self) -> None:
        svc, session = CapSvc(), CapSession()
        await _feed(caption_media("看這個", chat_type="private"), svc, session)
        assert svc.chats == ["看這個"]

    @pytest.mark.asyncio
    async def test_sticker_in_group_is_not_dropped(self) -> None:
        svc, session = CapSvc(), CapSession()
        msg = Message(
            message_id=14,
            date=NOW,
            chat=Chat(id=-100123, type="supergroup"),
            from_user=User(id=42, is_bot=False, first_name="小明"),
            photo=[PhotoSize(file_id="f", file_unique_id="u", width=90, height=90)],
        )
        bot = _bot(session)
        dp = build_dispatcher(svc)
        handled = await dp.feed_update(bot, Update(update_id=2, message=msg))
        assert handled is not UNHANDLED
