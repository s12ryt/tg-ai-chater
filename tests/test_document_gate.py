"""檔案訊息的點名守門：群組裡沒 @ 的檔案不再亂跳安裝提示。

功能實作位置：
- _mention() / doc_msg() : 組出帶 Document（可帶 caption 與 @）的真實 aiogram 訊息
- DocSession             : 假 session，記錄 GetFile / 下載 / 送出
- GateSvc                : 記錄 skill_add_file / chat / observe 是否被呼叫
- TestSilentInGroup      : 群組沒 @ 也沒回覆機器人 → 不回覆、不下載、不進任何 service
- TestAddressedInGroup   : @ 或回覆機器人 → 錯檔說原因、對檔安裝
- TestPrivateUnchanged   : 私聊直接發檔案照舊安裝或說原因
- TestHelpText           : /start 文案要講清楚群組裡得 @ 才會裝

對應真實缺陷：群組裡任何人傳任何檔案（如 .mp4），機器人都回
「問題：這個檔案不能當作技能安裝 …」。on_document 掛在 F.document 且排在 on_text 前，
根本沒看這則訊息是不是在叫機器人。
"""

from __future__ import annotations

import logging

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.types import Chat, Document, File, Message, MessageEntity, Update, User

from tgbot.bot.app import build_dispatcher
from tgbot.bot.service import START

BOT_ID = 777
HANDLE = "cute_ai_bot"
TOKEN = "777:TESTTESTTESTTESTTESTTESTTESTTESTTES"
NOW = 1_700_000_000


def _mention(text: str) -> list[MessageEntity]:
    """Telegram 的 offset / length 以 UTF-16 碼元計。"""
    def u16(part: str) -> int:
        return len(part.encode("utf-16-le")) // 2

    at = text.index("@")
    end = at + len(HANDLE) + 1
    return [MessageEntity(type="mention", offset=u16(text[:at]), length=u16(text[at:end]))]


def _bot_said() -> Message:
    return Message(
        message_id=10,
        date=NOW,
        chat=Chat(id=-100123, type="supergroup"),
        from_user=User(id=BOT_ID, is_bot=True, first_name="Cute", username=HANDLE),
        text="前面說過的話",
    )


def doc_msg(
    name: str = "clip.mp4",
    *,
    caption: str | None = None,
    mention: bool = False,
    chat_type: str = "supergroup",
    reply_bot: bool = False,
    size: int = 100,
) -> Message:
    """帶 Document 的真實訊息；reply_bot 表示這則訊息回覆的是機器人。"""
    return Message(
        message_id=11,
        date=NOW,
        chat=Chat(id=-100123, type=chat_type),
        from_user=User(id=42, is_bot=False, first_name="小明"),
        document=Document(file_id="f", file_unique_id="u", file_name=name, file_size=size),
        caption=caption,
        caption_entities=_mention(caption) if mention else None,
        reply_to_message=_bot_said() if reply_bot else None,
    )


class DocSession(BaseSession):
    """假 session：記錄取檔路徑與實際下載的次數，以及所有送出的文字。"""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[str] = []
        self.files = 0
        self.downloads = 0

    async def close(self) -> None:
        return None

    async def make_request(self, bot, method, timeout=None):  # type: ignore[override]
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username=HANDLE)
        if name == "GetFile":
            self.files += 1
            return File(file_id="f", file_unique_id="u", file_path="skills/x")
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
        self.downloads += 1
        yield b"SKILL"


class GateSvc:
    """記錄 service 層被呼叫的路徑。"""

    def __init__(self) -> None:
        self.files: list[tuple] = []
        self.chats: list[str] = []
        self.observed: list[str] = []

    async def skill_add_file(self, user_id, data, filename):
        self.files.append((user_id, data, filename))
        return "skill file"

    async def chat(self, chat_id, user_id, text, name=""):
        self.chats.append(text)
        return "聊天回覆"

    async def observe(self, chat_id, user_id, name, text, *, profile=True):
        self.observed.append(text)

    def start_text(self) -> str:
        return "start"

    def help_text(self) -> str:
        return "help"

    async def kinds(self):
        return ()


async def feed(msg: Message, svc: GateSvc, session: DocSession):
    """走真實 aiogram dispatch，回傳 handler 結果。"""
    bot = Bot(token=TOKEN, session=session)
    return await build_dispatcher(svc).feed_update(bot, Update(update_id=1, message=msg))


def _untouched(svc: GateSvc) -> bool:
    return (svc.files, svc.chats, svc.observed) == ([], [], [])


class TestSilentInGroup:
    @pytest.mark.parametrize("chat_type", ["group", "supergroup"])
    async def test_unmentioned_file_gets_no_reply_no_download_no_service(self, chat_type):
        svc, session = GateSvc(), DocSession()
        handled = await feed(doc_msg("clip.mp4", chat_type=chat_type), svc, session)
        assert handled is not UNHANDLED
        assert session.sent == []
        assert (session.files, session.downloads) == (0, 0)
        assert _untouched(svc)

    async def test_ignored_file_leaves_one_info_line(self, caplog):
        svc, session = GateSvc(), DocSession()
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await feed(doc_msg("clip.mp4"), svc, session)
        lines = [r.getMessage() for r in caplog.records if "沒有回覆" in r.getMessage()]
        assert lines == ["chat=-100123 收到沒點名的檔案（AMBIENT），沒有回覆。"]

    async def test_caption_without_mention_is_ignored_and_not_sent_to_model(self):
        svc, session = GateSvc(), DocSession()
        await feed(doc_msg("s.md", caption="大家看這個"), svc, session)
        assert (session.sent, session.downloads) == ([], 0)
        assert _untouched(svc)

    async def test_valid_file_without_mention_is_not_installed(self):
        svc, session = GateSvc(), DocSession()
        await feed(doc_msg("s.md"), svc, session)
        assert (session.sent, session.downloads) == ([], 0)
        assert _untouched(svc)


class TestAddressedInGroup:
    async def test_mention_with_wrong_extension_explains_and_skips_download(self):
        svc, session = GateSvc(), DocSession()
        await feed(doc_msg("clip.mp4", caption=f"@{HANDLE} 裝這個", mention=True), svc, session)
        assert len(session.sent) == 1
        assert "只接受" in session.sent[0] and ".mp4" in session.sent[0]
        assert session.downloads == 0
        assert svc.files == []

    async def test_mention_with_oversized_file_rejects_before_download(self):
        svc, session = GateSvc(), DocSession()
        msg = doc_msg("s.md", caption=f"@{HANDLE}", mention=True, size=99_000_000)
        await feed(msg, svc, session)
        assert "過大" in session.sent[0]
        assert session.downloads == 0
        assert svc.files == []

    async def test_mention_with_valid_file_downloads_and_installs(self):
        svc, session = GateSvc(), DocSession()
        await feed(doc_msg("s.md", caption=f"@{HANDLE} 裝這個", mention=True), svc, session)
        assert (session.files, session.downloads) == (1, 1)
        assert svc.files == [(42, b"SKILL", "s.md")]
        assert session.sent == ["skill file"]

    async def test_reply_to_bot_with_valid_file_counts_as_addressed(self):
        svc, session = GateSvc(), DocSession()
        await feed(doc_msg("s.md", reply_bot=True), svc, session)
        assert svc.files == [(42, b"SKILL", "s.md")]


class TestPrivateUnchanged:
    async def test_private_valid_file_installs_without_mention(self):
        svc, session = GateSvc(), DocSession()
        await feed(doc_msg("s.md", chat_type="private"), svc, session)
        assert svc.files == [(42, b"SKILL", "s.md")]

    async def test_private_wrong_extension_explains(self):
        svc, session = GateSvc(), DocSession()
        await feed(doc_msg("clip.mp4", chat_type="private"), svc, session)
        assert "只接受" in session.sent[0]
        assert session.downloads == 0


class TestHelpText:
    def test_start_text_tells_group_needs_mention(self):
        assert "群組" in START and "@我" in START
