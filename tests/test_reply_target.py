"""AC-28：機器人自己的話要標回給誰，別人一開口才不會串到上一個人身上。

1. TestReplyMark      L71   voiced() 對機器人回覆冠「（回X）」，使用者行與計數不變
2. TestFacing         L105  facing() 的本輪發話者宣告與標記說明
3. TestAssistantSaved L131  回覆對象落到 messages.payload，content 仍是原話
4. TestSystemWiring   L171  宣告注入 system prompt 的時機與位置
5. TestCrossTalk      L203  A 聊完換 B 問，送給模型的歷史分得出誰是誰
"""

import pytest

from tgbot.core.agent import ChatAgent
from tgbot.core.persona import PERSONA
from tgbot.core.speaker import facing, speakers, voiced
from tgbot.db.conn import open_db
from tgbot.db.history import get_history
from tgbot.llm import ChatMessage, LLMReply, ToolSpec
from tgbot.skills.injector import build_system_prompt

CHAT = 300
FISH = 2001
MING = 2002
MEMORY = "# 關於 魚片（本群）\n愛吃白米飯"


class FakeLLM:
    """記錄每次收到的 system 與 messages。"""

    def __init__(self, answer="好"):
        self._answer = answer
        self.seen: list[tuple[str, list[ChatMessage], list[ToolSpec]]] = []

    async def complete(self, *, system, messages, tools):
        self.seen.append((system, list(messages), list(tools)))
        return LLMReply(text=self._answer)


class FakeTools:
    def specs(self):
        return []

    async def call(self, name, arguments):
        return ""


class Row:
    """最小歷史列，測純函式用。"""

    def __init__(self, role, content, payload=None):
        self.role = role
        self.content = content
        self.payload = payload


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "reply.db")
    yield db
    await db.close()


def agent(conn, llm, **kw):
    return ChatAgent(conn=conn, llm=llm, tools=FakeTools(), **kw)


def texts(llm, turn=-1):
    return [(m.role, m.content) for m in llm.seen[turn][1]]


class TestReplyMark:
    def test_assistant_with_target_gets_mark(self):
        assert voiced("assistant", "你好", {"name": "魚片"}) == "（回魚片）你好"

    def test_assistant_without_payload_is_untouched(self):
        assert voiced("assistant", "你好", None) == "你好"

    def test_assistant_with_id_only_is_untouched(self):
        assert voiced("assistant", "你好", {"user_id": FISH}) == "你好"

    def test_assistant_is_never_prefixed_as_speaker(self):
        assert voiced("assistant", "你好", {"name": "魚片"}) != "魚片：你好"

    def test_user_line_keeps_colon_style(self):
        assert voiced("user", "嗨", {"name": "魚片"}) == "魚片：嗨"

    def test_tool_role_is_untouched(self):
        assert voiced("tool", "結果", {"name": "魚片"}) == "結果"

    def test_garbage_payload_is_untouched(self):
        assert voiced("assistant", "你好", "壞資料") == "你好"

    def test_assistant_target_does_not_count_as_speaker(self):
        rows = [
            Row("user", "嗨", {"name": "魚片", "user_id": FISH}),
            Row("assistant", "好", {"name": "魚片", "user_id": FISH}),
        ]
        assert speakers(rows) == 1


class TestFacing:
    def test_mentions_the_current_speaker(self):
        assert "魚片" in facing("魚片")

    def test_explains_the_speaker_mark(self):
        assert "：" in facing("魚片")

    def test_explains_the_reply_mark(self):
        assert "（回" in facing("魚片")

    def test_tells_model_not_to_copy_marks(self):
        assert "標記" in facing("魚片")

    def test_blank_name_gives_nothing(self):
        assert facing("") == ""

    def test_whitespace_name_gives_nothing(self):
        assert facing("   ") == ""

    def test_name_is_stripped(self):
        assert facing("  魚片  ") == facing("魚片")


class TestAssistantSaved:
    async def test_target_lands_in_assistant_payload(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        rows = await get_history(conn, CHAT, limit=10)
        said = next(r for r in rows if r.role == "assistant")
        assert said.payload == {"name": "魚片", "user_id": FISH}

    async def test_assistant_content_is_stored_raw(self, conn):
        llm = FakeLLM(answer="你好")
        await agent(conn, llm).handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        rows = await get_history(conn, CHAT, limit=10)
        said = next(r for r in rows if r.role == "assistant")
        assert said.content == "你好"

    async def test_no_speaker_leaves_payload_empty(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨")
        rows = await get_history(conn, CHAT, limit=10)
        said = next(r for r in rows if r.role == "assistant")
        assert said.payload is None

    async def test_mark_is_not_doubled_on_reread(self, conn):
        llm = FakeLLM(answer="你好")
        bot = agent(conn, llm)
        await bot.handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        await bot.handle(CHAT, "還在嗎", speaker="魚片", speaker_id=FISH)
        seen = texts(llm)
        assert ("assistant", "（回魚片）你好") in seen
        assert ("assistant", "（回魚片）（回魚片）你好") not in seen


class TestSystemWiring:
    async def test_declaration_is_injected_when_speaker_known(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        assert facing("魚片") in llm.seen[0][0]

    async def test_no_speaker_no_declaration(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨")
        assert llm.seen[0][0] == build_system_prompt("嗨", [], base=PERSONA)

    async def test_blank_speaker_no_declaration(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", speaker="   ", speaker_id=None)
        assert llm.seen[0][0] == build_system_prompt("嗨", [], base=PERSONA)

    async def test_declaration_sits_before_memory(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(
            CHAT, "嗨", speaker="魚片", speaker_id=FISH, context=MEMORY
        )
        system = llm.seen[0][0]
        assert system.index(facing("魚片")) < system.index(MEMORY)

    async def test_declaration_sits_after_clock(self, conn):
        llm = FakeLLM()
        await agent(conn, llm, tz="UTC").handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        system = llm.seen[0][0]
        assert system.index("時區") < system.index(facing("魚片"))


class TestCrossTalk:
    async def test_first_reply_is_marked_as_addressed_to_the_first_person(self, conn):
        llm = FakeLLM(answer="哼，白米飯真樸素")
        bot = agent(conn, llm)
        await bot.handle(CHAT, "我喜歡吃白米飯", speaker="魚片", speaker_id=FISH)
        await bot.handle(CHAT, "你好", speaker="小明", speaker_id=MING)
        seen = texts(llm)
        assert ("user", "魚片：我喜歡吃白米飯") in seen
        assert ("assistant", "（回魚片）哼，白米飯真樸素") in seen
        assert ("user", "小明：你好") in seen

    async def test_declaration_switches_to_the_new_speaker(self, conn):
        llm = FakeLLM()
        bot = agent(conn, llm)
        await bot.handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        await bot.handle(CHAT, "你好", speaker="小明", speaker_id=MING)
        system = llm.seen[-1][0]
        assert facing("小明") in system
        assert facing("魚片") not in system

    async def test_bot_reply_is_never_attributed_to_the_new_speaker(self, conn):
        llm = FakeLLM()
        bot = agent(conn, llm)
        await bot.handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        await bot.handle(CHAT, "你好", speaker="小明", speaker_id=MING)
        said = [c for r, c in texts(llm) if r == "assistant"]
        assert said
        assert all(not c.startswith("小明：") for c in said)

    async def test_each_reply_keeps_its_own_target(self, conn):
        llm = FakeLLM(answer="好")
        bot = agent(conn, llm)
        await bot.handle(CHAT, "嗨", speaker="魚片", speaker_id=FISH)
        await bot.handle(CHAT, "你好", speaker="小明", speaker_id=MING)
        await bot.handle(CHAT, "還在嗎", speaker="魚片", speaker_id=FISH)
        said = [c for r, c in texts(llm) if r == "assistant"]
        assert "（回魚片）好" in said
        assert "（回小明）好" in said
