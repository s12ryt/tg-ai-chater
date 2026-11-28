"""AC-7.1 ~ AC-7.5：對話迴圈、tool calling、歷史持久化。"""

import pytest

from tgbot.core.agent import ChatAgent, MAX_ROUNDS
from tgbot.db.conn import open_db
from tgbot.db.history import add_message, get_history
from tgbot.llm import ChatMessage, LLMError, LLMReply, ToolCall, ToolSpec
from tgbot.skills.parser import ParsedSkill

CHAT = 100


class FakeLLM:
    """依序回傳預設 reply，記錄每次收到的 messages 與 tools。"""

    def __init__(self, replies):
        self._replies = list(replies)
        self.seen: list[tuple[str, list[ChatMessage], list[ToolSpec]]] = []

    async def complete(self, *, system, messages, tools):
        self.seen.append((system, list(messages), list(tools)))
        if not self._replies:
            return LLMReply(text="done")
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeTools:
    def __init__(self, specs=(), results=None, record=None):
        self._specs = list(specs)
        self._results = results or {}
        self.calls: list[tuple[str, dict]] = record if record is not None else []

    def specs(self):
        return list(self._specs)

    def owns(self, name):
        return name.startswith("mcp__")

    async def call(self, name, arguments):
        self.calls.append((name, arguments))
        value = self._results.get(name, f"result:{name}")
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "bot.db")
    yield db
    await db.close()


def spec(name="mcp__git__commit"):
    return ToolSpec(name=name, description="d")


def agent(conn, llm, tools=None, **kw):
    return ChatAgent(conn=conn, llm=llm, tools=tools or FakeTools(), **kw)


class TestPlainReply:
    async def test_text_reply_returned(self, conn):
        result = await agent(conn, FakeLLM([LLMReply(text="你好")])).handle(CHAT, "hi")
        assert result == "你好"

    async def test_user_and_assistant_persisted(self, conn):
        await agent(conn, FakeLLM([LLMReply(text="你好")])).handle(CHAT, "hi")
        rows = await get_history(conn, CHAT)
        assert [(r.role, r.content) for r in rows] == [("user", "hi"), ("assistant", "你好")]

    async def test_previous_history_sent_to_llm(self, conn):
        await add_message(conn, CHAT, "user", "舊問題")
        await add_message(conn, CHAT, "assistant", "舊回答")
        llm = FakeLLM([LLMReply(text="新回答")])
        await agent(conn, llm).handle(CHAT, "新問題")
        sent = [(m.role, m.content) for m in llm.seen[0][1]]
        assert sent == [("user", "舊問題"), ("assistant", "舊回答"), ("user", "新問題")]

    async def test_other_chat_history_not_leaked(self, conn):
        await add_message(conn, 999, "user", "別人的話")
        llm = FakeLLM([LLMReply(text="ok")])
        await agent(conn, llm).handle(CHAT, "hi")
        assert all("別人的話" != m.content for m in llm.seen[0][1])

    async def test_empty_reply_gets_placeholder(self, conn):
        result = await agent(conn, FakeLLM([LLMReply(text="  ")])).handle(CHAT, "hi")
        assert result.strip() != ""

    async def test_history_limited_by_max_history(self, conn):
        for i in range(10):
            await add_message(conn, CHAT, "user", f"m{i}")
        llm = FakeLLM([LLMReply(text="ok")])
        await agent(conn, llm, max_history=4).handle(CHAT, "now")
        assert len(llm.seen[0][1]) == 4


class TestSkillInjection:
    async def test_matched_skill_injected_into_system(self, conn):
        skills = [ParsedSkill("git", "處理 git rebase 衝突", "SKILL BODY", {})]
        llm = FakeLLM([LLMReply(text="ok")])
        await agent(conn, llm, skills=lambda: skills).handle(CHAT, "rebase 怎麼處理")
        assert "SKILL BODY" in llm.seen[0][0]

    async def test_unmatched_skill_not_injected(self, conn):
        skills = [ParsedSkill("git", "處理 git rebase 衝突", "SKILL BODY", {})]
        llm = FakeLLM([LLMReply(text="ok")])
        await agent(conn, llm, skills=lambda: skills).handle(CHAT, "今天天氣")
        assert "SKILL BODY" not in llm.seen[0][0]

    async def test_disabled_skill_not_injected(self, conn):
        skills = [ParsedSkill("git", "git rebase", "SKILL BODY", {}, enabled=False)]
        llm = FakeLLM([LLMReply(text="ok")])
        await agent(conn, llm, skills=lambda: skills).handle(CHAT, "rebase")
        assert "SKILL BODY" not in llm.seen[0][0]

    async def test_system_prompt_present_without_skills(self, conn):
        llm = FakeLLM([LLMReply(text="ok")])
        await agent(conn, llm).handle(CHAT, "hi")
        assert llm.seen[0][0].strip() != ""


class TestToolLoop:
    def _call(self, name="mcp__git__commit", args=None):
        return ToolCall(id="c1", name=name, arguments=args or {"m": "x"})

    async def test_tool_executed_then_final_text(self, conn):
        tools = FakeTools([spec()])
        llm = FakeLLM([LLMReply(tool_calls=(self._call(),)), LLMReply(text="完成")])
        result = await agent(conn, llm, tools).handle(CHAT, "commit")
        assert result == "完成"
        assert tools.calls == [("mcp__git__commit", {"m": "x"})]

    async def test_tool_specs_passed_to_llm(self, conn):
        tools = FakeTools([spec()])
        llm = FakeLLM([LLMReply(text="ok")])
        await agent(conn, llm, tools).handle(CHAT, "hi")
        assert [s.name for s in llm.seen[0][2]] == ["mcp__git__commit"]

    async def test_tool_result_fed_back_to_llm(self, conn):
        tools = FakeTools([spec()], {"mcp__git__commit": "COMMIT OK"})
        llm = FakeLLM([LLMReply(tool_calls=(self._call(),)), LLMReply(text="完成")])
        await agent(conn, llm, tools).handle(CHAT, "commit")
        roles = [m.role for m in llm.seen[1][1]]
        assert "tool" in roles
        assert any("COMMIT OK" in m.content for m in llm.seen[1][1])

    async def test_two_tool_calls_in_one_reply(self, conn):
        tools = FakeTools([spec()])
        calls = (self._call(), ToolCall(id="c2", name="mcp__git__log", arguments={}))
        llm = FakeLLM([LLMReply(tool_calls=calls), LLMReply(text="完成")])
        await agent(conn, llm, tools).handle(CHAT, "go")
        assert [c[0] for c in tools.calls] == ["mcp__git__commit", "mcp__git__log"]

    async def test_multi_round_tool_loop(self, conn):
        tools = FakeTools([spec()])
        llm = FakeLLM(
            [
                LLMReply(tool_calls=(self._call(),)),
                LLMReply(tool_calls=(self._call(),)),
                LLMReply(text="終於完成"),
            ]
        )
        assert await agent(conn, llm, tools).handle(CHAT, "go") == "終於完成"
        assert len(tools.calls) == 2

    async def test_tool_failure_does_not_break_conversation(self, conn):
        tools = FakeTools([spec()], {"mcp__git__commit": RuntimeError("tool boom")})
        llm = FakeLLM([LLMReply(tool_calls=(self._call(),)), LLMReply(text="已處理錯誤")])
        assert await agent(conn, llm, tools).handle(CHAT, "go") == "已處理錯誤"

    async def test_tool_failure_text_returned_to_llm(self, conn):
        tools = FakeTools([spec()], {"mcp__git__commit": RuntimeError("tool boom")})
        llm = FakeLLM([LLMReply(tool_calls=(self._call(),)), LLMReply(text="ok")])
        await agent(conn, llm, tools).handle(CHAT, "go")
        assert any("tool boom" in m.content for m in llm.seen[1][1])

    async def test_unknown_tool_reported_to_llm(self, conn):
        tools = FakeTools([spec()])
        llm = FakeLLM([LLMReply(tool_calls=(self._call("local_unknown"),)), LLMReply(text="ok")])
        await agent(conn, llm, tools).handle(CHAT, "go")
        assert any("local_unknown" in m.content for m in llm.seen[1][1])

    async def test_round_limit_aborts_with_message(self, conn):
        tools = FakeTools([spec()])
        llm = FakeLLM([LLMReply(tool_calls=(self._call(),))] * 10)
        result = await agent(conn, llm, tools, max_rounds=3).handle(CHAT, "go")
        assert "上限" in result
        assert len(tools.calls) == 3

    async def test_default_round_limit_exposed(self):
        assert MAX_ROUNDS >= 1

    async def test_tool_rounds_recorded_in_history(self, conn):
        tools = FakeTools([spec()])
        llm = FakeLLM([LLMReply(tool_calls=(self._call(),)), LLMReply(text="完成")])
        await agent(conn, llm, tools).handle(CHAT, "go")
        rows = await get_history(conn, CHAT)
        assert [r.role for r in rows] == ["user", "assistant"]
        assert rows[-1].content == "完成"


class TestErrors:
    async def test_llm_error_returns_readable_text(self, conn):
        llm = FakeLLM([LLMError("HTTP 401 unauthorized")])
        result = await agent(conn, llm).handle(CHAT, "hi")
        assert "失敗" in result or "錯誤" in result

    async def test_llm_error_does_not_leak_api_key(self, conn):
        llm = FakeLLM([LLMError("bad key sk-secret-123")])
        result = await agent(conn, llm).handle(CHAT, "hi")
        assert "sk-secret-123" not in result

    async def test_llm_error_still_persists_user_message(self, conn):
        await agent(conn, FakeLLM([LLMError("boom")])).handle(CHAT, "hi")
        rows = await get_history(conn, CHAT)
        assert [r.role for r in rows] == ["user"]

    async def test_unexpected_error_returns_readable_text(self, conn):
        result = await agent(conn, FakeLLM([RuntimeError("weird")])).handle(CHAT, "hi")
        assert result.strip() != ""
        assert "weird" not in result

    async def test_blank_user_message_rejected_without_llm_call(self, conn):
        llm = FakeLLM([LLMReply(text="never")])
        result = await agent(conn, llm).handle(CHAT, "   ")
        assert llm.seen == []
        assert result.strip() != ""
