"""AC-6.1 ~ AC-6.4：unified diff 解析與路徑守衛。"""

import pytest

from tgbot.patch.differ import PROTECTED, DiffError, affected_paths, validate_diff

DIFF = """--- a/src/tgbot/x.py
+++ b/src/tgbot/x.py
@@ -1,2 +1,2 @@
-old
+new
"""


def diff_for(*paths):
    out = []
    for p in paths:
        out.append(f"--- a/{p}\n+++ b/{p}\n@@ -1 +1 @@\n-a\n+b\n")
    return "".join(out)


class TestAffectedPaths:
    def test_single_file(self):
        assert affected_paths(DIFF) == ("src/tgbot/x.py",)

    def test_multiple_files_deduped_in_order(self):
        text = diff_for("a.py", "b.py", "a.py")
        assert affected_paths(text) == ("a.py", "b.py")

    def test_git_diff_header_supported(self):
        text = (
            "diff --git a/src/m.py b/src/m.py\n"
            "index 111..222 100644\n"
            "--- a/src/m.py\n"
            "+++ b/src/m.py\n"
            "@@ -1 +1 @@\n-a\n+b\n"
        )
        assert affected_paths(text) == ("src/m.py",)

    def test_new_file_uses_plus_path(self):
        text = "--- /dev/null\n+++ b/src/new.py\n@@ -0,0 +1 @@\n+x\n"
        assert affected_paths(text) == ("src/new.py",)

    def test_deleted_file_uses_minus_path(self):
        text = "--- a/src/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n"
        assert affected_paths(text) == ("src/old.py",)

    def test_backslash_normalized(self):
        text = "--- a/src\\tgbot\\x.py\n+++ b/src\\tgbot\\x.py\n@@ -1 +1 @@\n-a\n+b\n"
        assert affected_paths(text) == ("src/tgbot/x.py",)

    def test_trailing_tab_metadata_stripped(self):
        text = (
            "--- a/src/x.py\t2026-01-01 00:00:00\n"
            "+++ b/src/x.py\t2026-01-02 00:00:00\n"
            "@@ -1 +1 @@\n-a\n+b\n"
        )
        assert affected_paths(text) == ("src/x.py",)


class TestValidate:
    def test_valid_diff_returns_paths(self):
        assert validate_diff(DIFF) == ("src/tgbot/x.py",)

    def test_empty_diff_rejected(self):
        with pytest.raises(DiffError):
            validate_diff("   ")

    def test_diff_without_headers_rejected(self):
        with pytest.raises(DiffError, match="unified diff"):
            validate_diff("just some text\n")

    def test_diff_without_hunk_rejected(self):
        with pytest.raises(DiffError, match="hunk"):
            validate_diff("--- a/x.py\n+++ b/x.py\n")

    def test_parent_escape_rejected(self):
        with pytest.raises(DiffError, match="專案"):
            validate_diff(diff_for("../outside.py"))

    def test_nested_parent_escape_rejected(self):
        with pytest.raises(DiffError, match="專案"):
            validate_diff(diff_for("src/../../outside.py"))

    def test_absolute_posix_path_rejected(self):
        with pytest.raises(DiffError, match="專案"):
            validate_diff(diff_for("/etc/passwd"))

    def test_absolute_windows_path_rejected(self):
        with pytest.raises(DiffError, match="專案"):
            validate_diff(diff_for("C:/Windows/system.ini"))

    @pytest.mark.parametrize(
        "path",
        [".env", ".git/config", "data/bot.db", "secrets/key.pem", "id_rsa", "a/.env"],
    )
    def test_protected_paths_rejected(self, path):
        with pytest.raises(DiffError, match="保護"):
            validate_diff(diff_for(path))

    def test_env_example_is_allowed(self):
        assert validate_diff(diff_for(".env.example")) == (".env.example",)

    def test_protected_prefix_list_exposed(self):
        assert ".git/" in PROTECTED

    def test_source_and_test_paths_allowed(self):
        paths = validate_diff(diff_for("src/tgbot/a.py", "tests/test_a.py"))
        assert paths == ("src/tgbot/a.py", "tests/test_a.py")

    def test_one_bad_path_rejects_whole_diff(self):
        with pytest.raises(DiffError):
            validate_diff(diff_for("src/ok.py", ".env"))
