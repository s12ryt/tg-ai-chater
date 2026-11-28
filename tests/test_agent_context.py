"""AC-17.1 / 17.2：ChatAgent 接受記憶 context 且不影響原有 system prompt。"""

from __future__ import annotations

import pytest

from tgbot.core.agent import ChatAgent
from tgbot.db.conn import open_db
from tgbot.db.history import get_history
from tgbot.llm import LLMReply, ToolCall
from tgbot.core.persona import PERSONA
from tgbot.skills.injector import build_system_prompt
from tgbot.skills.parser import ParsedSkill

CHAT = 7
MEMORY = "# 這個群的氛圍\n大家都在聊貓"
SKILL = ParsedSkill(name="cat", description="貓咪飼養相關問題", body="貓咪照顧規則")


class FakeLLM:
    def __init__(self, replies=None):
        self.replies = list(replies or [LLMReply(text="好")])
        self.seen: list[tuple[str, int]] = []

    async def complete(self, *, system, messages, tools=()):
        self.seen.append((system, len(messages)))
        return self.replies.pop(0) if self.replies else LLMReply(text="好")


class FakeTools:
    def __init__(self):
        self.called: list[str] = []

    def specs(self):
        return []

    async def call(self, name, arguments):
        self.called.append(name)
        return "ok"


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "a.db")
    yield db
    await db.close()


def agent(conn, llm, tools=None, skills=()):
    return ChatAgent(conn=conn, llm=llm, tools=tools or FakeTools(), skills=lambda: list(skills))


class TestContextInjection:
    async def test_context_is_appended_to_system(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", context=MEMORY)
        system = llm.seen[0][0]
        assert MEMORY in system
        assert system.index(PERSONA) < system.index(MEMORY)

    async def test_without_context_system_is_unchanged(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨")
        assert llm.seen[0][0] == build_system_prompt("嗨", [], base=PERSONA)

    async def test_blank_context_adds_nothing(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", context="   ")
        assert llm.seen[0][0] == build_system_prompt("嗨", [], base=PERSONA)

    async def test_skill_and_context_coexist(self, conn):
        llm = FakeLLM()
        await agent(conn, llm, skills=[SKILL]).handle(CHAT, "貓咪怎麼養", context=MEMORY)
        system = llm.seen[0][0]
        assert "貓咪照顧規則" in system
        assert MEMORY in system
        assert system.index("貓咪照顧規則") < system.index(MEMORY)

    async def test_context_survives_tool_rounds(self, conn):
        llm = FakeLLM(
            [LLMReply(tool_calls=(ToolCall(id="1", name="t", arguments={}),)), LLMReply(text="完成")]
        )
        tools = FakeTools()
        answer = await agent(conn, llm, tools).handle(CHAT, "做事", context=MEMORY)
        assert answer == "完成"
        assert tools.called == ["t"]
        assert all(MEMORY in system for system, _ in llm.seen)

    async def test_context_is_not_written_to_history(self, conn):
        await agent(conn, FakeLLM()).handle(CHAT, "嗨", context=MEMORY)
        rows = await get_history(conn, CHAT)
        assert [r.content for r in rows] == ["嗨", "好"]
