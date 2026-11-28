"""AC-13：解析器層錯誤三段式化（mcp/spec、skills/parser、skills/loader、patch/differ）。"""

import pytest

from tgbot.mcp.spec import SpecError, normalize_server, parse_servers
from tgbot.patch.differ import DiffError, validate_diff
from tgbot.skills.loader import load_from_bytes, load_from_text
from tgbot.skills.parser import SkillParseError, parse_skill

SECTIONS = ("問題：", "原因：", "怎麼修：")


def assert_sections(text):
    for label in SECTIONS:
        assert label in text, f"缺少 {label}：{text}"


def raise_text(exc_type, fn, *args, **kwargs):
    with pytest.raises(exc_type) as info:
        fn(*args, **kwargs)
    return str(info.value)


class TestSpecMessages:
    def test_no_json_shows_template(self):
        text = raise_text(SpecError, parse_servers, "幫我裝個 git")
        assert_sections(text)
        assert "mcpServers" in text
        assert "command" in text

    def test_empty_payload_three_section(self):
        assert_sections(raise_text(SpecError, parse_servers, "   "))

    def test_empty_mcp_servers_three_section(self):
        text = raise_text(SpecError, parse_servers, '{"mcpServers": {}}')
        assert_sections(text)
        assert "mcpServers" in text

    def test_non_object_json_three_section(self):
        assert_sections(raise_text(SpecError, parse_servers, "[1, 2]"))

    def test_both_transports_rejected_with_choice(self):
        text = raise_text(
            SpecError, normalize_server, "git", {"command": "uvx", "url": "https://x"}
        )
        assert_sections(text)
        assert "command" in text
        assert "url" in text

    def test_missing_transport_shows_two_examples(self):
        text = raise_text(SpecError, normalize_server, "git", {})
        assert_sections(text)
        assert "command" in text
        assert "url" in text

    def test_bad_scheme_three_section(self):
        text = raise_text(SpecError, normalize_server, "git", {"url": "ftp://x"})
        assert_sections(text)
        assert "https" in text

    def test_name_too_long_says_length(self):
        text = raise_text(SpecError, normalize_server, "a" * 65, {"command": "uvx"})
        assert_sections(text)
        assert "65" in text
        assert "64" in text

    def test_name_bad_chars_lists_them(self):
        text = raise_text(SpecError, normalize_server, "my server!", {"command": "uvx"})
        assert_sections(text)
        assert "my_server" in text

    def test_empty_name_three_section(self):
        assert_sections(raise_text(SpecError, normalize_server, "  ", {"command": "uvx"}))

    def test_args_not_list_shows_actual_type(self):
        text = raise_text(SpecError, normalize_server, "git", {"command": "uvx", "args": "a b"})
        assert_sections(text)
        assert "string" in text

    def test_env_not_mapping_shows_actual_type(self):
        text = raise_text(SpecError, normalize_server, "git", {"command": "uvx", "env": [1]})
        assert_sections(text)
        assert "array" in text


class TestSkillParserMessages:
    def test_missing_frontmatter_shows_template(self):
        text = raise_text(SkillParseError, parse_skill, "只有正文")
        assert_sections(text)
        assert "frontmatter" in text
        assert "name:" in text

    def test_unterminated_frontmatter_three_section(self):
        text = raise_text(SkillParseError, parse_skill, "---\nname: a\n")
        assert_sections(text)
        assert "---" in text

    def test_missing_name_points_the_field(self):
        text = raise_text(SkillParseError, parse_skill, "---\ndescription: d\n---\n\nbody\n")
        assert_sections(text)
        assert "name" in text

    def test_missing_description_points_the_field(self):
        text = raise_text(SkillParseError, parse_skill, "---\nname: a\n---\n\nbody\n")
        assert_sections(text)
        assert "description" in text

    def test_bad_yaml_three_section(self):
        text = raise_text(SkillParseError, parse_skill, "---\nname: [a\n---\n\nbody\n")
        assert_sections(text)

    def test_non_mapping_frontmatter_three_section(self):
        assert_sections(raise_text(SkillParseError, parse_skill, "---\n- a\n---\n\nbody\n"))

    def test_empty_body_three_section(self):
        text = raise_text(
            SkillParseError, parse_skill, "---\nname: a\ndescription: d\n---\n\n   \n"
        )
        assert_sections(text)


class TestLoaderMessages:
    def test_oversize_text_shows_actual_and_limit(self):
        text = raise_text(SkillParseError, load_from_text, "x" * 100, max_bytes=50)
        assert_sections(text)
        assert "100" in text
        assert "50" in text

    def test_bad_extension_shows_actual_and_allowed(self):
        text = raise_text(SkillParseError, load_from_bytes, b"x", "a.exe")
        assert_sections(text)
        assert ".exe" in text
        assert ".md" in text

    def test_no_extension_handled(self):
        text = raise_text(SkillParseError, load_from_bytes, b"x", "noext")
        assert_sections(text)

    def test_bad_utf8_three_section(self):
        text = raise_text(SkillParseError, load_from_bytes, b"\xff\xfe\x00", "a.md")
        assert_sections(text)
        assert "UTF-8" in text

    def test_broken_zip_three_section(self):
        text = raise_text(SkillParseError, load_from_bytes, b"not a zip", "a.zip")
        assert_sections(text)
        assert "zip" in text

    def test_zip_without_skill_md_three_section(self):
        import io
        import zipfile

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("readme.txt", "hi")
        text = raise_text(SkillParseError, load_from_bytes, buf.getvalue(), "a.zip")
        assert_sections(text)
        assert "SKILL.md" in text

    def test_zip_traversal_three_section(self):
        import io
        import zipfile

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../evil/SKILL.md", "x")
        text = raise_text(SkillParseError, load_from_bytes, buf.getvalue(), "a.zip")
        assert_sections(text)
        assert "不安全" in text or "路徑" in text


class TestDifferMessages:
    MINIMAL = "--- a/src/x.py\n+++ b/src/x.py\n@@ -1 +1 @@\n-a\n+b\n"

    def test_empty_diff_shows_minimal_example(self):
        text = raise_text(DiffError, validate_diff, "")
        assert_sections(text)
        assert "@@" in text
        assert "---" in text

    def test_missing_header_shows_minimal_example(self):
        text = raise_text(DiffError, validate_diff, "just text\n")
        assert_sections(text)
        assert "+++" in text

    def test_missing_hunk_points_at_hunk(self):
        text = raise_text(DiffError, validate_diff, "--- a/x.py\n+++ b/x.py\n")
        assert_sections(text)
        assert "@@" in text

    def test_escape_path_names_the_rule(self):
        bad = "--- a/../../etc/passwd\n+++ b/../../etc/passwd\n@@ -1 +1 @@\n-a\n+b\n"
        text = raise_text(DiffError, validate_diff, bad)
        assert_sections(text)
        assert "專案" in text

    def test_protected_path_names_matched_rule(self):
        bad = "--- a/.env\n+++ b/.env\n@@ -1 +1 @@\n-a\n+b\n"
        text = raise_text(DiffError, validate_diff, bad)
        assert_sections(text)
        assert ".env" in text

    def test_protected_suffix_names_matched_rule(self):
        bad = "--- a/keys/server.pem\n+++ b/keys/server.pem\n@@ -1 +1 @@\n-a\n+b\n"
        text = raise_text(DiffError, validate_diff, bad)
        assert_sections(text)
        assert ".pem" in text

    def test_valid_diff_still_passes(self):
        assert validate_diff(self.MINIMAL) == ("src/x.py",)
