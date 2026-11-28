"""AC-23：群聊裡誰是誰不能混在一起。

1. TestHistoryCarriesName  L47   歷史送進 LLM 時帶著說話者的名字
2. TestTwoPeople           L85   兩個人輪流發言，各自的話歸各自
3. TestNoName              L126  沒名字時行為與舊版一致（回歸保護）
4. TestPayloadStored       L152  名字與 id 真的落到 messages.payload
5. TestServiceWiring       L178  service.chat 把名字一路傳到 agent 與記憶
"""

import pytest

from tgbot.core.agent import ChatAgent
from tgbot.db.conn import open_db
from tgbot.db.history import get_history
from tgbot.llm import ChatMessage, LLMReply, ToolSpec

CHAT = 100
MING = 1001
MEI = 1002

pytestmark = pytest.mark.asyncio


class FakeLLM:
    """記錄每次收到的 system 與 messages，好檢查歷史長什麼樣。"""

    def __init__(self, answer="好"):
        self._answer = answer
        self.seen: list[tuple[str, list[ChatMessage], list[ToolSpec]]] = []

    async def complete(self, *, system, messages, tools):
        self.seen.append((system, list(messages), list(tools)))
        return LLMReply(text=self._answer)


class FakeTools:
    def specs(self):
        return []

    def owns(self, name):
        return False

    async def call(self, name, arguments):
        return ""


class OpenSettings:
    """對話對所有人開放，權限不是這支測試的題目。"""

    def is_admin(self, user_id):
        return True

    def can_approve_patch(self, user_id):
        return False


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "bot.db")
    yield db
    await db.close()


def agent(conn, llm):
    return ChatAgent(conn=conn, llm=llm, tools=FakeTools())


def texts(llm, turn=-1):
    """抽出某一輪送給 LLM 的 (role, content) 清單。"""
    return [(m.role, m.content) for m in llm.seen[turn][1]]


class TestHistoryCarriesName:
    async def test_user_line_is_prefixed_with_name(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "我叫小明", speaker="小明", speaker_id=MING)
        assert ("user", "小明：我叫小明") in texts(llm)

    async def test_assistant_line_is_not_prefixed(self, conn):
        llm = FakeLLM(answer="你好小明")
        bot = agent(conn, llm)
        await bot.handle(CHAT, "嗨", speaker="小明", speaker_id=MING)
        await bot.handle(CHAT, "還在嗎", speaker="小明", speaker_id=MING)
        assert ("assistant", "你好小明") in texts(llm)

    async def test_name_appears_in_every_later_turn(self, conn):
        llm = FakeLLM()
        bot = agent(conn, llm)
        await bot.handle(CHAT, "第一句", speaker="小明", speaker_id=MING)
        await bot.handle(CHAT, "第二句", speaker="小明", speaker_id=MING)
        assert ("user", "小明：第一句") in texts(llm)


class TestTwoPeople:
    async def test_each_line_keeps_its_own_speaker(self, conn):
        llm = FakeLLM()
        bot = agent(conn, llm)
        await bot.handle(CHAT, "我叫小明", speaker="小明", speaker_id=MING)
        await bot.handle(CHAT, "我是誰", speaker="小美", speaker_id=MEI)
        seen = texts(llm)
        assert ("user", "小明：我叫小明") in seen
        assert ("user", "小美：我是誰") in seen

    async def test_second_person_is_never_called_the_first(self, conn):
        llm = FakeLLM()
        bot = agent(conn, llm)
        await bot.handle(CHAT, "我叫小明", speaker="小明", speaker_id=MING)
        await bot.handle(CHAT, "我是誰", speaker="小美", speaker_id=MEI)
        assert ("user", "小明：我是誰") not in texts(llm)

    async def test_same_words_from_two_people_differ(self, conn):
        llm = FakeLLM()
        bot = agent(conn, llm)
        await bot.handle(CHAT, "在嗎", speaker="小明", speaker_id=MING)
        await bot.handle(CHAT, "在嗎", speaker="小美", speaker_id=MEI)
        lines = [c for r, c in texts(llm) if r == "user"]
        assert len(set(lines)) == 2


class TestNoName:
    async def test_without_speaker_content_is_untouched(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "你好")
        assert ("user", "你好") in texts(llm)

    async def test_blank_speaker_adds_no_colon(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "你好", speaker="   ", speaker_id=None)
        assert ("user", "你好") in texts(llm)


class TestPayloadStored:
    async def test_name_and_id_land_in_payload(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", speaker="小明", speaker_id=MING)
        rows = await get_history(conn, CHAT, limit=10)
        said = next(r for r in rows if r.role == "user")
        assert said.payload == {"name": "小明", "user_id": MING}

    async def test_assistant_payload_stays_empty(self, conn):
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", speaker="小明", speaker_id=MING)
        rows = await get_history(conn, CHAT, limit=10)
        said = next(r for r in rows if r.role == "assistant")
        assert said.payload is None

    async def test_stored_content_has_no_prefix(self, conn):
        """資料庫存原話，名字只在送給 LLM 時才冠上，重跑才不會疊成「小明：小明：…」。"""
        llm = FakeLLM()
        await agent(conn, llm).handle(CHAT, "嗨", speaker="小明", speaker_id=MING)
        rows = await get_history(conn, CHAT, limit=10)
        said = next(r for r in rows if r.role == "user")
        assert said.content == "嗨"


class TestServiceWiring:
    async def test_chat_forwards_name_to_agent(self):
        from tgbot.bot.service import BotService

        seen: dict = {}

        class SpyAgent:
            last_usage = None

            async def handle(self, chat_id, text, **kw):
                seen.update(kw)
                return "好"

        svc = BotService(
            settings=OpenSettings(),
            conn=None,
            agent=SpyAgent(),
            mcp=None,
            author=None,
            applier=None,
        )
        await svc.chat(CHAT, MING, "嗨", "小明")
        assert seen.get("speaker") == "小明"

    async def test_chat_forwards_name_to_memory(self):
        from tgbot.bot.service import BotService

        seen: dict = {}

        class SpyMemory:
            async def context_for(self, **kw):
                seen.update(kw)
                return ""

        class QuietAgent:
            last_usage = None

            async def handle(self, chat_id, text, **kw):
                return "好"

        svc = BotService(
            settings=OpenSettings(),
            conn=None,
            agent=QuietAgent(),
            mcp=None,
            author=None,
            applier=None,
            memory=SpyMemory(),
        )
        await svc.chat(CHAT, MING, "嗨", "小明")
        assert seen.get("name") == "小明"
