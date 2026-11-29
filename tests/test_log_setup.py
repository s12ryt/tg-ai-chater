"""AC-25.14 / 25.16：LOG_LEVEL 環境變數與啟動設定摘要。

- 替身           L..  FakeSettings / Closable / FakeBot
- TestLevel     L..  等級名稱轉換；不認得就退回 INFO
- TestSetup     L..  setup() 套用等級與格式
- TestSummary   L..  摘要列出重點，密鑰一律不出現
- TestMain      L..  run.main 讀 LOG_LEVEL 並印出摘要
"""

import asyncio
import logging

import pytest

import run as run_mod
from tgbot.logsetup import FORMAT, level_of, setup, summary

NAMES = [
    ("DEBUG", logging.DEBUG),
    ("info", logging.INFO),
    (" WARNING ", logging.WARNING),
    ("warn", logging.WARNING),
]
JUNK = ["", None, "LOUD", "42", "NOTSET"]


class FakeSettings:
    admin_ids = {1, 2}
    patch_approver_ids = {3}
    llm_provider = "openai"
    llm_model = "gpt-4o"
    llm_base_url = "http://secret-host/v1"
    max_history = 40
    max_tool_rounds = 8
    tg_token = "SECRET-TOKEN-123"
    llm_api_key = "sk-SECRET-KEY"


class Closable:
    async def close(self):
        return None


class FakeBot:
    def __init__(self, token):
        self.session = Closable()


class TestLevel:
    @pytest.mark.parametrize(("raw", "level"), NAMES)
    def test_names(self, raw, level):
        assert level_of(raw) == level

    @pytest.mark.parametrize("raw", JUNK)
    def test_invalid_falls_back_to_info(self, raw):
        assert level_of(raw) == logging.INFO


class TestSetup:
    def test_applies_level_and_format(self, monkeypatch):
        seen = {}
        monkeypatch.setattr(logging, "basicConfig", lambda **kw: seen.update(kw))
        setup("DEBUG")
        assert seen == {"level": logging.DEBUG, "format": FORMAT}


class TestSummary:
    def test_lists_counts_and_names(self):
        text = summary(FakeSettings(), 8000)
        for part in (
            "admin 2 人",
            "核准人 1 人",
            "模型 openai/gpt-4o",
            "歷史 40 則",
            "工具上限 8 輪",
            "context 上限 8000",
            "側寫 10 則",
            "氛圍 30 則",
        ):
            assert part in text

    def test_missing_context_limit_says_so(self):
        assert "context 上限 未設" in summary(FakeSettings())

    def test_secrets_never_appear(self):
        text = summary(FakeSettings(), 8000)
        assert "SECRET-TOKEN-123" not in text
        assert "sk-SECRET-KEY" not in text
        assert "http://secret-host" not in text


class TestMain:
    async def test_reads_log_level_and_prints_summary(self, monkeypatch, caplog):
        seen = {}

        class Hub(Closable):
            async def aclose(self):
                return None

        class Svc:
            async def context_limit(self):
                return 8000

        class Dispatcher:
            async def start_polling(self, bot):
                return None

        async def stack():
            async def refresh():
                await asyncio.sleep(3600)

            return (FakeSettings(), Closable(), Closable(), Hub(), Svc(), refresh)

        async def prepare(_bot):
            return "自檢完成"

        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setattr(run_mod, "load_dotenv", lambda *_a, **_k: None)
        monkeypatch.setattr(run_mod, "setup", lambda raw: seen.__setitem__("raw", raw))
        monkeypatch.setattr(run_mod, "build_stack", stack)
        monkeypatch.setattr(run_mod, "build_dispatcher", lambda svc: Dispatcher())
        monkeypatch.setattr(run_mod, "prepare", prepare)
        monkeypatch.setattr("aiogram.Bot", FakeBot)
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await run_mod.main()
            await asyncio.sleep(0)
        assert seen["raw"] == "DEBUG"
        assert "啟動設定" in caplog.text
        assert "自檢完成" in caplog.text
