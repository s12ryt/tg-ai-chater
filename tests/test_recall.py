"""AC-25.2 / 25.3：記憶載入明細要能被讀出來，才知道這個人有沒有舊記憶。

- TestNothing  一塊都沒有時 last_recall 為空
- TestBlocks   載到哪幾塊就列哪幾塊
- TestClipped  超出預算時標記裁切，沒超過不標
- TestChars    字數等於組出的文字長度
"""

import pytest

from tgbot.core.memory import MemoryKeeper
from tgbot.db.models import ObservationRow

pytestmark = pytest.mark.asyncio


def keeper(monkeypatch, *, bodies, budget=1200, obs=()):
    """做一個不碰 DB 的 keeper，三塊摘要由 bodies 供給、最近發言由 obs 供給。"""
    mem = MemoryKeeper(conn=None, llm=None, budget=budget)
    order = iter(bodies)

    async def rows(*_a, **_k):
        return tuple(ObservationRow(*o) for o in obs)

    async def summary(self, *_a, **_k):
        return next(order, "")

    monkeypatch.setattr("tgbot.core.memory.recent_observations", rows)
    monkeypatch.setattr(MemoryKeeper, "_summary", summary)
    return mem


class TestNothing:
    async def test_all_empty(self, monkeypatch):
        mem = keeper(monkeypatch, bodies=["", "", "", ""])
        assert await mem.context_for(chat_id=1, user_id=2) == ""
        assert mem.last_recall.blocks == ()
        assert mem.last_recall.chars == 0

    async def test_fresh_keeper_starts_empty(self):
        mem = MemoryKeeper(conn=None, llm=None)
        assert mem.last_recall.blocks == ()
        assert mem.last_recall.clipped is False


class TestBlocks:
    async def test_lists_loaded_blocks_in_order(self, monkeypatch):
        mem = keeper(monkeypatch, bodies=["很吵", "愛講話", "", ""])
        await mem.context_for(chat_id=1, user_id=2)
        assert mem.last_recall.blocks == ("氛圍", "本群側寫")

    async def test_skips_empty_middle(self, monkeypatch):
        mem = keeper(monkeypatch, bodies=["", "", "老玩家", ""])
        await mem.context_for(chat_id=1, user_id=2)
        assert mem.last_recall.blocks == ("跨群側寫",)

    async def test_all_four(self, monkeypatch):
        mem = keeper(
            monkeypatch, bodies=["a", "b", "c"], obs=[(7, 1, 2, "小明", "嗨", 0)]
        )
        await mem.context_for(chat_id=1, user_id=2)
        assert mem.last_recall.blocks == ("氛圍", "本群側寫", "跨群側寫", "最近發言")


class TestClipped:
    async def test_over_budget_is_clipped(self, monkeypatch):
        mem = keeper(monkeypatch, bodies=["x" * 100, "y" * 100, "", ""], budget=120)
        await mem.context_for(chat_id=1, user_id=2)
        assert mem.last_recall.clipped is True
        assert mem.last_recall.blocks == ("氛圍",)

    async def test_first_block_truncated(self, monkeypatch):
        mem = keeper(monkeypatch, bodies=["x" * 500, "", "", ""], budget=50)
        await mem.context_for(chat_id=1, user_id=2)
        assert mem.last_recall.clipped is True
        assert mem.last_recall.chars == 50


class TestChars:
    async def test_chars_matches_output_length(self, monkeypatch):
        mem = keeper(monkeypatch, bodies=["x" * 10, "y" * 10, "", ""], budget=1200)
        text = await mem.context_for(chat_id=1, user_id=2)
        assert mem.last_recall.chars == len(text)
        assert mem.last_recall.clipped is False
