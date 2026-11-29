"""AC-17.3 ~ 17.10：群組只在被叫到時回覆，其餘累積印象。"""

from __future__ import annotations

import pytest

from tgbot.bot.app import build_router
from tgbot.bot.service import BotService
from tgbot.bot.usage import CALLED_WITHOUT_TEXT
from tgbot.config import Settings
from tgbot.db.conn import open_db
from tgbot.db.history import get_history
from tgbot.db.observations import recent_observations

BOT_ID = 777
BOT_NAME = "MyChatBot"
GROUP = -100
USER = 11


def settings(tmp_path) -> Settings:
    return Settings(
        tg_token="t",
        admin_ids=frozenset({USER}),
        patch_approver_ids=frozenset({USER}),
        llm_provider="openai",
        llm_model="m",
        llm_api_key="k",
        llm_base_url="https://x",
        llm_timeout=1.0,
        db_path=tmp_path / "bot.db",
        skills_dir=tmp_path / "skills",
        project_root=tmp_path,
        max_history=40,
        max_tool_rounds=4,
        mcp_tool_timeout=5.0,
        skill_inject_budget=6000,
    )


class FakeAgent:
    def __init__(self):
        self.seen: list[tuple[int, str, str]] = []

    async def handle(self, chat_id, text, *, context="", **kw):
        self.seen.append((chat_id, text, context))
        return "回覆"


class FakeMemory:
    def __init__(self, *, context="記憶內容", boom=False):
        self.context = context
        self.boom = boom
        self.observed: list[dict] = []
        self.asked: list[dict] = []

    async def observe(self, **kw):
        if self.boom:
            raise RuntimeError("db down")
        self.observed.append(kw)
        return True

    async def context_for(self, **kw):
        if self.boom:
            raise RuntimeError("db down")
        self.asked.append(kw)
        return self.context


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "bot.db")
    yield db
    await db.close()


def build(conn, tmp_path, memory=None, agent=None):
    return BotService(
        settings=settings(tmp_path),
        conn=conn,
        agent=agent or FakeAgent(),
        mcp=None,
        author=None,
        applier=None,
        memory=memory,
    )


class TestServiceMemory:
    async def test_chat_passes_context(self, conn, tmp_path):
        agent, mem = FakeAgent(), FakeMemory()
        svc = build(conn, tmp_path, memory=mem, agent=agent)
        assert await svc.chat(GROUP, USER, "嗨") == "回覆"
        assert agent.seen[0][2] == "記憶內容"
        assert mem.asked == [{"chat_id": GROUP, "user_id": USER, "name": ""}]

    async def test_chat_without_memory_sends_empty_context(self, conn, tmp_path):
        agent = FakeAgent()
        await build(conn, tmp_path, agent=agent).chat(GROUP, USER, "嗨")
        assert agent.seen[0][2] == ""

    async def test_chat_survives_memory_failure(self, conn, tmp_path):
        agent = FakeAgent()
        svc = build(conn, tmp_path, memory=FakeMemory(boom=True), agent=agent)
        assert await svc.chat(GROUP, USER, "嗨") == "回覆"
        assert agent.seen[0][2] == ""

    async def test_observe_forwards_to_memory(self, conn, tmp_path):
        mem = FakeMemory()
        svc = build(conn, tmp_path, memory=mem)
        assert await svc.observe(GROUP, USER, "愛麗絲", "今天好熱") is True
        assert mem.observed == [
            {"chat_id": GROUP, "user_id": USER, "name": "愛麗絲", "text": "今天好熱"}
        ]

    async def test_observe_without_memory_is_noop(self, conn, tmp_path):
        assert await build(conn, tmp_path).observe(GROUP, USER, "a", "x") is False

    async def test_observe_without_user_is_noop(self, conn, tmp_path):
        mem = FakeMemory()
        assert await build(conn, tmp_path, memory=mem).observe(GROUP, None, "a", "x") is False
        assert mem.observed == []

    async def test_observe_swallows_errors(self, conn, tmp_path):
        svc = build(conn, tmp_path, memory=FakeMemory(boom=True))
        assert await svc.observe(GROUP, USER, "a", "x") is False

    async def test_observe_does_not_touch_history(self, conn, tmp_path):
        from tgbot.core.memory import MemoryKeeper

        class Dummy:
            async def complete(self, **kw):
                raise AssertionError("不該呼叫 LLM")

        mem = MemoryKeeper(conn=conn, llm=Dummy(), person_threshold=99, vibe_threshold=99)
        await build(conn, tmp_path, memory=mem).observe(GROUP, USER, "愛麗絲", "旁觀發言")
        assert await get_history(conn, GROUP) == []
        assert len(await recent_observations(conn, GROUP, user_id=USER)) == 1


class FakeSvc:
    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []
        self.boom = False

    async def chat(self, chat_id, uid, text, name="", **kw):
        self.calls.append(("chat", (chat_id, uid, text)))
        return "聊天回覆"

    async def open_session(self, *args, **kwargs):
        return ""

    async def anchor(self, *args, **kwargs):
        return None

    async def observe(self, chat_id, uid, name, text):
        if self.boom:
            raise RuntimeError("fail")
        self.calls.append(("observe", (chat_id, uid, name, text)))
        return True

    async def mcp_list(self, uid):
        self.calls.append(("mcp_list", (uid,)))
        return "清單"

    def start_text(self):
        return "START"

    def help_text(self):
        return "HELP"

    def kinds(self) -> list[str]:
        return [name for name, _ in self.calls]


class FakeBot:
    async def me(self):
        return type("Me", (), {"id": BOT_ID, "username": BOT_NAME})()

    async def send_chat_action(self, chat_id, action, message_thread_id=None, **kw):
        return True


class Msg:
    def __init__(
        self,
        text="",
        *,
        chat_type="private",
        uid=USER,
        entities=None,
        reply_from=None,
        name="愛麗絲",
    ):
        self.text = text
        self.chat = type("C", (), {"id": GROUP, "type": chat_type})()
        self.from_user = (
            type("U", (), {"id": uid, "full_name": name, "username": "al"})()
            if uid is not None
            else None
        )
        self.entities = entities
        self.reply_to_message = (
            type("M", (), {"from_user": type("U", (), {"id": reply_from})()})()
            if reply_from is not None
            else None
        )
        self.is_topic_message = False
        self.message_thread_id = None
        self.sent: list[str] = []

    async def answer(self, text, reply_markup=None):
        self.sent.append(text)

    async def reply(self, text, reply_markup=None):
        self.sent.append(text)


def ent(text: str, token: str):
    return [
        type(
            "E",
            (),
            {"type": "mention", "offset": text.index(token), "length": len(token), "user": None},
        )()
    ]


def handler(router, name):
    for observer in (router.message, router.callback_query):
        for item in observer.handlers:
            if item.callback.__name__ == name:
                return item.callback
    raise AssertionError(name)


@pytest.fixture
def svc():
    return FakeSvc()


@pytest.fixture
def router(svc):
    return build_router(svc)


class TestAppRouting:
    async def test_private_text_goes_to_chat(self, router, svc):
        msg = Msg("你好")
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.kinds() == ["chat"]
        assert msg.sent == ["聊天回覆"]

    async def test_group_without_mention_only_observes(self, router, svc):
        msg = Msg("今天好熱", chat_type="supergroup")
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.kinds() == ["observe"]
        assert msg.sent == []

    async def test_group_mention_goes_to_chat_with_clean_text(self, router, svc):
        text = f"@{BOT_NAME} 幫我查"
        msg = Msg(text, chat_type="supergroup", entities=ent(text, f"@{BOT_NAME}"))
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.calls == [("chat", (GROUP, USER, "幫我查"))]

    async def test_group_reply_to_bot_goes_to_chat(self, router, svc):
        msg = Msg("再說一點", chat_type="supergroup", reply_from=BOT_ID)
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.kinds() == ["chat"]

    async def test_group_reply_to_other_only_observes(self, router, svc):
        msg = Msg("我也覺得", chat_type="supergroup", reply_from=999)
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.kinds() == ["observe"]

    async def test_mention_without_content_gets_hint(self, router, svc):
        text = f"@{BOT_NAME}"
        msg = Msg(text, chat_type="supergroup", entities=ent(text, text))
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.calls == []
        assert msg.sent == [CALLED_WITHOUT_TEXT]

    async def test_observe_carries_display_name(self, router, svc):
        msg = Msg("閒聊", chat_type="supergroup", name="愛麗絲")
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.calls[0][1] == (GROUP, USER, "愛麗絲", "閒聊")

    async def test_observe_failure_does_not_raise(self, router, svc):
        svc.boom = True
        msg = Msg("閒聊", chat_type="supergroup")
        await handler(router, "on_text")(msg, FakeBot())
        assert msg.sent == []

    async def test_anonymous_group_message_still_observed(self, router, svc):
        msg = Msg("閒聊", chat_type="supergroup", uid=None)
        await handler(router, "on_text")(msg, FakeBot())
        assert svc.calls[0][1][1] is None

    async def test_commands_work_in_group_without_mention(self, router, svc):
        msg = Msg("/mcp list", chat_type="supergroup")
        await handler(router, "on_mcp")(msg, type("C", (), {"args": "list"})(), FakeBot())
        assert svc.kinds() == ["mcp_list"]
        assert msg.sent == ["清單"]
