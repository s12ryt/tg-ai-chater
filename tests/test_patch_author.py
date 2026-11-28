"""AC-6.1 補丁產生：LLM 讀取專案原碼並輸出 unified diff。"""

from pathlib import Path

import pytest

from tgbot.llm import LLMError, LLMReply
from tgbot.patch.author import AuthorError, PatchAuthor, extract_diff

DIFF = "--- a/src/tgbot/m.py\n+++ b/src/tgbot/m.py\n@@ -1 +1 @@\n-a\n+b\n"


class StubLLM:
    def __init__(self, *replies):
        self._replies = list(replies)
        self.seen: list[tuple[str, str]] = []

    async def complete(self, *, system, messages, tools):
        self.seen.append((system, messages[-1].content))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, LLMReply) else LLMReply(text=reply)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "src" / "tgbot").mkdir(parents=True)
    (tmp_path / "src" / "tgbot" / "m.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "src" / "tgbot" / "big.py").write_text("x = 0\n" * 50, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_m.py").write_text("def test_m():\n    pass\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TG_BOT_TOKEN=secret-token\n", encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "bot.db").write_bytes(b"\x00binary")
    return tmp_path


class TestExtractDiff:
    def test_plain_diff(self):
        assert extract_diff(DIFF) == DIFF

    def test_diff_in_code_fence(self):
        assert extract_diff(f"說明\n```diff\n{DIFF}```\n謝謝").strip() == DIFF.strip()

    def test_diff_in_unlabeled_fence(self):
        assert extract_diff(f"```\n{DIFF}```").strip() == DIFF.strip()

    def test_prose_before_diff_is_dropped(self):
        assert extract_diff(f"我會這樣改：\n{DIFF}").startswith("---")

    def test_text_without_diff_rejected(self):
        with pytest.raises(AuthorError, match="diff"):
            extract_diff("我覺得不需要修改")

    def test_empty_reply_rejected(self):
        with pytest.raises(AuthorError):
            extract_diff("   ")

    def test_trailing_newline_ensured(self):
        assert extract_diff(DIFF.rstrip("\n")).endswith("\n")


class TestCollectContext:
    async def test_context_includes_source_file(self, project: Path):
        author = PatchAuthor(project, StubLLM(DIFF))
        await author.write("改 m.py")
        assert "VALUE = 1" in author.last_context

    async def test_context_includes_file_paths(self, project: Path):
        author = PatchAuthor(project, StubLLM(DIFF))
        await author.write("改")
        assert "src/tgbot/m.py" in author.last_context

    async def test_context_excludes_env_secrets(self, project: Path):
        author = PatchAuthor(project, StubLLM(DIFF))
        await author.write("改")
        assert "secret-token" not in author.last_context
        assert ".env" not in author.last_context

    async def test_context_excludes_database(self, project: Path):
        author = PatchAuthor(project, StubLLM(DIFF))
        await author.write("改")
        assert "bot.db" not in author.last_context

    async def test_context_respects_budget(self, project: Path):
        author = PatchAuthor(project, StubLLM(DIFF), context_budget=200)
        await author.write("改")
        assert len(author.last_context) <= 400

    async def test_request_is_sent_to_llm(self, project: Path):
        llm = StubLLM(DIFF)
        await PatchAuthor(project, llm).write("把 VALUE 改成 2")
        assert "把 VALUE 改成 2" in llm.seen[0][1]

    async def test_system_prompt_demands_unified_diff(self, project: Path):
        llm = StubLLM(DIFF)
        await PatchAuthor(project, llm).write("改")
        assert "diff" in llm.seen[0][0].lower()


class TestWrite:
    async def test_returns_validated_diff(self, project: Path):
        assert await PatchAuthor(project, StubLLM(DIFF)).write("改") == DIFF

    async def test_fenced_reply_accepted(self, project: Path):
        llm = StubLLM(f"這是修改：\n```diff\n{DIFF}```")
        assert (await PatchAuthor(project, llm).write("改")).startswith("---")

    async def test_diff_touching_protected_path_rejected(self, project: Path):
        bad = "--- a/.env\n+++ b/.env\n@@ -1 +1 @@\n-a\n+b\n"
        with pytest.raises(AuthorError, match="保護"):
            await PatchAuthor(project, StubLLM(bad)).write("改")

    async def test_diff_escaping_project_rejected(self, project: Path):
        bad = "--- a/../x.py\n+++ b/../x.py\n@@ -1 +1 @@\n-a\n+b\n"
        with pytest.raises(AuthorError, match="專案"):
            await PatchAuthor(project, StubLLM(bad)).write("改")

    async def test_llm_error_wrapped(self, project: Path):
        with pytest.raises(AuthorError, match="模型"):
            await PatchAuthor(project, StubLLM(LLMError("401"))).write("改")

    async def test_llm_error_does_not_leak_key(self, project: Path):
        llm = StubLLM(LLMError("bad key sk-leak-999"))
        with pytest.raises(AuthorError) as info:
            await PatchAuthor(project, llm).write("改")
        assert "sk-leak-999" not in str(info.value)

    async def test_blank_request_rejected_before_llm(self, project: Path):
        llm = StubLLM(DIFF)
        with pytest.raises(AuthorError):
            await PatchAuthor(project, llm).write("   ")
        assert llm.seen == []

    async def test_no_tools_requested_from_llm(self, project: Path):
        class Checking(StubLLM):
            async def complete(self, *, system, messages, tools):
                assert tools == []
                return await super().complete(system=system, messages=messages, tools=tools)

        assert await PatchAuthor(project, Checking(DIFF)).write("改") == DIFF
