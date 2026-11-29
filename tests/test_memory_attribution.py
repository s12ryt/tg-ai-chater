"""AC-29：記憶層歸屬——側寫看得到上下文、跨群標來源、機器人回覆進記錄、四段有導讀。

- TestPersonContext  L58   29-A 側寫素材分「他自己的話」與「群內背景」
- TestPersonWiring   L117  29-A MemoryKeeper 真的餵兩組素材進去
- TestGlobalSource   L149  29-B 跨群側寫每條標來源群
- TestProfileSwitch  L192  29-C observe(profile=False) 只推氛圍不做個人側寫
- TestGuide          L258  29-D 導讀內容、位置與預算互動（輔助 guided L242）
"""

from __future__ import annotations

import pytest

from tgbot.core.memory import MemoryKeeper
from tgbot.core.profile import PERSON_SYSTEM, VIBE_SYSTEM, refresh_global, refresh_person
from tgbot.core.speaker import TO
from tgbot.db.conn import open_db
from tgbot.db.impressions import get_impression, upsert_impression
from tgbot.db.models import ObservationRow, Scope
from tgbot.db.observations import recent_observations

CHAT = -100
OTHER = -200
ALICE = 11
BOB = 22
BOT = 0


class FakeLLM:
    def __init__(self, text: str = "愛麗絲喜歡聊貓"):
        self.text = text
        self.seen: list[tuple[str, str]] = []

    async def complete(self, *, system, messages, tools=()):
        self.seen.append((system, messages[-1].content if messages else ""))
        return type("R", (), {"text": self.text})()

    @property
    def body(self) -> str:
        return self.seen[-1][1]


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "attr.db")
    yield db
    await db.close()


def row(oid: int, user: int, name: str, content: str) -> ObservationRow:
    return ObservationRow(oid, CHAT, user, name, content, 0)


MINE = (row(1, ALICE, "愛麗絲", "對啊我也這麼覺得"),)
AROUND = (row(1, BOB, "鮑伯", "我覺得貓比狗好"), row(2, ALICE, "愛麗絲", "對啊我也這麼覺得"))


class TestPersonContext:
    """29-A：refresh_person 的 body 要分得出哪句是本人、哪句只是背景。"""

    async def test_body_separates_person_from_background(self, conn):
        llm = FakeLLM()
        await refresh_person(
            conn, llm, chat_id=CHAT, user_id=ALICE, name="愛麗絲",
            rows=MINE, around=AROUND, old=None, cursor_id=2, pending=3,
        )
        body = llm.body
        assert "愛麗絲" in body
        assert body.index("對啊我也這麼覺得") < body.index("我覺得貓比狗好")

    async def test_background_is_marked_as_context_only(self, conn):
        llm = FakeLLM()
        await refresh_person(
            conn, llm, chat_id=CHAT, user_id=ALICE, name="愛麗絲",
            rows=MINE, around=AROUND, old=None, cursor_id=2, pending=3,
        )
        assert "背景" in llm.body
        assert "不要寫進側寫" in llm.body

    async def test_background_carries_other_speakers(self, conn):
        llm = FakeLLM()
        await refresh_person(
            conn, llm, chat_id=CHAT, user_id=ALICE, name="愛麗絲",
            rows=MINE, around=AROUND, old=None, cursor_id=2, pending=3,
        )
        assert "鮑伯" in llm.body

    async def test_empty_around_has_no_background_section(self, conn):
        llm = FakeLLM()
        await refresh_person(
            conn, llm, chat_id=CHAT, user_id=ALICE, name="愛麗絲",
            rows=MINE, around=(), old=None, cursor_id=1, pending=3,
        )
        assert "背景" not in llm.body

    async def test_around_is_optional(self, conn):
        llm = FakeLLM()
        assert await refresh_person(
            conn, llm, chat_id=CHAT, user_id=ALICE, name="愛麗絲",
            rows=MINE, old=None, cursor_id=1, pending=3,
        )

    async def test_system_forbids_borrowing_other_views(self):
        assert "別人的觀點" in PERSON_SYSTEM

    async def test_around_does_not_change_cursor(self, conn):
        llm = FakeLLM()
        await refresh_person(
            conn, llm, chat_id=CHAT, user_id=ALICE, name="愛麗絲",
            rows=MINE, around=AROUND, old=None, cursor_id=7, pending=3,
        )
        saved = await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)
        assert saved.cursor_id == 7
        assert saved.observed == 3


class TestPersonWiring:
    """29-A：MemoryKeeper 觸發側寫時，兩組素材都要送到。"""

    async def test_keeper_sends_mine_and_around(self, conn, monkeypatch):
        seen: dict[str, tuple] = {}

        async def spy(_conn, _llm, **kw):
            seen.update(rows=kw["rows"], around=kw["around"])
            return True

        monkeypatch.setattr("tgbot.core.memory.refresh_person", spy)
        mem = MemoryKeeper(conn=conn, llm=FakeLLM(), person_threshold=2, vibe_threshold=99)
        await mem.observe(chat_id=CHAT, user_id=BOB, name="鮑伯", text="我覺得貓比狗好")
        await mem.observe(chat_id=CHAT, user_id=ALICE, name="愛麗絲", text="第一句")
        await mem.observe(chat_id=CHAT, user_id=ALICE, name="愛麗絲", text="對啊我也這麼覺得")
        assert {r.user_id for r in seen["rows"]} == {ALICE}
        assert BOB in {r.user_id for r in seen["around"]}

    async def test_around_keeps_chat_scope(self, conn, monkeypatch):
        seen: dict[str, tuple] = {}

        async def spy(_conn, _llm, **kw):
            seen.update(around=kw["around"])
            return True

        monkeypatch.setattr("tgbot.core.memory.refresh_person", spy)
        mem = MemoryKeeper(conn=conn, llm=FakeLLM(), person_threshold=1, vibe_threshold=99)
        await mem.observe(chat_id=OTHER, user_id=BOB, name="鮑伯", text="別群的話")
        await mem.observe(chat_id=CHAT, user_id=ALICE, name="愛麗絲", text="本群的話")
        assert all(r.chat_id == CHAT for r in seen["around"])


class TestGlobalSource:
    """29-B：跨群側寫要看得出每條來自哪個群。"""

    async def test_each_line_marks_its_chat(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="愛聊貓"
        )
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=OTHER, subject_id=ALICE, summary="愛聊股票"
        )
        await refresh_global(conn, subject_id=ALICE, name="愛麗絲", limit=5, budget=1200)
        saved = await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE)
        assert f"群 {CHAT}" in saved.summary
        assert f"群 {OTHER}" in saved.summary

    async def test_single_chat_is_also_marked(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="愛聊貓"
        )
        await refresh_global(conn, subject_id=ALICE, name="愛麗絲", limit=5, budget=1200)
        saved = await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE)
        assert saved.summary.startswith(f"- 群 {CHAT}")

    async def test_budget_still_truncates(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="貓" * 200
        )
        await refresh_global(conn, subject_id=ALICE, name="愛麗絲", limit=5, budget=40)
        saved = await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE)
        assert len(saved.summary) == 40

    async def test_observed_is_still_summed(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="a", observed=4
        )
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=OTHER, subject_id=ALICE, summary="b", observed=6
        )
        await refresh_global(conn, subject_id=ALICE, name="愛麗絲", limit=5, budget=1200)
        saved = await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE)
        assert saved.observed == 10


class TestProfileSwitch:
    """29-C：機器人的話要進旁觀記錄，但不替機器人做個人側寫。"""

    async def test_reply_target_mark_is_shared(self):
        assert TO.format(name="愛麗絲") == "（回愛麗絲）"

    async def test_profile_false_skips_person(self, conn):
        llm = FakeLLM()
        mem = MemoryKeeper(conn=conn, llm=llm, person_threshold=1, vibe_threshold=99)
        await mem.observe(
            chat_id=CHAT, user_id=BOT, name="機器人（回愛麗絲）", text="貓很可愛", profile=False
        )
        assert llm.seen == []
        assert await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=BOT) is None

    async def test_profile_false_still_feeds_vibe(self, conn):
        llm = FakeLLM()
        mem = MemoryKeeper(conn=conn, llm=llm, person_threshold=99, vibe_threshold=2)
        await mem.observe(chat_id=CHAT, user_id=ALICE, name="愛麗絲", text="貓好可愛")
        await mem.observe(chat_id=CHAT, user_id=BOT, name="機器人（回愛麗絲）", text="是啊", profile=False)
        assert [s for s, _ in llm.seen] == [VIBE_SYSTEM]

    async def test_bot_words_are_stored(self, conn):
        mem = MemoryKeeper(conn=conn, llm=FakeLLM(), person_threshold=99, vibe_threshold=99)
        await mem.observe(
            chat_id=CHAT, user_id=BOT, name="機器人（回愛麗絲）", text="貓很可愛", profile=False
        )
        rows = await recent_observations(conn, CHAT, user_id=BOT)
        assert [(r.name, r.content) for r in rows] == [("機器人（回愛麗絲）", "貓很可愛")]

    async def test_default_still_profiles(self, conn):
        llm = FakeLLM()
        mem = MemoryKeeper(conn=conn, llm=llm, person_threshold=1, vibe_threshold=99)
        await mem.observe(chat_id=CHAT, user_id=ALICE, name="愛麗絲", text="貓好可愛")
        assert [s for s, _ in llm.seen] == [PERSON_SYSTEM]

    async def test_bot_rows_do_not_pollute_person_profile(self, conn, monkeypatch):
        seen: dict[str, tuple] = {}

        async def spy(_conn, _llm, **kw):
            seen.update(rows=kw["rows"])
            return True

        monkeypatch.setattr("tgbot.core.memory.refresh_person", spy)
        mem = MemoryKeeper(conn=conn, llm=FakeLLM(), person_threshold=1, vibe_threshold=99)
        await mem.observe(chat_id=CHAT, user_id=BOT, name="機器人（回愛麗絲）", text="是啊", profile=False)
        await mem.observe(chat_id=CHAT, user_id=ALICE, name="愛麗絲", text="貓好可愛")
        assert {r.user_id for r in seen["rows"]} == {ALICE}


def guided(monkeypatch, *, bodies, budget=1200, obs=()):
    """做一個不碰 DB 的 keeper，四塊素材由參數供給。"""
    mem = MemoryKeeper(conn=None, llm=None, budget=budget)
    order = iter(bodies)

    async def rows(*_a, **_k):
        return tuple(obs)

    async def summary(self, *_a, **_k):
        return next(order, "")

    monkeypatch.setattr("tgbot.core.memory.recent_observations", rows)
    monkeypatch.setattr(MemoryKeeper, "_summary", summary)
    return mem


class TestGuide:
    """29-D：記憶最前面要有導讀，但記憶內容優先。"""

    async def test_guide_comes_first(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["很吵", "", "", ""])
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        assert text.startswith("#")
        assert text.index("整個群") < text.index("# 這個群的氛圍")

    async def test_guide_names_the_person(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["很吵", "", "", ""])
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        assert text.index("愛麗絲") < text.index("# 這個群的氛圍")

    async def test_guide_falls_back_to_anon(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["很吵", "", "", ""])
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE)
        assert "這位使用者" in text.split("# 這個群的氛圍")[0]

    async def test_guide_explains_own_words(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["很吵", "", "", ""])
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        head = text.split("# 這個群的氛圍")[0]
        assert "原話" in head

    async def test_no_memory_means_no_guide(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["", "", "", ""])
        assert await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲") == ""

    async def test_guide_counts_into_chars(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["很吵", "愛講話", "", ""])
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        assert mem.last_recall.chars == len(text)

    async def test_guide_is_not_a_block(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["很吵", "愛講話", "", ""])
        await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        assert mem.last_recall.blocks == ("氛圍", "本群側寫")

    async def test_tight_budget_keeps_memory_drops_guide(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["x" * 100, "", "", ""], budget=120)
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        assert text.startswith("# 這個群的氛圍")
        assert mem.last_recall.blocks == ("氛圍",)

    async def test_dropping_guide_is_not_clipped(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["x" * 100, "", "", ""], budget=120)
        await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        assert mem.last_recall.clipped is False

    async def test_guide_never_eats_memory(self, monkeypatch):
        mem = guided(monkeypatch, bodies=["x" * 100, "", "", ""], budget=120)
        text = await mem.context_for(chat_id=CHAT, user_id=ALICE, name="愛麗絲")
        assert "x" * 100 in text
