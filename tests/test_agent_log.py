"""AC-25.5 / 25.11 / 25.12 / 25.17：模型端發生的事要留得下來查。

- FakeLLM / FakeTools  L16  依序回覆、可讓工具失敗
- no_db                L40  不碰資料庫的歷史
- TestLLMFailure       L53  模型失敗與未預期錯誤都要留 warning，答案照舊
- TestToolFailure      L68  工具失敗要留下工具名與原因
- TestDebugPrompt      L80  DEBUG 印完整 system prompt，平時不印
- TestCounters         L93  last_history / last_rounds 每次都從頭算
"""

import logging

import pytest

import tgbot.core.agent as agent_mod
from tgbot.core.agent import ChatAgent
from tgbot.core.persona import PERSONA
from tgbot.db.models import MessageRow
from tgbot.llm import LLMError, LLMReply, ToolCall

pytestmark = pytest.mark.asyncio
CHAT = 100
LLM_FAIL = "呼叫模型失敗，請稍後再試或檢查設定。"
UNEXPECTED = "處理訊息時發生未預期的錯誤。"


class FakeLLM:
    def __init__(self, *replies: object) -> None:
        self._replies = list(replies)

    async def complete(self, *, system: str, messages: list, tools: list) -> object:
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeTools:
    def __init__(self, fail: bool = False) -> None:
        self._fail = fail

    def specs(self) -> list:
        return []

    def owns(self, name: str) -> bool:
        return name.startswith("mcp__")

    async def call(self, name: str, arguments: dict) -> str:
        if self._fail:
            raise RuntimeError("tool down")
        return "ok"


ROWS = [
    MessageRow(1, CHAT, "user", "嗨", {"name": "小明", "user_id": 1}, 0),
    MessageRow(2, CHAT, "user", "你好", {"name": "小美", "user_id": 2}, 0),
    MessageRow(3, CHAT, "user", "再問", {"name": "小明", "user_id": 1}, 0),
    MessageRow(4, CHAT, "assistant", "答", None, 0),
]


@pytest.fixture
def no_db(monkeypatch: pytest.MonkeyPatch) -> None:
    async def add(*_a: object, **_k: object) -> None:
        return None

    async def get(*_a: object, **_k: object) -> list:
        return list(ROWS)

    monkeypatch.setattr(agent_mod, "add_message", add)
    monkeypatch.setattr(agent_mod, "get_history", get)


def make(llm: FakeLLM, tools: FakeTools | None = None) -> ChatAgent:
    return ChatAgent(conn=None, llm=llm, tools=tools or FakeTools())


def tool_call() -> ToolCall:
    return ToolCall(id="c1", name="mcp__git__commit", arguments={"msg": "x"})


class TestLLMFailure:
    async def test_llm_error_is_logged(self, no_db: None, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            answer = await make(FakeLLM(LLMError("boom"))).handle(CHAT, "嗨")
        assert answer == LLM_FAIL
        assert f"chat={CHAT}" in caplog.text
        assert "boom" in caplog.text
        assert "WARNING" in caplog.text

    async def test_unexpected_error_is_logged(self, no_db: None, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            answer = await make(FakeLLM(RuntimeError("oops"))).handle(CHAT, "嗨")
        assert answer == UNEXPECTED
        assert "oops" in caplog.text
        assert f"chat={CHAT}" in caplog.text


class TestToolFailure:
    async def test_failed_tool_is_logged_with_name(self, no_db: None, caplog: pytest.LogCaptureFixture) -> None:
        llm = FakeLLM(LLMReply(tool_calls=(tool_call(),)), LLMReply(text="好了"))
        with caplog.at_level(logging.INFO, logger="tgbot"):
            answer = await make(llm, FakeTools(fail=True)).handle(CHAT, "做")
        assert answer == "好了"
        assert "mcp__git__commit" in caplog.text
        assert "tool down" in caplog.text


class TestDebugPrompt:
    async def test_system_prompt_is_logged_at_debug(self, no_db: None, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.DEBUG, logger="tgbot"):
            await make(FakeLLM(LLMReply(text="好"))).handle(CHAT, "嗨")
        assert "system prompt:" in caplog.text
        assert PERSONA[:12] in caplog.text

    async def test_system_prompt_is_quiet_at_info(self, no_db: None, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="tgbot"):
            await make(FakeLLM(LLMReply(text="好"))).handle(CHAT, "嗨")
        assert "system prompt:" not in caplog.text


class TestCounters:
    async def test_history_and_rounds_are_reported(self, no_db: None) -> None:
        agent = make(FakeLLM(LLMReply(text="好")))
        await agent.handle(CHAT, "嗨")
        assert agent.last_history == (4, 2)
        assert agent.last_rounds == 1

    async def test_tool_round_counts_as_an_extra_round(self, no_db: None) -> None:
        agent = make(FakeLLM(LLMReply(tool_calls=(tool_call(),)), LLMReply(text="好")))
        await agent.handle(CHAT, "嗨")
        assert agent.last_rounds == 2

    async def test_counters_reset_each_turn(self, no_db: None) -> None:
        agent = make(
            FakeLLM(LLMReply(tool_calls=(tool_call(),)), LLMReply(text="好"), LLMReply(text="好"))
        )
        await agent.handle(CHAT, "嗨")
        await agent.handle(CHAT, "再問")
        assert agent.last_rounds == 1

    async def test_fresh_agent_has_zero_counters(self) -> None:
        agent = make(FakeLLM())
        assert agent.last_rounds == 0
        assert agent.last_history == (0, 0)
