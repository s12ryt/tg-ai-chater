"""AC-29C.8 ~ 29C.10：機器人自己的回覆也進群組旁觀記錄。

- 假元件與建構       : L25   settings / FakeAgent L45 / FakeMemory L56 / build L80
- TestObserveSwitch  : L92   service.observe 的 profile 怎麼往下傳
- TestBotVoice       : L122  chat() 把自己的回覆記成「機器人（回某人）」
"""

from __future__ import annotations

import pytest

from tgbot.bot.service import BotService
from tgbot.config import Settings
from tgbot.core.speaker import TO
from tgbot.core.usage import Usage
from tgbot.db.conn import open_db

GROUP = -100
USER = 11
ALICE = "愛麗絲"
BOT_ID = 0
BOT_NAME = "機器人"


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
    def __init__(self, reply: str = "回覆", usage: Usage | None = None):
        self.reply = reply
        self.last_usage = usage
        self.seen: list[tuple[int, str, str]] = []

    async def handle(self, chat_id, text, *, context="", **kw):
        self.seen.append((chat_id, text, context))
        return self.reply


class FakeMemory:
    def __init__(self, *, boom: bool = False):
        self.boom = boom
        self.observed: list[dict] = []
        self.asked: list[dict] = []

    async def observe(self, **kw):
        if self.boom:
            raise RuntimeError("db down")
        self.observed.append(kw)
        return True

    async def context_for(self, **kw):
        self.asked.append(kw)
        return "記憶內容"


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "bot.db")
    yield db
    await db.close()


def build(conn, tmp_path, *, memory=None, agent=None) -> BotService:
    return BotService(
        settings=settings(tmp_path),
        conn=conn,
        agent=agent or FakeAgent(),
        mcp=None,
        author=None,
        applier=None,
        memory=memory,
    )


class TestObserveSwitch:
    async def test_default_keeps_the_old_four_keys(self, conn, tmp_path):
        mem = FakeMemory()
        svc = build(conn, tmp_path, memory=mem)
        assert await svc.observe(GROUP, USER, ALICE, "今天好熱") is True
        assert mem.observed == [
            {"chat_id": GROUP, "user_id": USER, "name": ALICE, "text": "今天好熱"}
        ]

    async def test_profile_false_is_forwarded(self, conn, tmp_path):
        mem = FakeMemory()
        svc = build(conn, tmp_path, memory=mem)
        await svc.observe(GROUP, BOT_ID, BOT_NAME, "回覆", profile=False)
        assert mem.observed[0]["profile"] is False

    async def test_profile_true_stays_unspoken(self, conn, tmp_path):
        mem = FakeMemory()
        svc = build(conn, tmp_path, memory=mem)
        await svc.observe(GROUP, USER, ALICE, "今天好熱", profile=True)
        assert "profile" not in mem.observed[0]

    async def test_without_memory_is_noop(self, conn, tmp_path):
        svc = build(conn, tmp_path)
        assert await svc.observe(GROUP, BOT_ID, BOT_NAME, "回覆", profile=False) is False

    async def test_failure_is_swallowed(self, conn, tmp_path):
        svc = build(conn, tmp_path, memory=FakeMemory(boom=True))
        assert await svc.observe(GROUP, BOT_ID, BOT_NAME, "回覆", profile=False) is False


class TestBotVoice:
    async def test_reply_is_remembered_once(self, conn, tmp_path):
        mem = FakeMemory()
        svc = build(conn, tmp_path, memory=mem)
        await svc.chat(GROUP, USER, "嗨", ALICE)
        assert len(mem.observed) == 1

    async def test_remembered_under_the_bot_id(self, conn, tmp_path):
        mem = FakeMemory()
        await build(conn, tmp_path, memory=mem).chat(GROUP, USER, "嗨", ALICE)
        assert mem.observed[0]["user_id"] == BOT_ID

    async def test_name_says_who_it_answered(self, conn, tmp_path):
        mem = FakeMemory()
        await build(conn, tmp_path, memory=mem).chat(GROUP, USER, "嗨", ALICE)
        assert mem.observed[0]["name"] == f"{BOT_NAME}{TO.format(name=ALICE)}"

    async def test_plain_name_without_a_speaker(self, conn, tmp_path):
        mem = FakeMemory()
        await build(conn, tmp_path, memory=mem).chat(GROUP, USER, "嗨")
        assert mem.observed[0]["name"] == BOT_NAME

    async def test_speaker_name_is_stripped(self, conn, tmp_path):
        mem = FakeMemory()
        await build(conn, tmp_path, memory=mem).chat(GROUP, USER, "嗨", f"  {ALICE}  ")
        assert mem.observed[0]["name"] == f"{BOT_NAME}（回{ALICE}）"

    async def test_text_is_the_bare_reply(self, conn, tmp_path):
        mem = FakeMemory()
        agent = FakeAgent(usage=Usage(100, 10, 1.0))
        reply = await build(conn, tmp_path, memory=mem, agent=agent).chat(GROUP, USER, "嗨", ALICE)
        assert len(reply) > len("回覆")
        assert mem.observed[0]["text"] == "回覆"

    async def test_bot_gets_no_person_profile(self, conn, tmp_path):
        mem = FakeMemory()
        await build(conn, tmp_path, memory=mem).chat(GROUP, USER, "嗨", ALICE)
        assert mem.observed[0]["profile"] is False

    async def test_user_memory_is_still_asked_for(self, conn, tmp_path):
        mem = FakeMemory()
        await build(conn, tmp_path, memory=mem).chat(GROUP, USER, "嗨", ALICE)
        assert mem.asked == [{"chat_id": GROUP, "user_id": USER, "name": ALICE}]

    async def test_chat_survives_a_broken_memory(self, conn, tmp_path):
        svc = build(conn, tmp_path, memory=FakeMemory(boom=True))
        assert await svc.chat(GROUP, USER, "嗨", ALICE) == "回覆"

    async def test_chat_without_memory_still_answers(self, conn, tmp_path):
        assert await build(conn, tmp_path).chat(GROUP, USER, "嗨", ALICE) == "回覆"
