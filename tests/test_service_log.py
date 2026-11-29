"""AC-25.2 / 25.3 / 25.4 / 25.5 / 25.10：service 層的對話 log。

- TestRecall   L64  service.chat 會印出載入了哪些記憶、歷史幾則幾人、模型用量
- TestNothing  L93  完全沒記憶也要明說
- TestBare     L101 假 agent 沒有計數器也不得出錯
- TestFailure  L110 讀記憶失敗要留 warning，且仍照常回答
"""

import logging
import re

import pytest

from tgbot.bot.service import BotService
from tgbot.core.memory import Recall
from tgbot.core.trace import traced
from tgbot.core.usage import Usage

pytestmark = pytest.mark.asyncio

CHAT = 200
USER = 1001
USAGE = Usage(prompt_tokens=100, completion_tokens=20, elapsed=1.5)


class OpenSettings:
    """對話對所有人開放；權限不是這支測試的題目。"""

    admin_ids = (1,)

    def is_admin(self, user_id):
        return True

    def can_approve_patch(self, user_id):
        return False


class SpyAgent:
    """帶著上一輪計數器的 agent；handle 只回固定答案。"""

    def __init__(self, *, usage=USAGE, rounds=2, hist=(6, 2)) -> None:
        self.last_usage = usage
        self.last_rounds = rounds
        self.last_history = hist

    async def handle(self, chat_id, text, **kw):
        return "好"


class BareAgent:
    """什麼計數器都沒有，模擬舊的假 agent。"""

    async def handle(self, chat_id, text, **kw):
        return "好"


class SpyMemory:
    last_recall = Recall(blocks=("本群側寫",), chars=120, clipped=False)

    async def context_for(self, **kw):
        return "# 關於 小明（本群）\n愛講話"


class BrokenMemory:
    async def context_for(self, **kw):
        raise RuntimeError("db locked")


def service(agent, memory=None):
    return BotService(
        settings=OpenSettings(),
        conn=None,
        agent=agent,
        mcp=None,
        author=None,
        applier=None,
        memory=memory,
    )


class TestRecall:
    async def test_logs_loaded_blocks(self, caplog):
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await service(SpyAgent(), SpyMemory()).chat(CHAT, USER, "嗨", "小明")
        assert "記憶 user=1001 載入=本群側寫 共 120 字" in caplog.text

    async def test_logs_history_shape(self, caplog):
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await service(SpyAgent(), SpyMemory()).chat(CHAT, USER, "嗨", "小明")
        assert "歷史 6則 2人" in caplog.text

    async def test_logs_model_usage(self, caplog):
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await service(SpyAgent(), SpyMemory()).chat(CHAT, USER, "嗨", "小明")
        assert "模型 耗時=1500ms token=120 工具=2輪" in caplog.text

    async def test_lines_share_the_callers_trace_code(self, caplog):
        with caplog.at_level(logging.INFO, logger="tgbot"), traced() as code:
            await service(SpyAgent(), SpyMemory()).chat(CHAT, USER, "嗨", "小明")
        marks = {
            re.match(r"\[([0-9a-f]{6})\]", record.getMessage()).group(1)
            for record in caplog.records
        }
        assert marks == {code}


class TestNothing:
    async def test_says_so_when_no_memory(self, caplog):
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await service(SpyAgent()).chat(CHAT, USER, "嗨", "小明")
        assert "記憶 user=1001 完全沒有記憶" in caplog.text


class TestBare:
    async def test_missing_counters_do_not_break(self, caplog):
        with caplog.at_level(logging.INFO, logger="tgbot"):
            answer = await service(BareAgent()).chat(CHAT, USER, "嗨", "小明")
        assert answer == "好"
        assert "歷史 0則 0人" in caplog.text
        assert "模型 耗時=0ms token=? 工具=0輪" in caplog.text


class TestFailure:
    async def test_broken_memory_warns_and_still_answers(self, caplog):
        with caplog.at_level(logging.INFO, logger="tgbot"):
            answer = await service(SpyAgent(usage=None), BrokenMemory()).chat(CHAT, USER, "嗨", "小明")
        assert answer == "好"
        assert "WARNING" in caplog.text
        assert "user=1001" in caplog.text
        assert "db locked" in caplog.text
