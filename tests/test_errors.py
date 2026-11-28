"""三段式錯誤格式器測試（AC-9、NF-9 ~ NF-11）。"""

from __future__ import annotations

import pytest

from tgbot.core.errors import detail, listing, not_found, suggest


class TestDetail:
    def test_three_sections_all_present(self):
        text = detail("工具不存在", cause="名稱打錯了", fix="改用 mcp__git__log")
        assert "問題：工具不存在" in text
        assert "原因：名稱打錯了" in text
        assert "怎麼修：改用 mcp__git__log" in text

    def test_sections_order_is_stable(self):
        text = detail("P", cause="C", fix="F")
        assert text.index("問題") < text.index("原因") < text.index("怎麼修")

    def test_problem_only_has_no_empty_sections(self):
        text = detail("只有問題")
        assert text == "問題：只有問題"
        assert "原因" not in text
        assert "怎麼修" not in text

    def test_blank_cause_is_omitted(self):
        text = detail("P", cause="   ", fix="F")
        assert "原因" not in text
        assert "怎麼修：F" in text

    def test_blank_fix_is_omitted(self):
        text = detail("P", cause="C", fix="\n\t ")
        assert "原因：C" in text
        assert "怎麼修" not in text

    def test_multiline_cause_keeps_newlines(self):
        text = detail("P", cause="第一行\n第二行")
        assert "原因：第一行\n第二行" in text

    def test_multiline_fix_keeps_newlines(self):
        text = detail("P", fix="- a\n- b")
        assert "怎麼修：- a\n- b" in text

    def test_problem_is_stripped(self):
        assert detail("  P  ") == "問題：P"

    def test_blank_problem_rejected(self):
        with pytest.raises(ValueError):
            detail("   ")

    def test_pure_function_repeatable(self):
        first = detail("P", cause="C", fix="F")
        assert detail("P", cause="C", fix="F") == first

    def test_does_not_leak_environment(self, monkeypatch):
        monkeypatch.setenv("TG_BOT_TOKEN", "secret-token-value")
        text = detail("P", cause="C", fix="F")
        assert "secret-token-value" not in text


class TestSuggest:
    def test_returns_close_match(self):
        assert suggest("mcp__git__lgo", ["mcp__git__log", "mcp__git__diff"]) == (
            "mcp__git__log",
        )

    def test_case_insensitive(self):
        assert suggest("GIT_LOG", ["git_log", "git_diff"]) == ("git_log",)

    def test_exact_match_returns_itself(self):
        assert suggest("git", ["git", "github"])[0] == "git"

    def test_preserves_original_casing(self):
        assert suggest("gitlog", ["GitLog"]) == ("GitLog",)

    def test_no_match_returns_empty(self):
        assert suggest("zzzzzzzz", ["alpha", "beta"]) == ()

    def test_empty_candidates(self):
        assert suggest("anything", []) == ()

    def test_empty_name_returns_empty(self):
        assert suggest("   ", ["alpha"]) == ()

    def test_limit_respected(self):
        names = ["tool_a", "tool_b", "tool_c", "tool_d"]
        assert len(suggest("tool_e", names, limit=2)) <= 2

    def test_best_match_first(self):
        got = suggest("skill_list", ["skill_lists", "skill"], limit=2)
        assert got[0] == "skill_lists"


class TestListing:
    def test_joins_items(self):
        text = listing(["a", "b", "c"])
        assert "a" in text and "b" in text and "c" in text

    def test_truncates_over_limit_and_reports_remainder(self):
        text = listing([f"t{i}" for i in range(12)], limit=3)
        assert "t0" in text and "t2" in text
        assert "t3" not in text
        assert "還有 9 個" in text

    def test_exactly_at_limit_has_no_remainder(self):
        text = listing(["a", "b", "c"], limit=3)
        assert "還有" not in text

    def test_empty_returns_placeholder(self):
        assert listing([]) == "目前沒有可用項目"

    def test_custom_empty_text(self):
        assert listing([], empty="沒有安裝任何技能") == "沒有安裝任何技能"

    def test_skips_blank_items(self):
        text = listing(["a", "  ", "", "b"])
        assert "a" in text and "b" in text
        assert listing(["  ", ""]) == "目前沒有可用項目"

    def test_non_positive_limit_lists_everything(self):
        text = listing([f"t{i}" for i in range(20)], limit=0)
        assert "t19" in text
        assert "還有" not in text


class TestNotFound:
    def test_includes_kind_and_name(self):
        text = not_found("技能", "pyton", ["python", "rust"])
        assert "技能" in text
        assert "pyton" in text

    def test_includes_similar_suggestion(self):
        text = not_found("技能", "pyton", ["python", "rust"])
        assert "python" in text

    def test_without_similar_still_has_cause_section(self):
        text = not_found("技能", "zzzzzzzz", ["alpha", "beta"])
        assert "原因：沒有名稱接近的技能" in text
        assert "alpha" in text

    def test_lists_available_in_fix_section(self):
        text = not_found("MCP server", "gti", ["git", "fs"])
        assert "怎麼修" in text
        assert "fs" in text

    def test_empty_candidates_still_readable(self):
        text = not_found("技能", "any", [])
        assert "問題" in text
        assert text.strip() != ""
        assert "any" in text

    def test_is_three_section_format(self):
        text = not_found("工具", "mcp__git__lgo", ["mcp__git__log"])
        assert text.startswith("問題：")
        assert "原因：" in text
        assert "怎麼修：" in text

    def test_respects_listing_limit(self):
        text = not_found("工具", "zzz", [f"t{i}" for i in range(30)], limit=4)
        assert "還有 26 個" in text
