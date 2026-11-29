"""AC-1.1 ~ AC-1.3：設定載入與權限 ID 解析。

- parse_ids 正常/空值/空白/非法            -> test_parse_ids_*
- load_settings 必填缺失                   -> test_missing_token_raises
- load_settings 預設值與型別               -> test_defaults_*
- load_settings 權限集合獨立               -> test_admin_and_approver_are_independent
- load_settings 數值上限驗證               -> test_invalid_numeric_*
"""

import pytest

from tgbot.config import ConfigError, Settings, load_settings, parse_ids

MIN_ENV = {"TG_BOT_TOKEN": "123:abc"}


class TestParseIds:
    def test_parse_ids_comma_separated(self):
        assert parse_ids("1,2,3") == frozenset({1, 2, 3})

    def test_parse_ids_tolerates_whitespace_and_trailing_comma(self):
        assert parse_ids(" 10 , 20 ,, 30 , ") == frozenset({10, 20, 30})

    def test_parse_ids_empty_returns_empty_set(self):
        assert parse_ids("") == frozenset()
        assert parse_ids(None) == frozenset()
        assert parse_ids("   ") == frozenset()

    def test_parse_ids_accepts_negative_group_ids(self):
        assert parse_ids("-1001234") == frozenset({-1001234})

    def test_parse_ids_rejects_non_numeric_and_names_the_offender(self):
        with pytest.raises(ConfigError) as exc:
            parse_ids("1,oops,3")
        assert "oops" in str(exc.value)

    def test_parse_ids_deduplicates(self):
        assert parse_ids("7,7,7") == frozenset({7})


class TestLoadSettings:
    def test_missing_token_raises(self):
        with pytest.raises(ConfigError) as exc:
            load_settings({})
        assert "TG_BOT_TOKEN" in str(exc.value)

    def test_bot_tz_defaults_to_utc(self):
        assert load_settings(MIN_ENV).bot_tz == "UTC"

    def test_bot_tz_reads_iana_name(self):
        assert load_settings({**MIN_ENV, "BOT_TZ": " Asia/Taipei "}).bot_tz == "Asia/Taipei"

    @pytest.mark.parametrize("raw", ["", "   "])
    def test_blank_bot_tz_still_means_utc(self, raw):
        """留空不等於關掉時間，否則使用者清掉 BOT_TZ 會靜默失去時間行。"""
        assert load_settings({**MIN_ENV, "BOT_TZ": raw}).bot_tz == "UTC"

    def test_privacy_prefix_defaults_to_dollar_dfu(self):
        assert load_settings(MIN_ENV).privacy_prefix == "$$dfu"

    def test_privacy_prefix_can_be_customised(self):
        assert load_settings({**MIN_ENV, "PRIVACY_PREFIX": "!!secret"}).privacy_prefix == "!!secret"

    def test_privacy_prefix_empty_string_disables_the_feature(self):
        assert load_settings({**MIN_ENV, "PRIVACY_PREFIX": ""}).privacy_prefix == ""

    def test_blank_token_raises(self):
        with pytest.raises(ConfigError):
            load_settings({"TG_BOT_TOKEN": "   "})

    def test_defaults_are_applied(self):
        s = load_settings(MIN_ENV)
        assert isinstance(s, Settings)
        assert s.tg_token == "123:abc"
        assert s.admin_ids == frozenset()
        assert s.patch_approver_ids == frozenset()
        assert s.llm_provider == "openai"
        assert s.max_tool_rounds > 0
        assert s.mcp_tool_timeout > 0

    def test_defaults_types(self):
        s = load_settings(MIN_ENV)
        assert isinstance(s.max_history, int)
        assert isinstance(s.llm_timeout, float)
        assert s.db_path.name.endswith(".db")

    def test_provider_is_normalised_to_lowercase(self):
        s = load_settings({**MIN_ENV, "LLM_PROVIDER": " Anthropic "})
        assert s.llm_provider == "anthropic"

    def test_unknown_provider_rejected(self):
        with pytest.raises(ConfigError) as exc:
            load_settings({**MIN_ENV, "LLM_PROVIDER": "llamaish"})
        assert "llamaish" in str(exc.value)

    def test_admin_and_approver_are_independent(self):
        s = load_settings({**MIN_ENV, "ADMIN_IDS": "1,2", "PATCH_APPROVER_IDS": "9"})
        assert s.admin_ids == frozenset({1, 2})
        assert s.patch_approver_ids == frozenset({9})

    @pytest.mark.parametrize("key", ["MAX_HISTORY", "MAX_TOOL_ROUNDS", "SKILL_INJECT_BUDGET"])
    def test_invalid_numeric_rejected(self, key):
        with pytest.raises(ConfigError) as exc:
            load_settings({**MIN_ENV, key: "nope"})
        assert key in str(exc.value)

    @pytest.mark.parametrize("key", ["MAX_HISTORY", "MAX_TOOL_ROUNDS", "SKILL_INJECT_BUDGET"])
    def test_non_positive_numeric_rejected(self, key):
        with pytest.raises(ConfigError):
            load_settings({**MIN_ENV, key: "0"})

    def test_settings_is_immutable(self):
        s = load_settings(MIN_ENV)
        with pytest.raises((AttributeError, TypeError)):
            s.tg_token = "hacked"  # type: ignore[misc]

    def test_repr_does_not_leak_secrets(self):
        s = load_settings({**MIN_ENV, "LLM_API_KEY": "sk-supersecret"})
        text = repr(s)
        assert "sk-supersecret" not in text
        assert "123:abc" not in text
