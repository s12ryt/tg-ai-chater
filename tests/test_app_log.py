"""AC-25：對話路徑的 log。走真實 Dispatcher，確認每則訊息都留得下可查的行。

- LogSession        L18  假 Telegram session，可指定第幾段送出失敗
- LogSvc            L45  假服務，可回長答案或拒絕權限
- _feed / _lines    L62  餵一則群組 @ 訊息、從 caplog 抽行
- TestHeard         L84  AC-25.1 / 25.18：收到訊息要記下誰在哪說了什麼
- TestAnswered      L95  AC-25.4 / 25.15：回覆完成要記耗時與段數，並與收到行共用追蹤碼
- TestSendFailure   L111 AC-25.6：分段中斷與回覆串降級都要留行
- TestDenied        L131 AC-25.13：權限被拒要記下是誰、想做什麼
"""

import logging
import re
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Chat, Message, MessageEntity, Update, User

from tgbot.bot.app import build_dispatcher
from tgbot.core.auth import Action, PermissionDenied

pytestmark = pytest.mark.asyncio

BOT_ID = 777
USER = 202
GROUP = -100
TOKEN = "777:TESTTESTTESTTESTTESTTESTTESTTESTTES"
NOW = 1_700_000_000
MENTION = "@cute_ai_bot"


class LogSession(BaseSession):
    """只攔 Bot 真正會呼叫的三種方法；fail_at 指定第幾則送出失敗，fail_reply 讓回覆串失敗。"""

    def __init__(self, *, fail_at: int = 0, fail_reply: bool = False) -> None:
        super().__init__()
        self.sent: list[str] = []
        self._fail_at = fail_at
        self._fail_reply = fail_reply

    async def close(self) -> None:
        return None

    async def make_request(self, bot: Any, method: Any, timeout: int | None = None) -> Any:
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username="cute_ai_bot")
        if name == "SendMessage":
            is_reply = method.reply_parameters is not None
            if (self._fail_reply and is_reply) or len(self.sent) + 1 == self._fail_at:
                raise TelegramAPIError(method=method, message="Telegram 端拒絕")
            self.sent.append(method.text)
            return Message(
                message_id=len(self.sent),
                date=NOW,
                chat=Chat(id=GROUP, type="supergroup"),
            )
        return True

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        yield b""


class LogSvc:
    """只答話的服務；denied=True 時模擬權限不足。"""

    def __init__(self, answer: str = "好啊", *, denied: bool = False) -> None:
        self.answer = answer
        self._denied = denied

    async def chat(self, chat_id: int, user_id: int | None, text: str, name: str = "", **kw) -> str:
        if self._denied:
            raise PermissionDenied(Action.MANAGE)
        return self.answer

    async def open_session(self, *args, **kwargs) -> str:
        return ""

    async def anchor(self, *args, **kwargs) -> None:
        return None

    async def observe(self, *args: Any, **kwargs: Any) -> bool:
        return True

    def start_text(self) -> str:
        return "start"

    def help_text(self) -> str:
        return "help"

    def kinds(self) -> tuple[str, ...]:
        return ()

    def may_join(self, user_id: int | None) -> bool:
        return True


async def _feed(svc: Any, session: LogSession) -> None:
    bot = Bot(token=TOKEN, session=session)
    message = Message(
        message_id=5,
        date=NOW,
        chat=Chat(id=GROUP, type="supergroup"),
        from_user=User(id=USER, is_bot=False, first_name="小明"),
        text=f"{MENTION} 你好",
        entities=[MessageEntity(type="mention", offset=0, length=len(MENTION))],
    )
    try:
        await build_dispatcher(svc).feed_update(bot, Update(update_id=1, message=message))
    finally:
        await bot.session.close()


def _lines(caplog: pytest.LogCaptureFixture, needle: str) -> list[str]:
    return [record.getMessage() for record in caplog.records if needle in record.getMessage()]


def _one(lines: list[str]) -> str:
    assert len(lines) == 1, lines
    return lines[0]


def _code(line: str) -> str:
    found = re.match(r"\[([0-9a-f]{6})\]", line)
    return found.group(1) if found else ""


HEARD = " 收到 chat="
DONE = " 完成 "


class TestHeard:
    async def test_logs_who_said_what_where(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(LogSvc(), LogSession())
        heard = _one(_lines(caplog, HEARD))
        for needle in ("chat=-100 supergroup", "user=202 小明", "觸發=", "長度=2「你好」"):
            assert needle in heard, heard


class TestAnswered:
    async def test_logs_elapsed_and_parts(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(LogSvc(), LogSession())
        done = _one(_lines(caplog, DONE))
        assert "耗時=" in done and "分=1段" in done, done

    async def test_shares_trace_code_with_heard(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(LogSvc(), LogSession())
        code = _code(_one(_lines(caplog, HEARD)))
        assert re.fullmatch(r"[0-9a-f]{6}", code)
        assert _code(_one(_lines(caplog, DONE))) == code


class TestSendFailure:
    async def test_interrupted_part_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(LogSvc(answer="好" * 5000), LogSession(fail_at=2))
        assert "回覆在第 2/" in caplog.text, caplog.text
        assert "段中斷，前面已送出 1 段" in caplog.text
        assert "無法在 chat=-100 發言" in caplog.text

    async def test_reply_fallback_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        session = LogSession(fail_reply=True)
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(LogSvc(), session)
        assert "回覆串失敗，改普通發送" in caplog.text, caplog.text
        assert session.sent == ["好啊"]


class TestDenied:
    async def test_denied_logs_who_and_what(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await _feed(LogSvc(denied=True), LogSession())
        assert "user=202 權限不足，想做 manage 被拒" in caplog.text, caplog.text
