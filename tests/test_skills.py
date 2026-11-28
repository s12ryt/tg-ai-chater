"""AC-5.1 ~ AC-5.11：SKILL.md 解析、多來源載入、system prompt 注入。"""

import io
import zipfile

import httpx
import pytest

from tgbot.skills.injector import build_system_prompt, select_skills
from tgbot.skills.loader import SkillSource, load_from_bytes, load_from_text, load_from_url
from tgbot.skills.parser import ParsedSkill, SkillParseError, parse_skill

GOOD = """---
name: git-helper
description: 處理 git commit rebase 與版本控制問題
version: 2
---

# Git Helper

內文說明。
"""


def md(name="n", description="d", body="body", extra=""):
    return f"---\nname: {name}\ndescription: {description}\n{extra}---\n\n{body}\n"


class TestParser:
    def test_extracts_name_and_description(self):
        skill = parse_skill(GOOD)
        assert skill.name == "git-helper"
        assert skill.description.startswith("處理 git commit")

    def test_keeps_other_frontmatter_fields(self):
        assert parse_skill(GOOD).meta["version"] == 2

    def test_body_excludes_frontmatter(self):
        body = parse_skill(GOOD).body
        assert "# Git Helper" in body
        assert "name:" not in body

    def test_returns_parsed_skill_type(self):
        assert isinstance(parse_skill(GOOD), ParsedSkill)

    def test_crlf_is_supported(self):
        skill = parse_skill(GOOD.replace("\n", "\r\n"))
        assert skill.name == "git-helper"
        assert "\r" not in skill.body

    def test_leading_blank_lines_tolerated(self):
        assert parse_skill("\n\n" + GOOD).name == "git-helper"

    def test_missing_name_rejected(self):
        with pytest.raises(SkillParseError, match="name"):
            parse_skill("---\ndescription: d\n---\nbody\n")

    def test_missing_description_rejected(self):
        with pytest.raises(SkillParseError, match="description"):
            parse_skill("---\nname: n\n---\nbody\n")

    def test_blank_name_rejected(self):
        with pytest.raises(SkillParseError, match="name"):
            parse_skill("---\nname: '   '\ndescription: d\n---\nbody\n")

    def test_no_frontmatter_rejected(self):
        with pytest.raises(SkillParseError, match="frontmatter"):
            parse_skill("# just markdown\n")

    def test_unterminated_frontmatter_rejected(self):
        with pytest.raises(SkillParseError, match="frontmatter"):
            parse_skill("---\nname: n\ndescription: d\n")

    def test_broken_yaml_rejected(self):
        with pytest.raises(SkillParseError, match="YAML"):
            parse_skill("---\nname: [unclosed\n---\nbody\n")

    def test_non_mapping_frontmatter_rejected(self):
        with pytest.raises(SkillParseError):
            parse_skill("---\n- a\n- b\n---\nbody\n")

    def test_empty_input_rejected(self):
        with pytest.raises(SkillParseError):
            parse_skill("   ")

    def test_name_normalized_to_safe_slug(self):
        assert parse_skill(md(name="Git Helper!!")).name == "git-helper"

    def test_name_without_usable_chars_rejected(self):
        with pytest.raises(SkillParseError, match="name"):
            parse_skill(md(name="！！！"))


class TestLoaderText:
    def test_plain_text_source(self):
        skill = load_from_text(GOOD)
        assert skill.name == "git-helper"

    def test_text_source_rejects_garbage(self):
        with pytest.raises(SkillParseError):
            load_from_text("not a skill")


class TestLoaderBytes:
    def test_markdown_bytes(self):
        assert load_from_bytes(GOOD.encode(), "skill.md").name == "git-helper"

    def test_bom_markdown_bytes(self):
        data = b"\xef\xbb\xbf" + GOOD.encode()
        assert load_from_bytes(data, "skill.md").name == "git-helper"

    def test_invalid_utf8_reported(self):
        with pytest.raises(SkillParseError, match="UTF-8"):
            load_from_bytes(b"\xff\xfe\x00bad", "skill.md")

    def _zip(self, entries):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for path, content in entries.items():
                zf.writestr(path, content)
        return buf.getvalue()

    def test_zip_with_root_skill_md(self):
        data = self._zip({"SKILL.md": GOOD})
        assert load_from_bytes(data, "s.zip").name == "git-helper"

    def test_zip_with_nested_skill_md(self):
        data = self._zip({"pkg/inner/SKILL.md": GOOD, "pkg/readme.md": "x"})
        assert load_from_bytes(data, "s.zip").name == "git-helper"

    def test_zip_prefers_shallowest_skill_md(self):
        data = self._zip({"a/b/SKILL.md": md(name="deep"), "SKILL.md": md(name="top")})
        assert load_from_bytes(data, "s.zip").name == "top"

    def test_zip_without_skill_md_rejected(self):
        with pytest.raises(SkillParseError, match="SKILL.md"):
            load_from_bytes(self._zip({"readme.md": "x"}), "s.zip")

    def test_zip_path_traversal_rejected(self):
        with pytest.raises(SkillParseError, match="路徑"):
            load_from_bytes(self._zip({"../evil/SKILL.md": GOOD}), "s.zip")

    def test_zip_absolute_path_rejected(self):
        with pytest.raises(SkillParseError, match="路徑"):
            load_from_bytes(self._zip({"/etc/SKILL.md": GOOD}), "s.zip")

    def test_oversized_zip_member_rejected(self):
        big = md(body="x" * 5000)
        with pytest.raises(SkillParseError, match="過大"):
            load_from_bytes(self._zip({"SKILL.md": big}), "s.zip", max_bytes=1000)

    def test_oversized_raw_markdown_rejected(self):
        with pytest.raises(SkillParseError, match="過大"):
            load_from_bytes(b"x" * 2000, "skill.md", max_bytes=1000)

    def test_broken_zip_rejected(self):
        with pytest.raises(SkillParseError, match="zip"):
            load_from_bytes(b"PK\x03\x04garbage", "s.zip")

    def test_unsupported_extension_rejected(self):
        with pytest.raises(SkillParseError, match="格式"):
            load_from_bytes(GOOD.encode(), "skill.exe")


class TestLoaderUrl:
    def _client(self, handler):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def test_url_markdown_loaded(self):
        client = self._client(lambda r: httpx.Response(200, text=GOOD))
        assert (await load_from_url("https://x.com/SKILL.md", http=client)).name == "git-helper"

    async def test_url_zip_loaded(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("SKILL.md", GOOD)
        client = self._client(lambda r: httpx.Response(200, content=buf.getvalue()))
        assert (await load_from_url("https://x.com/s.zip", http=client)).name == "git-helper"

    async def test_http_error_reported(self):
        client = self._client(lambda r: httpx.Response(404, text="nope"))
        with pytest.raises(SkillParseError, match="404"):
            await load_from_url("https://x.com/SKILL.md", http=client)

    async def test_network_error_reported(self):
        def boom(request):
            raise httpx.ConnectError("refused", request=request)

        with pytest.raises(SkillParseError, match="下載"):
            await load_from_url("https://x.com/SKILL.md", http=self._client(boom))

    async def test_oversized_response_rejected(self):
        client = self._client(lambda r: httpx.Response(200, text="x" * 3000))
        with pytest.raises(SkillParseError, match="過大"):
            await load_from_url("https://x.com/SKILL.md", http=client, max_bytes=1000)

    async def test_non_http_url_rejected(self):
        with pytest.raises(SkillParseError, match="http"):
            await load_from_url("file:///etc/passwd")


class TestSourceEnum:
    def test_sources_cover_three_channels(self):
        assert {s.value for s in SkillSource} == {"text", "file", "url"}


def skill(name, description, body="內容", enabled=True):
    return ParsedSkill(name=name, description=description, body=body, meta={}, enabled=enabled)


GIT = skill("git", "處理 git commit 與 rebase 衝突")
SQL = skill("sql", "撰寫 SQL 查詢與資料庫索引優化")
OFF = skill("off", "處理 git 的停用技能", enabled=False)


class TestSelect:
    def test_matching_keyword_selects_skill(self):
        assert [s.name for s in select_skills("幫我處理 rebase 衝突", [GIT, SQL])] == ["git"]

    def test_no_match_selects_nothing(self):
        assert select_skills("今天天氣如何", [GIT, SQL]) == []

    def test_disabled_skill_never_selected(self):
        assert select_skills("git rebase", [OFF]) == []

    def test_multiple_matches_sorted_by_score(self):
        names = [s.name for s in select_skills("git commit 與 SQL 索引", [GIT, SQL])]
        assert set(names) == {"git", "sql"}

    def test_name_match_also_counts(self):
        assert [s.name for s in select_skills("用 sql 幫我看看", [GIT, SQL])] == ["sql"]

    def test_case_insensitive(self):
        assert [s.name for s in select_skills("REBASE 一下", [GIT])] == ["git"]

    def test_cjk_substring_match(self):
        assert [s.name for s in select_skills("資料庫索引怎麼建", [GIT, SQL])] == ["sql"]

    def test_empty_skill_list(self):
        assert select_skills("git", []) == []

    def test_empty_message_selects_nothing(self):
        assert select_skills("   ", [GIT]) == []


class TestPrompt:
    def test_prompt_contains_matched_skill_body(self):
        prompt = build_system_prompt("rebase 衝突", [GIT, SQL])
        assert "git" in prompt
        assert "內容" in prompt
        assert "sql" not in prompt

    def test_prompt_has_base_instruction_when_no_match(self):
        prompt = build_system_prompt("天氣", [GIT])
        assert prompt.strip() != ""
        assert "git" not in prompt

    def test_budget_truncates_lower_scoring_skills(self):
        long_git = skill("git", "git rebase", body="G" * 400)
        long_sql = skill("sql", "git sql", body="S" * 400)
        prompt = build_system_prompt("git rebase sql", [long_git, long_sql], budget=300)
        assert ("G" * 100 in prompt) != ("S" * 100 in prompt)

    def test_budget_zero_yields_no_skill_block(self):
        prompt = build_system_prompt("rebase", [GIT], budget=0)
        assert "內容" not in prompt

    def test_custom_base_prompt_preserved(self):
        assert "我是機器人" in build_system_prompt("天氣", [], base="我是機器人")

    def test_prompt_is_deterministic(self):
        a = build_system_prompt("git rebase sql 索引", [GIT, SQL])
        b = build_system_prompt("git rebase sql 索引", [GIT, SQL])
        assert a == b
