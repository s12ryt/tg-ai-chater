"""AC-25.7 / 25.8 / 25.9：記憶累積路徑的 log。

- keeper()      L..  不碰 DB 也不碰 LLM 的 keeper，門檻設 3 / 5
- TestNoted     L..  誰在哪個群被記下走 INFO；差幾則走 DEBUG
- TestRefreshed L..  側寫刷新要印累積則數、游標與耗時
- TestFailure   L..  刷新出錯留 warning，且不影響旁觀寫入
"""

import logging

import pytest

from tgbot.core.memory import MemoryKeeper

pytestmark = pytest.mark.asyncio


def keeper(monkeypatch, calls, *, person=1, vibe=1, result=True, error=None):
    """不碰 DB 也不碰 LLM 的 keeper；門檻設 3 / 5 方便看出差幾則。"""
    mem = MemoryKeeper(conn=None, llm=None, person_threshold=3, vibe_threshold=5)

    async def count(_conn, _chat, *, user_id=None, after=0):
        return person if user_id is not None else vibe

    async def refresh_person(*_a, **_k):
        calls.append("person")
        if error is not None:
            raise error
        return result

    async def refresh_vibe(*_a, **_k):
        calls.append("vibe")
        return result

    async def refresh_global(*_a, **_k):
        calls.append("global")

    async def nothing(*_a, **_k):
        return None

    async def rows(*_a, **_k):
        return ()

    async def latest(*_a, **_k):
        return 99

    stubs = (
        ("add_observation", nothing),
        ("get_impression", nothing),
        ("pending_count", count),
        ("recent_observations", rows),
        ("latest_observation_id", latest),
        ("refresh_person", refresh_person),
        ("refresh_vibe", refresh_vibe),
        ("refresh_global", refresh_global),
    )
    for name, fn in stubs:
        monkeypatch.setattr(f"tgbot.core.memory.{name}", fn)
    return mem


async def note(mem):
    return await mem.observe(chat_id=1, user_id=2, name="小明", text="嗨")


class TestNoted:
    async def test_who_and_where_is_logged_at_info(self, monkeypatch, caplog):
        mem = keeper(monkeypatch, [])
        with caplog.at_level(logging.INFO, logger="tgbot"):
            assert await note(mem) is False
        assert "旁觀 chat=1 user=2 小明 記下一則" in caplog.text
        assert "還差" not in caplog.text

    async def test_gap_is_debug_only(self, monkeypatch, caplog):
        mem = keeper(monkeypatch, [])
        with caplog.at_level(logging.DEBUG, logger="tgbot"):
            await note(mem)
        assert "本群側寫 1/3 則，還差 2 則" in caplog.text
        assert "群氛圍 1/5 則，還差 4 則" in caplog.text


class TestRefreshed:
    async def test_person_refresh_logs_counts_cursor_and_time(self, monkeypatch, caplog):
        calls = []
        mem = keeper(monkeypatch, calls, person=3)
        with caplog.at_level(logging.INFO, logger="tgbot"):
            assert await note(mem) is True
        assert "本群側寫已刷新" in caplog.text
        assert "累積 3 則" in caplog.text
        assert "游標 0 → 99" in caplog.text
        assert "耗時" in caplog.text
        assert "global" in calls

    async def test_vibe_refresh_is_logged(self, monkeypatch, caplog):
        mem = keeper(monkeypatch, [], vibe=5)
        with caplog.at_level(logging.INFO, logger="tgbot"):
            assert await note(mem) is True
        assert "群氛圍已刷新" in caplog.text
        assert "累積 5 則" in caplog.text

    async def test_unchanged_profile_is_logged(self, monkeypatch, caplog):
        calls = []
        mem = keeper(monkeypatch, calls, person=3, result=False)
        with caplog.at_level(logging.INFO, logger="tgbot"):
            assert await note(mem) is False
        assert "本群側寫這次沒更新" in caplog.text
        assert "global" not in calls


class TestFailure:
    async def test_error_warns_and_keeps_observation(self, monkeypatch, caplog):
        mem = keeper(monkeypatch, [], person=3, error=RuntimeError("llm down"))
        with caplog.at_level(logging.INFO, logger="tgbot"):
            assert await note(mem) is False
        assert "WARNING" in caplog.text
        assert "chat=1 user=2" in caplog.text
        assert "llm down" in caplog.text
