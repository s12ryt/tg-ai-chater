"""AC-8.1 ~ AC-8.8：指令處理、權限拒絕、補丁核准按鈕、長訊息分段。"""

import pytest

from tgbot.bot.service import BotService
from tgbot.bot.text import CB_APPROVE, CB_REJECT, chunk, parse_callback
from tgbot.core.auth import Action, PermissionDenied
from tgbot.db.conn import open_db
from tgbot.db.models import PatchState
from tgbot.db.patches import create_patch, get_patch
from tgbot.db.servers import list_servers
from tgbot.db.skills import get_skill, list_skills
from tgbot.config import Settings

OWNER = 1
STRANGER = 2
APPROVER = 3
CHAT = 50

SKILL_MD = "---\nname: git\ndescription: 處理 git rebase\n---\n\n內容\n"


def settings(tmp_path):
    return Settings(
        tg_token="t",
        admin_ids=frozenset({OWNER}),
        patch_approver_ids=frozenset({APPROVER}),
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


class FakeMcp:
    def __init__(self, fail=False):
        self.fail = fail
        self.connected: list[str] = []
        self.removed: list[str] = []

    async def install(self, spec):
        if self.fail:
            raise RuntimeError("連線失敗")
        self.connected.append(spec.name)
        return ("tool_a", "tool_b")

    async def uninstall(self, name):
        self.removed.append(name)
        return True


class FakeAgent:
    def __init__(self, reply="模型回覆"):
        self.reply = reply
        self.seen: list[tuple[int, str]] = []
        self.contexts: list[str] = []

    async def handle(self, chat_id, text, *, context="", **kw):
        self.seen.append((chat_id, text))
        self.contexts.append(context)
        return self.reply


class FakeAuthor:
    def __init__(self, diff="--- a/src/x.py\n+++ b/src/x.py\n@@ -1 +1 @@\n-a\n+b\n", error=None):
        self.diff = diff
        self.error = error
        self.requests: list[str] = []

    async def write(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.diff


class FakeApplier:
    def __init__(self, outcome=None):
        from tgbot.patch.applier import ApplyOutcome

        self.outcome = outcome or ApplyOutcome(
            True, False, ("src/x.py",), "abc123", "2 passed"
        )
        self.applied: list[str] = []

    async def apply(self, diff):
        self.applied.append(diff)
        return self.outcome


@pytest.fixture
async def svc(tmp_path):
    conn = await open_db(tmp_path / "bot.db")
    service = BotService(
        settings=settings(tmp_path),
        conn=conn,
        agent=FakeAgent(),
        mcp=FakeMcp(),
        author=FakeAuthor(),
        applier=FakeApplier(),
    )
    yield service
    await conn.close()


class TestHelp:
    def test_start_text_mentions_features(self, svc):
        text = svc.start_text()
        assert "/mcp" in text and "/skill" in text and "/patch" in text

    def test_help_text_not_empty(self, svc):
        assert svc.help_text().strip() != ""


class TestChat:
    async def test_plain_text_goes_to_agent(self, svc):
        assert await svc.chat(CHAT, STRANGER, "你好") == "模型回覆"
        assert svc._agent.seen == [(CHAT, "你好")]

    async def test_without_memory_context_is_empty(self, svc):
        await svc.chat(CHAT, STRANGER, "你好")
        assert svc._agent.contexts == [""]

    async def test_chat_is_public_for_strangers(self, svc):
        assert await svc.chat(CHAT, STRANGER, "hi")


class TestMcpCommands:
    async def test_non_admin_rejected(self, svc):
        with pytest.raises(PermissionDenied) as info:
            await svc.mcp_add(STRANGER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        assert info.value.action is Action.MANAGE

    async def test_admin_can_install_and_persist(self, svc):
        text = await svc.mcp_add(OWNER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        assert "git" in text
        assert svc._mcp.connected == ["git"]
        assert [r.name for r in await list_servers(svc._conn)] == ["git"]

    async def test_install_lists_discovered_tools(self, svc):
        text = await svc.mcp_add(OWNER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        assert "tool_a" in text

    async def test_natural_language_with_json_accepted(self, svc):
        text = await svc.mcp_add(
            OWNER, '幫我裝 ```json\n{"mcpServers":{"git":{"command":"uvx"}}}\n```'
        )
        assert "git" in text

    async def test_invalid_config_reported_without_persisting(self, svc):
        text = await svc.mcp_add(OWNER, "完全沒有設定")
        assert "JSON" in text
        assert await list_servers(svc._conn) == []

    async def test_connection_failure_not_persisted(self, tmp_path):
        conn = await open_db(tmp_path / "b.db")
        svc = BotService(
            settings=settings(tmp_path),
            conn=conn,
            agent=FakeAgent(),
            mcp=FakeMcp(fail=True),
            author=FakeAuthor(),
            applier=FakeApplier(),
        )
        text = await svc.mcp_add(OWNER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        assert "失敗" in text
        assert await list_servers(conn) == []
        await conn.close()

    async def test_list_empty(self, svc):
        assert "沒有" in await svc.mcp_list(OWNER)

    async def test_list_shows_installed(self, svc):
        await svc.mcp_add(OWNER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        assert "git" in await svc.mcp_list(OWNER)

    async def test_list_requires_admin(self, svc):
        with pytest.raises(PermissionDenied):
            await svc.mcp_list(STRANGER)

    async def test_remove_existing(self, svc):
        await svc.mcp_add(OWNER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        assert "git" in await svc.mcp_remove(OWNER, "git")
        assert await list_servers(svc._conn) == []
        assert svc._mcp.removed == ["git"]

    async def test_remove_missing_reports(self, svc):
        assert "找不到" in await svc.mcp_remove(OWNER, "nope")

    async def test_remove_requires_admin(self, svc):
        with pytest.raises(PermissionDenied):
            await svc.mcp_remove(STRANGER, "git")


class TestSkillCommands:
    async def test_add_from_text_persists(self, svc):
        assert "git" in await svc.skill_add_text(OWNER, SKILL_MD)
        assert (await get_skill(svc._conn, "git")) is not None

    async def test_add_requires_admin(self, svc):
        with pytest.raises(PermissionDenied):
            await svc.skill_add_text(STRANGER, SKILL_MD)

    async def test_add_invalid_reports_error(self, svc):
        assert "frontmatter" in await svc.skill_add_text(OWNER, "沒有 frontmatter")

    async def test_add_from_file_bytes(self, svc):
        text = await svc.skill_add_file(OWNER, SKILL_MD.encode(), "s.md")
        assert "git" in text

    async def test_add_from_bad_file_reports(self, svc):
        assert "格式" in await svc.skill_add_file(OWNER, b"x", "s.exe")

    async def test_list_empty(self, svc):
        assert "沒有" in await svc.skill_list(OWNER)

    async def test_list_shows_state(self, svc):
        await svc.skill_add_text(OWNER, SKILL_MD)
        text = await svc.skill_list(OWNER)
        assert "git" in text and "啟用" in text

    async def test_toggle_off_then_on(self, svc):
        await svc.skill_add_text(OWNER, SKILL_MD)
        await svc.skill_toggle(OWNER, "git", False)
        assert (await get_skill(svc._conn, "git")).enabled is False
        await svc.skill_toggle(OWNER, "git", True)
        assert (await get_skill(svc._conn, "git")).enabled is True

    async def test_toggle_missing_reports(self, svc):
        assert "找不到" in await svc.skill_toggle(OWNER, "nope", True)

    async def test_toggle_requires_admin(self, svc):
        with pytest.raises(PermissionDenied):
            await svc.skill_toggle(STRANGER, "git", True)

    async def test_remove(self, svc):
        await svc.skill_add_text(OWNER, SKILL_MD)
        assert "git" in await svc.skill_remove(OWNER, "git")
        assert await list_skills(svc._conn) == []

    async def test_remove_missing_reports(self, svc):
        assert "找不到" in await svc.skill_remove(OWNER, "nope")

    async def test_disabled_skill_not_offered_to_agent(self, svc):
        await svc.skill_add_text(OWNER, SKILL_MD)
        await svc.skill_toggle(OWNER, "git", False)
        assert await svc.active_skills() == []

    async def test_enabled_skill_offered_to_agent(self, svc):
        await svc.skill_add_text(OWNER, SKILL_MD)
        assert [s.name for s in await svc.active_skills()] == ["git"]


class TestPatchRequest:
    async def test_non_admin_cannot_request(self, svc):
        with pytest.raises(PermissionDenied):
            await svc.patch_request(CHAT, STRANGER, "改點東西")

    async def test_request_creates_pending_patch(self, svc):
        patch_id, text = await svc.patch_request(CHAT, OWNER, "把 x 改成 y")
        row = await get_patch(svc._conn, patch_id)
        assert row.state == PatchState.PENDING.value
        assert row.requester_id == OWNER
        assert "src/x.py" in text

    async def test_request_shows_diff_preview(self, svc):
        _, text = await svc.patch_request(CHAT, OWNER, "改")
        assert "+b" in text

    async def test_blank_request_rejected(self, svc):
        patch_id, text = await svc.patch_request(CHAT, OWNER, "   ")
        assert patch_id is None
        assert text.strip() != ""

    async def test_author_error_returns_no_patch(self, tmp_path):
        from tgbot.patch.author import AuthorError

        conn = await open_db(tmp_path / "b.db")
        svc = BotService(
            settings=settings(tmp_path),
            conn=conn,
            agent=FakeAgent(),
            mcp=FakeMcp(),
            author=FakeAuthor(error=AuthorError("模型壞了")),
            applier=FakeApplier(),
        )
        patch_id, text = await svc.patch_request(CHAT, OWNER, "改")
        assert patch_id is None
        assert "模型壞了" in text
        await conn.close()


class TestPatchApproval:
    async def _pending(self, svc):
        patch_id, _ = await svc.patch_request(CHAT, OWNER, "改")
        return patch_id

    async def test_approver_applies_patch(self, svc):
        pid = await self._pending(svc)
        text = await svc.patch_decide(pid, APPROVER, approve=True)
        row = await get_patch(svc._conn, pid)
        assert row.state == PatchState.APPLIED.value
        assert "成功" in text or "完成" in text

    async def test_admin_without_approver_rights_rejected(self, svc):
        pid = await self._pending(svc)
        with pytest.raises(PermissionDenied) as info:
            await svc.patch_decide(pid, OWNER, approve=True)
        assert info.value.action is Action.APPROVE_PATCH
        row = await get_patch(svc._conn, pid)
        assert row.state == PatchState.PENDING.value

    async def test_stranger_rejected_and_patch_stays_pending(self, svc):
        pid = await self._pending(svc)
        with pytest.raises(PermissionDenied):
            await svc.patch_decide(pid, STRANGER, approve=True)
        assert (await get_patch(svc._conn, pid)).state == PatchState.PENDING.value

    async def test_rejection_marks_rejected_and_skips_apply(self, svc):
        pid = await self._pending(svc)
        await svc.patch_decide(pid, APPROVER, approve=False)
        assert (await get_patch(svc._conn, pid)).state == PatchState.REJECTED.value
        assert svc._applier.applied == []

    async def test_approval_records_approver_and_snapshot(self, svc):
        pid = await self._pending(svc)
        await svc.patch_decide(pid, APPROVER, approve=True)
        row = await get_patch(svc._conn, pid)
        assert row.approver_id == APPROVER
        assert row.snapshot_ref == "abc123"
        assert "2 passed" in row.test_output

    async def test_double_apply_is_rejected(self, svc):
        pid = await self._pending(svc)
        await svc.patch_decide(pid, APPROVER, approve=True)
        text = await svc.patch_decide(pid, APPROVER, approve=True)
        assert "已處理" in text or "無法" in text
        assert len(svc._applier.applied) == 1

    async def test_unknown_patch_reports(self, svc):
        assert "找不到" in await svc.patch_decide(9999, APPROVER, approve=True)

    async def test_failed_tests_roll_back_and_record(self, tmp_path):
        from tgbot.patch.applier import ApplyOutcome

        conn = await open_db(tmp_path / "b.db")
        outcome = ApplyOutcome(False, True, ("src/x.py",), "ref1", "1 failed", "測試未通過")
        svc = BotService(
            settings=settings(tmp_path),
            conn=conn,
            agent=FakeAgent(),
            mcp=FakeMcp(),
            author=FakeAuthor(),
            applier=FakeApplier(outcome),
        )
        pid, _ = await svc.patch_request(CHAT, OWNER, "改")
        text = await svc.patch_decide(pid, APPROVER, approve=True)
        row = await get_patch(conn, pid)
        assert row.state == PatchState.ROLLED_BACK.value
        assert "回滾" in text
        assert "1 failed" in row.test_output
        await conn.close()

    async def test_apply_failure_marks_failed(self, tmp_path):
        from tgbot.patch.applier import ApplyOutcome

        conn = await open_db(tmp_path / "b.db")
        outcome = ApplyOutcome(False, False, ("src/x.py",), "ref1", "", "套用失敗: 衝突")
        svc = BotService(
            settings=settings(tmp_path),
            conn=conn,
            agent=FakeAgent(),
            mcp=FakeMcp(),
            author=FakeAuthor(),
            applier=FakeApplier(outcome),
        )
        pid, _ = await svc.patch_request(CHAT, OWNER, "改")
        text = await svc.patch_decide(pid, APPROVER, approve=True)
        assert (await get_patch(conn, pid)).state == PatchState.FAILED.value
        assert "衝突" in text
        await conn.close()

    async def test_success_reports_reload_state(self, svc):
        pid = await self._pending(svc)
        text = await svc.patch_decide(pid, APPROVER, approve=True)
        assert "重載" in text or "重啟" in text

    async def test_patch_list_shows_states(self, svc):
        pid = await self._pending(svc)
        await svc.patch_decide(pid, APPROVER, approve=False)
        text = await svc.patch_list(OWNER)
        assert str(pid) in text

    async def test_patch_list_requires_admin(self, svc):
        with pytest.raises(PermissionDenied):
            await svc.patch_list(STRANGER)


class TestTextHelpers:
    def test_chunk_keeps_short_text_intact(self):
        assert chunk("hello") == ["hello"]

    def test_chunk_splits_long_text(self):
        parts = chunk("x" * 10000)
        assert len(parts) > 1
        assert all(len(p) <= 4096 for p in parts)

    def test_chunk_loses_nothing(self):
        text = "\n".join(f"line {i}" for i in range(2000))
        assert "".join(chunk(text)) == text

    def test_chunk_prefers_newline_boundary(self):
        text = ("a" * 100 + "\n") * 60
        parts = chunk(text)
        assert parts[0].endswith("\n")

    def test_chunk_empty_text(self):
        assert chunk("") == [""]

    def test_callback_round_trip_approve(self):
        assert parse_callback(f"{CB_APPROVE}:42") == (42, True)

    def test_callback_round_trip_reject(self):
        assert parse_callback(f"{CB_REJECT}:42") == (42, False)

    def test_callback_invalid_returns_none(self):
        assert parse_callback("garbage") is None

    def test_callback_non_numeric_returns_none(self):
        assert parse_callback(f"{CB_APPROVE}:abc") is None
