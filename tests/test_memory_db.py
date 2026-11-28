"""AC-15：雙層記憶存儲（observations 原文 + impressions 側寫）。"""

from __future__ import annotations

import pytest

from tgbot.db.conn import open_db
from tgbot.db.impressions import (
    get_impression,
    list_impressions,
    remove_impressions,
    upsert_impression,
)
from tgbot.db.models import Scope
from tgbot.db.observations import (
    add_observation,
    clear_observations,
    latest_observation_id,
    pending_count,
    recent_observations,
)
from tgbot.db.schema import init_schema

CHAT = -100
OTHER_CHAT = -200
ALICE = 11
BOB = 22


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "mem.db")
    yield db
    await db.close()


async def seed(db, chat, user, count, *, window=None):
    ids = []
    for i in range(count):
        ids.append(
            await add_observation(db, chat, user, f"u{user}", f"訊息{i}", window=window)
        )
    return ids


class TestObservations:
    async def test_add_then_read_back(self, conn):
        oid = await add_observation(conn, CHAT, ALICE, "愛麗絲", "今天好熱")
        rows = await recent_observations(conn, CHAT, user_id=ALICE)
        assert oid > 0
        assert len(rows) == 1
        row = rows[0]
        assert (row.chat_id, row.user_id, row.name, row.content) == (
            CHAT,
            ALICE,
            "愛麗絲",
            "今天好熱",
        )
        assert row.created_at

    async def test_rows_are_chronological(self, conn):
        await seed(conn, CHAT, ALICE, 3)
        assert [r.content for r in await recent_observations(conn, CHAT, user_id=ALICE)] == [
            "訊息0",
            "訊息1",
            "訊息2",
        ]

    async def test_per_user_filter(self, conn):
        await seed(conn, CHAT, ALICE, 2)
        await seed(conn, CHAT, BOB, 3)
        assert len(await recent_observations(conn, CHAT, user_id=ALICE)) == 2
        assert len(await recent_observations(conn, CHAT, user_id=BOB)) == 3

    async def test_whole_chat_without_user_filter(self, conn):
        await seed(conn, CHAT, ALICE, 2)
        await seed(conn, CHAT, BOB, 1)
        rows = await recent_observations(conn, CHAT)
        assert len(rows) == 3
        assert [r.id for r in rows] == sorted(r.id for r in rows)

    async def test_other_chat_is_isolated(self, conn):
        await seed(conn, CHAT, ALICE, 2)
        await seed(conn, OTHER_CHAT, ALICE, 1)
        assert len(await recent_observations(conn, CHAT, user_id=ALICE)) == 2
        assert len(await recent_observations(conn, OTHER_CHAT, user_id=ALICE)) == 1

    async def test_window_trims_oldest(self, conn):
        await seed(conn, CHAT, ALICE, 5, window=3)
        rows = await recent_observations(conn, CHAT, user_id=ALICE)
        assert [r.content for r in rows] == ["訊息2", "訊息3", "訊息4"]

    async def test_window_does_not_touch_other_user(self, conn):
        await seed(conn, CHAT, BOB, 4)
        await seed(conn, CHAT, ALICE, 5, window=2)
        assert len(await recent_observations(conn, CHAT, user_id=BOB)) == 4

    async def test_window_does_not_touch_other_chat(self, conn):
        await seed(conn, OTHER_CHAT, ALICE, 4)
        await seed(conn, CHAT, ALICE, 5, window=1)
        assert len(await recent_observations(conn, OTHER_CHAT, user_id=ALICE)) == 4

    async def test_limit_returns_newest_but_ascending(self, conn):
        await seed(conn, CHAT, ALICE, 5)
        rows = await recent_observations(conn, CHAT, user_id=ALICE, limit=2)
        assert [r.content for r in rows] == ["訊息3", "訊息4"]

    async def test_empty_name_allowed(self, conn):
        await add_observation(conn, CHAT, ALICE, "", "匿名")
        assert (await recent_observations(conn, CHAT, user_id=ALICE))[0].name == ""

    async def test_pending_count_counts_all_when_cursor_zero(self, conn):
        await seed(conn, CHAT, ALICE, 3)
        assert await pending_count(conn, CHAT, user_id=ALICE) == 3

    async def test_pending_count_zero_after_cursor_advances(self, conn):
        ids = await seed(conn, CHAT, ALICE, 3)
        assert await pending_count(conn, CHAT, user_id=ALICE, after=ids[-1]) == 0

    async def test_pending_count_partial(self, conn):
        ids = await seed(conn, CHAT, ALICE, 4)
        assert await pending_count(conn, CHAT, user_id=ALICE, after=ids[1]) == 2

    async def test_pending_count_for_whole_chat(self, conn):
        await seed(conn, CHAT, ALICE, 2)
        await seed(conn, CHAT, BOB, 2)
        assert await pending_count(conn, CHAT) == 4

    async def test_latest_id_zero_when_empty(self, conn):
        assert await latest_observation_id(conn, CHAT) == 0
        assert await latest_observation_id(conn, CHAT, user_id=ALICE) == 0

    async def test_latest_id_is_max(self, conn):
        ids = await seed(conn, CHAT, ALICE, 3)
        assert await latest_observation_id(conn, CHAT, user_id=ALICE) == ids[-1]
        assert await latest_observation_id(conn, CHAT) == ids[-1]

    async def test_clear_returns_count_and_scopes_to_chat(self, conn):
        await seed(conn, CHAT, ALICE, 2)
        await seed(conn, OTHER_CHAT, ALICE, 3)
        assert await clear_observations(conn, CHAT) == 2
        assert await recent_observations(conn, CHAT) == []
        assert len(await recent_observations(conn, OTHER_CHAT)) == 3

    async def test_clear_keeps_impressions(self, conn):
        await seed(conn, CHAT, ALICE, 1)
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="愛聊天"
        )
        await clear_observations(conn, CHAT)
        assert await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)


class TestImpressions:
    async def test_upsert_then_get(self, conn):
        await upsert_impression(
            conn,
            scope=Scope.CHAT,
            chat_id=CHAT,
            subject_id=ALICE,
            name="愛麗絲",
            summary="喜歡聊貓",
            observed=7,
            cursor_id=42,
        )
        row = await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)
        assert row is not None
        assert row.scope == Scope.CHAT
        assert (row.chat_id, row.subject_id, row.name) == (CHAT, ALICE, "愛麗絲")
        assert (row.summary, row.observed, row.cursor_id) == ("喜歡聊貓", 7, 42)
        assert row.updated_at

    async def test_upsert_overwrites_same_key(self, conn):
        for summary, observed, cursor in (("舊", 1, 1), ("新", 9, 30)):
            await upsert_impression(
                conn,
                scope=Scope.CHAT,
                chat_id=CHAT,
                subject_id=ALICE,
                summary=summary,
                observed=observed,
                cursor_id=cursor,
            )
        row = await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)
        assert (row.summary, row.observed, row.cursor_id) == ("新", 9, 30)
        assert len(await list_impressions(conn, scope=Scope.CHAT, subject_id=ALICE)) == 1

    async def test_scopes_do_not_overwrite_each_other(self, conn):
        for scope in (Scope.CHAT, Scope.GLOBAL, Scope.VIBE):
            await upsert_impression(
                conn, scope=scope, chat_id=CHAT, subject_id=ALICE, summary=scope.value
            )
        for scope in (Scope.CHAT, Scope.GLOBAL, Scope.VIBE):
            row = await get_impression(conn, scope=scope, chat_id=CHAT, subject_id=ALICE)
            assert row.summary == scope.value

    async def test_same_subject_different_chats(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="工作群"
        )
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=OTHER_CHAT, subject_id=ALICE, summary="朋友群"
        )
        a = await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE)
        b = await get_impression(conn, scope=Scope.CHAT, chat_id=OTHER_CHAT, subject_id=ALICE)
        assert (a.summary, b.summary) == ("工作群", "朋友群")

    async def test_missing_returns_none(self, conn):
        assert await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE) is None

    async def test_list_is_newest_first(self, conn):
        await upsert_impression(
            conn,
            scope=Scope.CHAT,
            chat_id=CHAT,
            subject_id=ALICE,
            summary="舊群",
            updated_at="2026-01-01 00:00:00.000",
        )
        await upsert_impression(
            conn,
            scope=Scope.CHAT,
            chat_id=OTHER_CHAT,
            subject_id=ALICE,
            summary="新群",
            updated_at="2026-02-01 00:00:00.000",
        )
        rows = await list_impressions(conn, scope=Scope.CHAT, subject_id=ALICE)
        assert [r.summary for r in rows] == ["新群", "舊群"]

    async def test_list_filters_scope_and_subject(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="a"
        )
        await upsert_impression(
            conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE, summary="g"
        )
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=BOB, summary="b"
        )
        rows = await list_impressions(conn, scope=Scope.CHAT, subject_id=ALICE)
        assert [r.summary for r in rows] == ["a"]

    async def test_list_respects_limit(self, conn):
        for chat in (-1, -2, -3):
            await upsert_impression(
                conn,
                scope=Scope.CHAT,
                chat_id=chat,
                subject_id=ALICE,
                summary=str(chat),
                updated_at=f"2026-01-0{abs(chat)} 00:00:00.000",
            )
        assert len(await list_impressions(conn, scope=Scope.CHAT, subject_id=ALICE, limit=2)) == 2

    async def test_list_empty_returns_empty_list(self, conn):
        assert await list_impressions(conn, scope=Scope.GLOBAL, subject_id=ALICE) == []

    async def test_vibe_uses_zero_subject(self, conn):
        await upsert_impression(
            conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0, summary="技術宅聊天群"
        )
        row = await get_impression(conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0)
        assert row.summary == "技術宅聊天群"

    async def test_remove_clears_every_scope_of_subject(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE, summary="a"
        )
        await upsert_impression(
            conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE, summary="g"
        )
        assert await remove_impressions(conn, ALICE) == 2
        assert await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=ALICE) is None
        assert await get_impression(conn, scope=Scope.GLOBAL, chat_id=0, subject_id=ALICE) is None

    async def test_remove_keeps_other_subject(self, conn):
        await upsert_impression(
            conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=BOB, summary="b"
        )
        await remove_impressions(conn, ALICE)
        assert await get_impression(conn, scope=Scope.CHAT, chat_id=CHAT, subject_id=BOB)

    async def test_defaults_are_sane(self, conn):
        await upsert_impression(
            conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0, summary="s"
        )
        row = await get_impression(conn, scope=Scope.VIBE, chat_id=CHAT, subject_id=0)
        assert (row.name, row.observed, row.cursor_id) == ("", 0, 0)

    async def test_scope_values_are_strings(self):
        assert {s.value for s in Scope} == {"chat", "global", "vibe"}


class TestSchema:
    async def test_init_schema_is_idempotent_for_new_tables(self, conn):
        await init_schema(conn)
        await init_schema(conn)
        cur = await conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        names = {row[0] for row in await cur.fetchall()}
        assert {"observations", "impressions"} <= names
