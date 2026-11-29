"""AC-27：帶 `$$dfu` 的訊息全靜默。走真實 Dispatcher，確認什麼都沒發生。

- PrivSession / PrivSvc  L30  假 Telegram session 與假服務（記錄是否被呼叫）
- _feed                  L82  餵一則群訊息（可選 @ 或純旁觀）
- TestIgnoredLine        L104 AC-27.8：log 行只有誰與哪裡，不含內容
- TestCalledPath         L117 AC-27.3 / 27.4 / 27.7：被 @ 到也完全靜默
- TestAmbientPath        L140 AC-27.5 / 27.6：旁觀路徑不寫 observations
- TestUntouched          L152 AC-27.9 / 27.10：大小寫不符與停用時一切照舊
"""

import logging
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import Chat, Message, MessageEntity, Update, User

from tgbot.bot.app import build_dispatcher
from tgbot.bot.journal import ignored

BOT_ID = 777
USER = 202
GROUP = -100
TOKEN = "777:TESTTESTTESTTESTTESTTESTTESTTESTTES"
NOW = 1_700_000_000
MENTION = "@cute_ai_bot"
SECRET = "$$dfu 我的密碼是 hunter2"
MARK = " 無痕 "


class PrivSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.sent: list[str] = []

    async def close(self) -> None:
        return None

    async def make_request(self, bot: Any, method: Any, timeout: int | None = None) -> Any:
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username="cute_ai_bot")
        if name == "SendMessage":
            self.sent.append(method.text)
            return Message(
                message_id=len(self.sent),
                date=NOW,
                chat=Chat(id=GROUP, type="supergroup"),
            )
        return True

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        yield b""


class PrivSvc:
    """記錄 chat / observe 有沒有被碰到；privacy_prefix 可設空字串模擬停用。"""

    def __init__(self, prefix: str = "$$dfu") -> None:
        self.privacy_prefix = prefix
        self.asked: list[str] = []
        self.observed: list[str] = []

    async def chat(self, chat_id: int, user_id: int | None, text: str, name: str = "", **kw) -> str:
        self.asked.append(text)
        return "好啊"

    async def open_session(self, *args, **kwargs) -> str:
        return ""

    async def anchor(self, *args, **kwargs) -> None:
        return None

    async def observe(self, chat_id: int, user_id: int | None, name: str, text: str) -> bool:
        self.observed.append(text)
        return True

    def start_text(self) -> str:
        return "start"

    def help_text(self) -> str:
        return "help"

    def kinds(self) -> tuple[str, ...]:
        return ()

    def may_join(self, user_id: int | None) -> bool:
        return True


async def _feed(svc: Any, session: PrivSession, text: str, *, mention: bool = True) -> None:
    bot = Bot(token=TOKEN, session=session)
    body = f"{MENTION} {text}" if mention else text
    message = Message(
        message_id=5,
        date=NOW,
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=USER, is_bot=False, first_name="小明"),
        text=body,
        entities=[MessageEntity(type="mention", offset=0, length=len(MENTION))] if mention else None,
    )
    try:
        await build_dispatcher(svc).feed_update(bot, Update(update_id=1, message=message))
    finally:
        await bot.session.close()


class TestIgnoredLine:
    def test_line_has_who_and_where(self) -> None:
        line = ignored(chat_id=GROUP, user_id=USER)
        assert "chat=-100" in line
        assert "user=202" in line

    def test_line_never_carries_content(self) -> None:
        assert "hunter2" not in ignored(chat_id=GROUP, user_id=USER)

    def test_line_tolerates_unknown_user(self) -> None:
        assert "user=?" in ignored(chat_id=GROUP, user_id=None)


class TestCalledPath:
    async def test_model_is_never_asked(self, caplog: pytest.LogCaptureFixture) -> None:
        svc, session = PrivSvc(), PrivSession()
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(svc, session, SECRET)
        assert svc.asked == []
        assert svc.observed == []

    async def test_nothing_is_sent_back(self) -> None:
        svc, session = PrivSvc(), PrivSession()
        await _feed(svc, session, SECRET)
        assert session.sent == []

    async def test_only_one_info_line_and_no_content(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(PrivSvc(), PrivSession(), SECRET)
        marks = [r.getMessage() for r in caplog.records if MARK in r.getMessage()]
        assert len(marks) == 1, marks
        assert "hunter2" not in caplog.text
        assert " 收到 chat=" not in caplog.text


class TestAmbientPath:
    async def test_observation_is_not_written(self, caplog: pytest.LogCaptureFixture) -> None:
        svc = PrivSvc()
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(svc, PrivSession(), SECRET, mention=False)
        assert svc.observed == []
        assert svc.asked == []
        assert MARK in caplog.text
        assert "hunter2" not in caplog.text

    async def test_normal_ambient_is_still_observed(self) -> None:
        svc = PrivSvc()
        await _feed(svc, PrivSession(), "今天天氣真好", mention=False)
        assert svc.observed == ["今天天氣真好"]


class TestUntouched:
    async def test_plain_mention_still_answers(self) -> None:
        svc, session = PrivSvc(), PrivSession()
        await _feed(svc, session, "你好")
        assert svc.asked == ["你好"]
        assert session.sent == ["好啊"]

    async def test_uppercase_prefix_is_not_special(self) -> None:
        svc, session = PrivSvc(), PrivSession()
        await _feed(svc, session, "$$DFU 照常回")
        assert svc.asked == ["$$DFU 照常回"]
        assert session.sent == ["好啊"]

    async def test_blank_prefix_disables_the_feature(self) -> None:
        svc, session = PrivSvc(prefix=""), PrivSession()
        await _feed(svc, session, SECRET)
        assert svc.asked == [SECRET]
        assert session.sent == ["好啊"]
