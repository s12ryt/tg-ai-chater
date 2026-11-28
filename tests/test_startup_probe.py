"""啟動探針：用真實 aiogram Bot 驗證開機自檢行為（RED）。

功能實作位置：
1. ProbeSession  L30  假 session，分別回 GetMe / GetWebhookInfo 並記錄 DeleteWebhook
2. TestCollect   L85  collect_facts() 把兩個 API 回傳攤平成 BotFacts
3. TestPrepare   L115 prepare() 必須清掉 webhook 並回傳可寫 log 的報告
4. TestFailsafe  L145 API 掛掉時不可阻斷啟動
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import TelegramMethod
from aiogram.types import User, WebhookInfo

from tgbot.bot.probe import collect_facts, prepare

pytestmark = pytest.mark.asyncio

BOT_ID = 777
BOT_NAME = "cute_ai_bot"
TOKEN = "777:TESTTESTTESTTESTTESTTESTTESTTESTTES"


class ProbeSession(BaseSession):
    def __init__(self, *, username: str = BOT_NAME, reads_all: bool = True, hook: str = "", pending: int = 0, boom: str = "") -> None:
        super().__init__()
        self.username = username
        self.reads_all = reads_all
        self.hook = hook
        self.pending = pending
        self.boom = boom
        self.calls: list[str] = []
        self.dropped: list[bool] = []

    async def close(self) -> None:
        return None

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None):
        name = type(method).__name__
        self.calls.append(name)
        if name == self.boom:
            raise RuntimeError("telegram 壞了")
        if name == "GetMe":
            return User(
                id=BOT_ID,
                is_bot=True,
                first_name="Cute",
                username=self.username or None,
                can_read_all_group_messages=self.reads_all,
            )
        if name == "GetWebhookInfo":
            return WebhookInfo(
                url=self.hook,
                has_custom_certificate=False,
                pending_update_count=self.pending,
            )
        if name == "DeleteWebhook":
            self.dropped.append(bool(getattr(method, "drop_pending_updates", False)))
            return True
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""


def make_bot(session: ProbeSession) -> Bot:
    return Bot(token=TOKEN, session=session)


class TestCollect:
    async def test_reads_username_and_privacy(self):
        session = ProbeSession(reads_all=False)
        facts = await collect_facts(make_bot(session))
        assert facts.username == BOT_NAME
        assert facts.reads_all_group_messages is False

    async def test_reads_webhook_url_and_pending(self):
        session = ProbeSession(hook="https://example.com/hook", pending=7)
        facts = await collect_facts(make_bot(session))
        assert facts.webhook_url == "https://example.com/hook"
        assert facts.pending_updates == 7

    async def test_missing_username_becomes_blank(self):
        facts = await collect_facts(make_bot(ProbeSession(username="")))
        assert facts.username == ""

    async def test_queries_both_endpoints(self):
        session = ProbeSession()
        await collect_facts(make_bot(session))
        assert "GetMe" in session.calls and "GetWebhookInfo" in session.calls


class TestPrepare:
    async def test_deletes_webhook_when_present(self):
        session = ProbeSession(hook="https://example.com/hook")
        await prepare(make_bot(session))
        assert session.dropped == [True]

    async def test_skips_delete_when_no_webhook(self):
        session = ProbeSession()
        await prepare(make_bot(session))
        assert session.dropped == []

    async def test_report_mentions_webhook_issue(self):
        text = await prepare(make_bot(ProbeSession(hook="https://example.com/hook")))
        assert "webhook" in text.lower()

    async def test_report_mentions_privacy_issue(self):
        text = await prepare(make_bot(ProbeSession(reads_all=False)))
        assert "隱私" in text

    async def test_healthy_report(self):
        text = await prepare(make_bot(ProbeSession()))
        assert "自檢通過" in text


class TestFailsafe:
    async def test_getme_failure_does_not_raise(self):
        text = await prepare(make_bot(ProbeSession(boom="GetMe")))
        assert isinstance(text, str) and text

    async def test_webhook_info_failure_does_not_raise(self):
        text = await prepare(make_bot(ProbeSession(boom="GetWebhookInfo")))
        assert isinstance(text, str) and text

    async def test_delete_failure_does_not_raise(self):
        session = ProbeSession(hook="https://example.com/hook", boom="DeleteWebhook")
        text = await prepare(make_bot(session))
        assert isinstance(text, str) and text
