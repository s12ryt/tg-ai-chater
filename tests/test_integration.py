"""整合驗證：build_stack 接線與 .env 設定串接（不連真 Telegram / LLM / MCP）。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run as entry  # noqa: E402

from tgbot.bot.service import BotService  # noqa: E402
from tgbot.core.agent import ChatAgent  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    values = {
        "TG_BOT_TOKEN": "tok",
        "ADMIN_IDS": "1",
        "PATCH_APPROVER_IDS": "2",
        "LLM_PROVIDER": "openai",
        "LLM_API_KEY": "key",
        "DB_PATH": str(tmp_path / "bot.db"),
        "SKILLS_DIR": str(tmp_path / "skills"),
        "PROJECT_ROOT": str(tmp_path),
        "MAX_TOOL_ROUNDS": "3",
        "MAX_HISTORY": "9",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    for key in ("LLM_BASE_URL", "LLM_MODEL", "MCP_TOOL_TIMEOUT"):
        monkeypatch.delenv(key, raising=False)
    return tmp_path


class TestBuildStack:
    async def test_returns_wired_service(self, env):
        settings, conn, llm, hub, service, refresh = await entry.build_stack()
        try:
            assert isinstance(service, BotService)
            assert isinstance(service._agent, ChatAgent)
            assert service._mcp is hub
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()

    async def test_settings_from_env(self, env):
        settings, conn, llm, hub, *_ = await entry.build_stack()
        try:
            assert settings.admin_ids == frozenset({1})
            assert settings.patch_approver_ids == frozenset({2})
            assert settings.max_tool_rounds == 3
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()

    async def test_database_file_created(self, env):
        settings, conn, llm, hub, *_ = await entry.build_stack()
        try:
            assert Path(settings.db_path).exists()
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()

    async def test_agent_limits_follow_settings(self, env):
        settings, conn, llm, hub, service, _ = await entry.build_stack()
        try:
            assert service._agent._max_rounds == 3
            assert service._agent._max_history == 9
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()

    async def test_patch_components_use_project_root(self, env):
        settings, conn, llm, hub, service, _ = await entry.build_stack()
        try:
            assert service._author._root == Path(settings.project_root)
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()

    async def test_memory_keeper_wired(self, env):
        from tgbot.core.memory import MemoryKeeper

        settings, conn, llm, hub, service, _ = await entry.build_stack()
        try:
            assert isinstance(service._memory, MemoryKeeper)
            assert service._memory._conn is conn
            assert service._memory._llm is llm
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()

    async def test_missing_token_raises(self, env, monkeypatch):
        monkeypatch.delenv("TG_BOT_TOKEN")
        from tgbot.config import ConfigError

        with pytest.raises(ConfigError):
            await entry.build_stack()

    async def test_broken_stored_mcp_does_not_block_startup(self, env):
        from tgbot.db.conn import open_db
        from tgbot.db.servers import upsert_server

        db = await open_db(env / "bot.db")
        await upsert_server(db, "broken", "not json")
        await db.close()

        settings, conn, llm, hub, service, _ = await entry.build_stack()
        try:
            assert isinstance(service, BotService)
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()

    async def test_skill_refresh_closure_populates_box(self, env):
        from tgbot.db.skills import add_skill

        settings, conn, llm, hub, service, refresh = await entry.build_stack()
        try:
            await add_skill(conn, "git", "處理 git", "內容")
            skills = await service.active_skills()
            assert [s.name for s in skills] == ["git"]
        finally:
            await hub.aclose()
            await llm.close()
            await conn.close()
