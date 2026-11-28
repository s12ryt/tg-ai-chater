"""用量累計與回覆統計列（AC-19.5、AC-19.6）。"""

import aiosqlite
import pytest

from tgbot.bot.service import BotService
from tgbot.bot.stats import stats_line
from tgbot.core import agent as agent_mod
from tgbot.core.agent import ChatAgent
from tgbot.core.usage import Usage, accumulate
from tgbot.db.schema import init_schema
from tgbot.db.settings import CONTEXT_LIMIT, set_setting
from tgbot.llm.types import LLMReply, ToolCall


def test_accumulate_takes_last_prompt_and_sums_output():
    first = accumulate(None, LLMReply(prompt_tokens=100, completion_tokens=5, elapsed=0.5))
    second = accumulate(
        first, LLMReply(prompt_tokens=150, completion_tokens=20, elapsed=0.5, usage_estimated=True)
    )
    assert first == Usage(100, 5, 0.5, False)
    assert second == Usage(150, 25, 1.0, True)


def test_accumulate_tolerates_replies_without_usage():
    assert accumulate(None, LLMReply(text="嗨")) == Usage()


def test_stats_line_shows_used_total_and_speed():
    line = stats_line(Usage(32000, 25, 1.0), 128000)
    assert "32,000 / 128,000" in line and "25%" in line and "25.0 tokens/s" in line


def test_stats_line_marks_estimate_and_unset_total():
    line = stats_line(Usage(1234, 0, 1.0, True), None)
    assert "1,234（估） / 未設定" in line
    assert "tokens/s" not in line


@pytest.fixture
def no_db(monkeypatch):
    async def add(*args, **kwargs):
        return None

    async def get(*args, **kwargs):
        return []

    monkeypatch.setattr(agent_mod, "add_message", add)
    monkeypatch.setattr(agent_mod, "get_history", get)


class FakeLlm:
    def __init__(self, replies):
        self.replies = list(replies)

    async def complete(self, *, system, messages, tools):
        return self.replies.pop(0)


class FakeTools:
    def specs(self):
        return []

    async def call(self, name, arguments):
        return "ok"


async def test_agent_accumulates_usage_across_tool_rounds(no_db):
    llm = FakeLlm(
        [
            LLMReply(
                tool_calls=(ToolCall(id="c", name="t", arguments={}),),
                prompt_tokens=100,
                completion_tokens=5,
                elapsed=0.5,
            ),
            LLMReply(text="好", prompt_tokens=150, completion_tokens=20, elapsed=0.5),
        ]
    )
    agent = ChatAgent(conn=None, llm=llm, tools=FakeTools())
    await agent.handle(1, "嗨")
    assert agent.last_usage == Usage(150, 25, 1.0, False)


class FakeAgent:
    last_usage = None

    async def handle(self, chat_id, text, *, context="", **kw):
        return "答案"


class FakeSettings:
    def is_admin(self, user_id):
        return True

    def can_approve_patch(self, user_id):
        return False


@pytest.fixture
async def conn():
    db = await aiosqlite.connect(":memory:")
    await init_schema(db)
    yield db
    await db.close()


def service_with(conn, usage):
    agent = FakeAgent()
    agent.last_usage = usage
    return BotService(settings=FakeSettings(), conn=conn, agent=agent, mcp=None, author=None, applier=None)


async def test_chat_appends_stats_line(conn):
    await set_setting(conn, CONTEXT_LIMIT, "1000")
    reply = await service_with(conn, Usage(100, 10, 1.0)).chat(1, 7, "嗨")
    assert reply == "答案\n\n【用量】上下文 100 / 1,000 tokens（10%）｜本輪輸出 10 tokens｜10.0 tokens/s"


async def test_chat_without_usage_or_total(conn):
    assert await service_with(conn, None).chat(1, 7, "嗨") == "答案"
    assert "未設定" in await service_with(conn, Usage(100, 10, 1.0)).chat(1, 7, "嗨")
