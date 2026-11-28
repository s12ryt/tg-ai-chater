"""AC-16：印象管線（觀察 → 側寫 → 氛圍 → 注入）。"""

from __future__ import annotations

import pytest

from collections import Counter

from tgbot.core.memory import MemoryKeeper
from tgbot.core.profile import PERSON_SYSTEM, VIBE_SYSTEM
from tgbot.db.conn import open_db
from tgbot.db.impressions import get_impression, upsert_impression
from tgbot.db.models import Scope
from tgbot.db.observations import recent_observations
from tgbot.llm import LLMError, LLMReply

CHAT = -100
OTHER = -200
ALICE = 11
BOB = 22


class FakeLLM:
    def __init__(self, text: str = "喜歡聊貓，說話很短", error: Exception | None = None):
        self.text = text
        self.error = error
        self.seen: list[tuple[str, str]] = []

    async def complete(self, *, system, messages, tools=()):
        if self.error:
            raise self.error
        self.seen.append((system, messages[-1].content if messages else ""))
        return LLMReply(text=self.text)

    @property
    def calls(self) -> int:
        return len(self.seen)


def kinds(llm: FakeLLM) -> dict[str, int]:
    """依 system prompt 分別統計個人側寫與群氛圍的呼叫次數。"""
    return dict(Counter(system for system, _ in llm.seen))


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "mem.db")
    yield db
    await db.close()


def keeper(conn, llm, **kw):
    options = dict(person_threshold=3, vibe_threshold=5, window=10, recent=3, budget=1200)
    options.update(kw)
    return MemoryKeeper(conn=conn, llm=llm, **options)


async def feed(mem, count, *, chat=CHAT, user=ALICE, name="愛麗絲", prefix="說了"):
    out = []
    for i in range(count):
        out.append(await mem.observe(chat_id=chat, user_id=user, name=name, text=f"{prefix}{i}"))
    return out


class TestObserveThreshold:
    async def test_below_threshold_never_calls_llm(self, conn):
        llm = FakeLLM()
        results = await feed(keeper(conn, llm), 2)
        assert llm.calls == 0
        assert results == [False, False]

    async def test_threshold_triggers_single_summary(self, conn):
        llm = FakeLLM()
        results = await feed(keeper(conn, llm), 3)
        assert llm.calls == 1
        assert results[-1] is True
        row = await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)
        assert row.summary == "喜歡聊貓，說話很短"

    async def test_cursor_advances_so_next_messages_do_not_retrigger(self, conn):
        llm = FakeLLM()
        mem = keeper(conn, llm, vibe_threshold=99)
        await feed(mem, 3)
        await feed(mem, 2)
        assert llm.calls == 1

    async def test_second_batch_triggers_again(self, conn):
        llm = FakeLLM()
        mem = keeper(conn, llm, vibe_threshold=99)
        await feed(mem, 6)
        assert llm.calls == 2

    async def test_window_trims_stored_text(self, conn):
        llm = FakeLLM()
        await feed(keeper(conn, llm, window=4, person_threshold=99), 7)
        assert len(await recent_observations(conn, CHAT, user_id=ALICE)) == 4

    async def test_blank_text_is_ignored(self, conn):
        llm = FakeLLM()
        mem = keeper(conn, llm)
        assert await mem.observe(chat_id=CHAT, user_id=ALICE, name="a", text="   ") is False
        assert await recent_observations(conn, CHAT, user_id=ALICE) == []


class TestPersonSummary:
    async def test_existing_summary_is_fed_back(self, conn):
        llm = FakeLLM()
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="之前的印象"
        )
        await feed(keeper(conn, llm), 3)
        assert "之前的印象" in llm.seen[0][1]

    async def test_recent_text_is_fed(self, conn):
        llm = FakeLLM()
        await feed(keeper(conn, llm), 3)
        assert "說了0" in llm.seen[0][1]
        assert "說了2" in llm.seen[0][1]

    async def test_observed_count_accumulates(self, conn):
        llm = FakeLLM()
        mem = keeper(conn, llm, vibe_threshold=99)
        await feed(mem, 6)
        row = await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)
        assert row.observed == 6

    async def test_name_is_recorded(self, conn):
        await feed(keeper(conn, FakeLLM()), 3, name="愛麗絲")
        row = await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)
        assert row.name == "愛麗絲"

    async def test_blank_reply_does_not_write_or_advance(self, conn):
        llm = FakeLLM(text="   ")
        mem = keeper(conn, llm)
        assert (await feed(mem, 3))[-1] is False
        assert await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE) is None
        await feed(mem, 1)
        assert llm.calls == 2

    async def test_llm_error_is_swallowed_and_cursor_stays(self, conn):
        llm = FakeLLM(error=LLMError("boom"))
        mem = keeper(conn, llm)
        assert (await feed(mem, 3))[-1] is False
        assert await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE) is None
        await feed(mem, 1)
        assert len(await recent_observations(conn, CHAT, user_id=ALICE)) == 4

    async def test_unexpected_error_is_swallowed(self, conn):
        mem = keeper(conn, FakeLLM(error=RuntimeError("bad")))
        assert (await feed(mem, 3))[-1] is False


class TestGlobal:
    async def test_global_summary_created_without_extra_llm_call(self, conn):
        llm = FakeLLM()
        await feed(keeper(conn, llm), 3)
        row = await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE)
        assert row is not None
        assert "喜歡聊貓" in row.summary
        assert llm.calls == 1

    async def test_global_merges_multiple_chats(self, conn):
        llm = FakeLLM()
        mem = keeper(conn, llm)
        llm.text = "群A的樣子"
        await feed(mem, 3, chat=CHAT)
        llm.text = "群B的樣子"
        await feed(mem, 3, chat=OTHER)
        row = await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE)
        assert "群A的樣子" in row.summary
        assert "群B的樣子" in row.summary

    async def test_global_respects_budget(self, conn):
        llm = FakeLLM(text="長" * 500)
        await feed(keeper(conn, llm, budget=120), 3)
        row = await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE)
        assert len(row.summary) <= 120


class TestVibe:
    async def test_below_vibe_threshold_no_vibe(self, conn):
        await feed(keeper(conn, FakeLLM(), person_threshold=99), 4)
        assert await get_impression(conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0) is None

    async def test_vibe_created_at_threshold(self, conn):
        llm = FakeLLM(text="技術宅聊天群")
        await feed(keeper(conn, llm, person_threshold=99, vibe_threshold=5), 5)
        row = await get_impression(conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0)
        assert row.summary == "技術宅聊天群"

    async def test_vibe_input_covers_multiple_users(self, conn):
        llm = FakeLLM()
        mem = keeper(conn, llm, person_threshold=99, vibe_threshold=4)
        await feed(mem, 2, user=ALICE, name="愛麗絲")
        await feed(mem, 2, user=BOB, name="鮑伯")
        body = llm.seen[-1][1]
        assert "愛麗絲" in body and "鮑伯" in body

    async def test_vibe_cursor_is_independent(self, conn):
        llm = FakeLLM()
        mem = keeper(conn, llm, person_threshold=3, vibe_threshold=4)
        await feed(mem, 4)
        assert kinds(llm) == {PERSON_SYSTEM: 1, VIBE_SYSTEM: 1}
        await feed(mem, 2)
        assert kinds(llm) == {PERSON_SYSTEM: 2, VIBE_SYSTEM: 1}


class TestContext:
    async def test_no_memory_returns_empty(self, conn):
        mem = keeper(conn, FakeLLM())
        assert await mem.context_for(chat_id=CHAT, user_id=ALICE) == ""

    async def test_blocks_in_fixed_order(self, conn):
        mem = keeper(conn, FakeLLM())
        await upsert_impression(
            conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0, summary="群很吵"
        )
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="本群印象"
        )
        await upsert_impression(
            conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE, summary="全局印象"
        )
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert text.index("群很吵") < text.index("本群印象") < text.index("全局印象")

    async def test_recent_text_block_included(self, conn):
        mem = keeper(conn, FakeLLM(), person_threshold=99)
        await feed(mem, 2)
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert "說了1" in text

    async def test_recent_block_excludes_other_users(self, conn):
        mem = keeper(conn, FakeLLM(), person_threshold=99, vibe_threshold=99)
        await feed(mem, 2, user=BOB, name="鮑伯", prefix="鮑伯說")
        await feed(mem, 1, user=ALICE, prefix="愛麗絲說")
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert "愛麗絲說0" in text
        assert "鮑伯說" not in text

    async def test_recent_limit_applies(self, conn):
        mem = keeper(conn, FakeLLM(), person_threshold=99, recent=2)
        await feed(mem, 5)
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert "說了4" in text and "說了0" not in text

    async def test_budget_drops_later_blocks_first(self, conn):
        mem = keeper(conn, FakeLLM(), budget=40)
        await upsert_impression(
            conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0, summary="群氛圍" * 3
        )
        await upsert_impression(
            conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE, summary="全局印象" * 3
        )
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert "群氛圍" in text
        assert "全局印象" not in text

    async def test_tiny_budget_truncates_first_block(self, conn):
        mem = keeper(conn, FakeLLM(), budget=20)
        await upsert_impression(
            conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0, summary="氛圍" * 50
        )
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert text
        assert len(text) <= 20

    async def test_titles_are_present(self, conn):
        mem = keeper(conn, FakeLLM())
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="x"
        )
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert text.startswith("#")

    async def test_other_chat_memory_is_not_used_as_chat_block(self, conn):
        mem = keeper(conn, FakeLLM())
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=OTHER, subject_id=ALICE, summary="別群印象"
        )
        assert await mem.context_for(chat_id=CHAT, user_id=ALICE) == ""
