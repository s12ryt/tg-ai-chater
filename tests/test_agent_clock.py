"""system prompt 的環境時間注入（AC-26.1 / AC-26.6 / AC-26.8）。

- 不給時區就完全不動 prompt   : test_without_tz_prompt_is_unchanged
- 給時區就注入中文時間行     : test_tz_injects_time_line
- 時間在人設之後、記憶之前   : test_time_sits_between_persona_and_memory
- 工具輪次之間時間都在       : test_time_is_present_in_every_call
- 壞時區不讓對話失敗         : test_bad_tz_still_answers
"""

from __future__ import annotations

import pytest

from tgbot.core.agent import ChatAgent
from tgbot.core.persona import PERSONA
from tgbot.db.conn import open_db
from tgbot.llm import LLMReply, ToolCall
from tgbot.skills.injector import build_system_prompt

CHAT = 11
MEMORY = "# 關於 小明（本群）\n愛吃魚"


class FakeLLM:
    def __init__(self, replies=None):
        self.replies = list(replies or [LLMReply(text="好")])
        self.seen: list[str] = []

    async def complete(self, *, system, messages, tools=()):
        self.seen.append(system)
        return self.replies.pop(0) if self.replies else LLMReply(text="好")


class FakeTools:
    def specs(self):
        return []

    async def call(self, name, arguments):
        return "ok"


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "clock.db")
    yield db
    await db.close()


def agent(conn, llm, **kw):
    return ChatAgent(conn=conn, llm=llm, tools=FakeTools(), **kw)


class TestTimeInjection:
    async def test_without_tz_prompt_is_unchanged(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨")
        assert llm.seen[0] == build_system_prompt("嗨", [], base=PERSONA)

    @pytest.mark.parametrize("blank", ["", "   "])
    async def test_blank_tz_adds_nothing(self, conn, blank):
        llm = FakeLLM()
        await agent(conn, llm, tz=blank).handle(CHAT, "嗨")
        assert llm.seen[0] == build_system_prompt("嗨", [], base=PERSONA)

    async def test_tz_injects_time_line(self, conn):
        llm = FakeLLM()
        await agent(conn, llm, tz="Asia/Taipei").handle(CHAT, "嗨")
        assert "現在是" in llm.seen[0]
        assert "時區 Asia/Taipei (UTC+8)" in llm.seen[0]

    async def test_time_sits_between_persona_and_memory(self, conn):
        llm = FakeLLM()
        await agent(conn, llm, tz="Asia/Taipei").handle(CHAT, "嗨", context=MEMORY)
        system = llm.seen[0]
        assert system.index(PERSONA) < system.index("現在是") < system.index(MEMORY)

    async def test_time_is_present_in_every_call(self, conn):
        llm = FakeLLM(
            [LLMReply(tool_calls=(ToolCall(id="1", name="t", arguments={}),)), LLMReply(text="完成")]
        )
        answer = await agent(conn, llm, tz="Asia/Taipei").handle(CHAT, "做事")
        assert answer == "完成"
        assert all("現在是" in system for system in llm.seen)

    async def test_bad_tz_still_answers(self, conn):
        llm = FakeLLM()
        answer = await agent(conn, llm, tz="Mars/Olympus").handle(CHAT, "嗨")
        assert answer == "好"
        assert "UTC+0" in llm.seen[0]
