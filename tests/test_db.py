"""AC-2 資料層驗收測試：schema 幂等、對話歷史、MCP 設定、Skill、補丁狀態機。"""

from __future__ import annotations

import pytest

from tgbot.db.conn import open_db
from tgbot.db.history import add_message, clear_history, get_history
from tgbot.db.models import PatchState
from tgbot.db.patches import (
    PatchStateError,
    create_patch,
    get_patch,
    list_patches,
    record_patch_result,
    set_patch_state,
)
from tgbot.db.schema import init_schema
from tgbot.db.servers import get_server, list_servers, remove_server, upsert_server
from tgbot.db.skills import add_skill, get_skill, list_skills, remove_skill, set_skill_enabled


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "nested" / "bot.db")
    yield db
    await db.close()


# ---------- AC-2.1 schema ----------

async def test_open_db_creates_parent_directory(tmp_path):
    target = tmp_path / "deep" / "dir" / "bot.db"
    db = await open_db(target)
    try:
        assert target.exists()
    finally:
        await db.close()


async def test_init_schema_is_idempotent(conn):
    await init_schema(conn)
    await init_schema(conn)
    cur = await conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    names = {row[0] for row in await cur.fetchall()}
    assert {"messages", "mcp_servers", "skills", "patches"} <= names


# ---------- AC-2.2 對話歷史 ----------

async def test_history_round_trip_in_chronological_order(conn):
    await add_message(conn, 1, "user", "第一句")
    await add_message(conn, 1, "assistant", "第二句")
    rows = await get_history(conn, 1)
    assert [(r.role, r.content) for r in rows] == [
        ("user", "第一句"),
        ("assistant", "第二句"),
    ]


async def test_history_is_isolated_per_chat(conn):
    await add_message(conn, 1, "user", "a")
    await add_message(conn, 2, "user", "b")
    assert [r.content for r in await get_history(conn, 2)] == ["b"]


async def test_history_payload_json_round_trip(conn):
    payload = {"tool_calls": [{"id": "c1", "name": "t", "arguments": {"x": 1}}]}
    await add_message(conn, 1, "assistant", "", payload=payload)
    rows = await get_history(conn, 1)
    assert rows[0].payload == payload


async def test_history_payload_defaults_to_none(conn):
    await add_message(conn, 1, "user", "hi")
    assert (await get_history(conn, 1))[0].payload is None


async def test_get_history_limit_returns_latest_in_ascending_order(conn):
    for i in range(5):
        await add_message(conn, 1, "user", str(i))
    rows = await get_history(conn, 1, limit=2)
    assert [r.content for r in rows] == ["3", "4"]


async def test_add_message_trims_to_max_history(conn):
    for i in range(6):
        await add_message(conn, 1, "user", str(i), max_history=3)
    assert [r.content for r in await get_history(conn, 1)] == ["3", "4", "5"]


async def test_trim_does_not_touch_other_chats(conn):
    for i in range(4):
        await add_message(conn, 2, "user", f"keep{i}", max_history=10)
    for i in range(4):
        await add_message(conn, 1, "user", str(i), max_history=1)
    assert len(await get_history(conn, 2)) == 4


# ---------- AC-2.7 清歷史 ----------

async def test_clear_history_only_affects_target_chat(conn):
    await add_message(conn, 1, "user", "a")
    await add_message(conn, 2, "user", "b")
    removed = await clear_history(conn, 1)
    assert removed == 1
    assert await get_history(conn, 1) == []
    assert len(await get_history(conn, 2)) == 1


# ---------- AC-2.3 MCP 設定 ----------

async def test_upsert_server_then_get(conn):
    await upsert_server(conn, "fs", {"command": "npx", "args": ["-y", "server"]})
    row = await get_server(conn, "fs")
    assert row is not None
    assert row.name == "fs"
    assert row.config["command"] == "npx"


async def test_upsert_server_replaces_existing_by_name(conn):
    await upsert_server(conn, "fs", {"command": "a"})
    await upsert_server(conn, "fs", {"command": "b"})
    rows = await list_servers(conn)
    assert len(rows) == 1
    assert rows[0].config["command"] == "b"


async def test_list_servers_sorted_by_name(conn):
    await upsert_server(conn, "zeta", {"command": "z"})
    await upsert_server(conn, "alpha", {"command": "a"})
    assert [r.name for r in await list_servers(conn)] == ["alpha", "zeta"]


async def test_get_missing_server_returns_none(conn):
    assert await get_server(conn, "nope") is None


async def test_remove_server_reports_whether_it_existed(conn):
    await upsert_server(conn, "fs", {"command": "a"})
    assert await remove_server(conn, "fs") is True
    assert await remove_server(conn, "fs") is False


# ---------- AC-2.4 Skill ----------

async def test_add_skill_is_enabled_by_default(conn):
    await add_skill(conn, "pdf", "處理 PDF", "# body")
    row = await get_skill(conn, "pdf")
    assert row is not None
    assert row.enabled is True
    assert row.description == "處理 PDF"
    assert row.content == "# body"


async def test_add_skill_replaces_same_name(conn):
    await add_skill(conn, "pdf", "舊", "a")
    await add_skill(conn, "pdf", "新", "b")
    rows = await list_skills(conn)
    assert len(rows) == 1
    assert rows[0].description == "新"


async def test_disabled_skill_excluded_when_enabled_only(conn):
    await add_skill(conn, "pdf", "d", "a")
    await add_skill(conn, "sql", "d", "b")
    assert await set_skill_enabled(conn, "pdf", False) is True
    assert [r.name for r in await list_skills(conn, enabled_only=True)] == ["sql"]
    assert len(await list_skills(conn)) == 2


async def test_set_skill_enabled_on_missing_skill_returns_false(conn):
    assert await set_skill_enabled(conn, "ghost", True) is False


async def test_remove_skill_reports_whether_it_existed(conn):
    await add_skill(conn, "pdf", "d", "a")
    assert await remove_skill(conn, "pdf") is True
    assert await remove_skill(conn, "pdf") is False


# ---------- AC-2.5 / AC-2.6 補丁狀態機 ----------

async def test_create_patch_starts_pending(conn):
    pid = await create_patch(conn, chat_id=1, requester_id=7, request="修 bug", diff="--- a\n")
    row = await get_patch(conn, pid)
    assert row is not None
    assert row.state is PatchState.PENDING
    assert row.requester_id == 7
    assert row.diff == "--- a\n"


async def test_get_missing_patch_returns_none(conn):
    assert await get_patch(conn, 999) is None


async def test_pending_can_be_approved(conn):
    pid = await create_patch(conn, 1, 7, "r", "d")
    await set_patch_state(conn, pid, PatchState.APPROVED, actor_id=7)
    row = await get_patch(conn, pid)
    assert row.state is PatchState.APPROVED
    assert row.approver_id == 7


async def test_pending_can_be_rejected(conn):
    pid = await create_patch(conn, 1, 7, "r", "d")
    await set_patch_state(conn, pid, PatchState.REJECTED, actor_id=9)
    assert (await get_patch(conn, pid)).state is PatchState.REJECTED


async def test_pending_cannot_jump_to_applied(conn):
    pid = await create_patch(conn, 1, 7, "r", "d")
    with pytest.raises(PatchStateError) as err:
        await set_patch_state(conn, pid, PatchState.APPLIED)
    assert "pending" in str(err.value).lower()


async def test_approved_to_applied_then_rolled_back(conn):
    pid = await create_patch(conn, 1, 7, "r", "d")
    await set_patch_state(conn, pid, PatchState.APPROVED, actor_id=7)
    await set_patch_state(conn, pid, PatchState.APPLIED)
    await set_patch_state(conn, pid, PatchState.ROLLED_BACK)
    assert (await get_patch(conn, pid)).state is PatchState.ROLLED_BACK


async def test_rejected_is_terminal(conn):
    pid = await create_patch(conn, 1, 7, "r", "d")
    await set_patch_state(conn, pid, PatchState.REJECTED)
    with pytest.raises(PatchStateError):
        await set_patch_state(conn, pid, PatchState.APPROVED)


async def test_set_state_on_missing_patch_raises(conn):
    with pytest.raises(PatchStateError):
        await set_patch_state(conn, 4242, PatchState.APPROVED)


async def test_record_patch_result_persists_snapshot_and_test_output(conn):
    pid = await create_patch(conn, 1, 7, "r", "d")
    await record_patch_result(conn, pid, snapshot_ref="abc123", test_output="2 passed", error=None)
    row = await get_patch(conn, pid)
    assert row.snapshot_ref == "abc123"
    assert row.test_output == "2 passed"
    assert row.error is None


async def test_record_patch_result_keeps_previous_fields_when_omitted(conn):
    pid = await create_patch(conn, 1, 7, "r", "d")
    await record_patch_result(conn, pid, snapshot_ref="abc123")
    await record_patch_result(conn, pid, test_output="fail")
    row = await get_patch(conn, pid)
    assert row.snapshot_ref == "abc123"
    assert row.test_output == "fail"


async def test_list_patches_filters_by_state_newest_first(conn):
    first = await create_patch(conn, 1, 7, "r1", "d")
    second = await create_patch(conn, 1, 7, "r2", "d")
    await set_patch_state(conn, first, PatchState.REJECTED)
    pending = await list_patches(conn, state=PatchState.PENDING)
    assert [p.id for p in pending] == [second]
    assert len(await list_patches(conn)) == 2
