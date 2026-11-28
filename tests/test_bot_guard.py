"""AC-12：TG 指令層防呆（名稱建議、可用清單、用法三段式、可複製範例）。"""

import pytest

from tgbot.bot.service import BotService
from tgbot.bot.usage import ALLOWED_EXT, MAX_FILE, file_reject, usage_text
from tgbot.config import Settings
from tgbot.db.conn import open_db
from tgbot.patch.applier import ApplyOutcome

OWNER = 1
APPROVER = 3
CHAT = 50
SKILL_MD = "---\nname: git\ndescription: 處理 git rebase\n---\n\n內容\n"
SECTIONS = ("問題：", "原因：", "怎麼修：")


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
    def __init__(self):
        self.connected: list[str] = []
        self.removed: list[str] = []

    async def install(self, spec):
        self.connected.append(spec.name)
        return ("tool_a",)

    async def uninstall(self, name):
        self.removed.append(name)
        return True


class FakeAgent:
    async def handle(self, chat_id, text):
        return "ok"


class FakeAuthor:
    def __init__(self, error=None):
        self.error = error

    async def write(self, request):
        if self.error:
            raise self.error
        return "--- a/src/x.py\n+++ b/src/x.py\n@@ -1 +1 @@\n-a\n+b\n"


class FakeApplier:
    async def apply(self, diff):
        return ApplyOutcome(True, False, ("src/x.py",), "abc", "1 passed")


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


def assert_sections(text):
    for label in SECTIONS:
        assert label in text, f"缺少 {label}：{text}"


class TestUsageText:
    def test_empty_verb_is_three_section_usage(self):
        text = usage_text("mcp", "")
        assert_sections(text)
        assert "用法" in text

    def test_lists_every_subcommand(self):
        text = usage_text("mcp", "")
        for verb in ("add", "list", "remove"):
            assert verb in text

    def test_unknown_verb_is_quoted_in_cause(self):
        text = usage_text("mcp", "instal")
        assert "instal" in text

    def test_unknown_verb_gets_similar_suggestion(self):
        text = usage_text("mcp", "lst")
        assert "list" in text

    def test_skill_usage_lists_toggles(self):
        text = usage_text("skill", "onn")
        assert_sections(text)
        for verb in ("add", "list", "on", "off", "remove"):
            assert verb in text

    def test_patch_usage_mentions_example(self):
        text = usage_text("patch", "")
        assert_sections(text)
        assert "/patch" in text

    def test_unknown_command_still_three_section(self):
        text = usage_text("nope", "x")
        assert_sections(text)

    def test_empty_verb_not_quoted_as_unknown(self):
        assert "''" not in usage_text("mcp", "")


class TestFileReject:
    def test_bad_extension_shows_actual_and_allowed(self):
        text = file_reject("virus.exe", 100)
        assert_sections(text)
        assert ".exe" in text
        for ext in ALLOWED_EXT:
            assert ext in text

    def test_missing_filename_handled(self):
        text = file_reject("", 10)
        assert_sections(text)
        assert "副檔名" in text

    def test_oversize_shows_actual_and_limit(self):
        text = file_reject("a.md", MAX_FILE + 1)
        assert_sections(text)
        assert str(MAX_FILE + 1) in text
        assert str(MAX_FILE) in text

    def test_acceptable_file_returns_empty(self):
        assert file_reject("a.md", 10) == ""

    def test_extension_case_insensitive(self):
        assert file_reject("A.MD", 10) == ""

    def test_zip_allowed(self):
        assert file_reject("pack.zip", 10) == ""


class TestMcpGuard:
    async def test_remove_missing_lists_existing(self, svc):
        await svc.mcp_add(OWNER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        text = await svc.mcp_remove(OWNER, "nope")
        assert_sections(text)
        assert "找不到" in text
        assert "git" in text

    async def test_remove_missing_suggests_similar(self, svc):
        await svc.mcp_add(OWNER, '{"mcpServers":{"github":{"command":"uvx"}}}')
        text = await svc.mcp_remove(OWNER, "githb")
        assert "github" in text

    async def test_remove_missing_when_empty_says_none(self, svc):
        text = await svc.mcp_remove(OWNER, "nope")
        assert_sections(text)
        assert "尚未安裝" in text

    async def test_parse_failure_shows_copyable_example(self, svc):
        text = await svc.mcp_add(OWNER, "完全沒有設定")
        assert_sections(text)
        assert "mcpServers" in text
        assert "command" in text

    async def test_connect_failure_keeps_fix_hint(self, tmp_path):
        class Boom(FakeMcp):
            async def install(self, spec):
                raise RuntimeError("spawn uvx 失敗")

        conn = await open_db(tmp_path / "b.db")
        service = BotService(
            settings=settings(tmp_path),
            conn=conn,
            agent=FakeAgent(),
            mcp=Boom(),
            author=FakeAuthor(),
            applier=FakeApplier(),
        )
        text = await service.mcp_add(OWNER, '{"mcpServers":{"git":{"command":"uvx"}}}')
        assert_sections(text)
        assert "spawn uvx 失敗" in text
        await conn.close()


class TestSkillGuard:
    async def test_toggle_missing_lists_existing(self, svc):
        await svc.skill_add_text(OWNER, SKILL_MD)
        text = await svc.skill_toggle(OWNER, "nope", True)
        assert_sections(text)
        assert "git" in text

    async def test_remove_missing_suggests_similar(self, svc):
        await svc.skill_add_text(OWNER, SKILL_MD)
        text = await svc.skill_remove(OWNER, "gti")
        assert "git" in text

    async def test_parse_failure_shows_minimal_template(self, svc):
        text = await svc.skill_add_text(OWNER, "沒有 frontmatter")
        assert_sections(text)
        assert "frontmatter" in text
        assert "name:" in text
        assert "description:" in text

    async def test_bad_file_failure_shows_template(self, svc):
        text = await svc.skill_add_file(OWNER, b"x", "s.exe")
        assert_sections(text)
        assert "name:" in text


class TestPatchGuard:
    async def test_empty_request_three_section_with_example(self, svc):
        patch_id, text = await svc.patch_request(CHAT, OWNER, "   ")
        assert patch_id is None
        assert_sections(text)
        assert "/patch" in text

    async def test_author_failure_three_section(self, tmp_path):
        from tgbot.patch.author import AuthorError

        conn = await open_db(tmp_path / "b.db")
        service = BotService(
            settings=settings(tmp_path),
            conn=conn,
            agent=FakeAgent(),
            mcp=FakeMcp(),
            author=FakeAuthor(error=AuthorError("模型沒有回覆內容")),
            applier=FakeApplier(),
        )
        _, text = await service.patch_request(CHAT, OWNER, "加個功能")
        assert_sections(text)
        assert "模型沒有回覆內容" in text
        await conn.close()

    async def test_missing_patch_lists_pending_ids(self, svc):
        patch_id, _ = await svc.patch_request(CHAT, OWNER, "加個功能")
        text = await svc.patch_decide(9999, APPROVER, approve=True)
        assert_sections(text)
        assert "找不到" in text
        assert str(patch_id) in text

    async def test_missing_patch_without_pending(self, svc):
        text = await svc.patch_decide(9999, APPROVER, approve=True)
        assert_sections(text)
        assert "沒有" in text
