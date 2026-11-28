"""AC-4.1 ~ AC-4.6：MCP server 設定的解析、正規化與驗證。"""

import pytest

from tgbot.mcp.spec import (
    NAME_RE,
    ServerSpec,
    SpecError,
    normalize_server,
    parse_servers,
)


class TestNormalizeStdio:
    def test_command_only_becomes_stdio(self):
        spec = normalize_server("git", {"command": "uvx"})
        assert spec.name == "git"
        assert spec.command == "uvx"
        assert spec.transport == "stdio"
        assert spec.url is None

    def test_args_coerced_to_tuple_of_str(self):
        spec = normalize_server("git", {"command": "uvx", "args": ["mcp", 7, 1.5]})
        assert spec.args == ("mcp", "7", "1.5")

    def test_missing_args_defaults_empty(self):
        assert normalize_server("git", {"command": "uvx"}).args == ()

    def test_args_must_be_sequence(self):
        with pytest.raises(SpecError, match="args"):
            normalize_server("git", {"command": "uvx", "args": "mcp"})

    def test_env_values_coerced_to_str_dict(self):
        spec = normalize_server("git", {"command": "uvx", "env": {"PORT": 8080}})
        assert spec.env == {"PORT": "8080"}
        assert isinstance(spec.env, dict)

    def test_missing_env_defaults_empty_dict(self):
        spec = normalize_server("git", {"command": "uvx"})
        assert spec.env == {}

    def test_env_must_be_mapping(self):
        with pytest.raises(SpecError, match="env"):
            normalize_server("git", {"command": "uvx", "env": ["A=1"]})

    def test_blank_command_rejected(self):
        with pytest.raises(SpecError):
            normalize_server("git", {"command": "   "})


class TestNormalizeRemote:
    def test_url_only_becomes_remote(self):
        spec = normalize_server("api", {"url": "https://example.com/sse"})
        assert spec.transport == "remote"
        assert spec.url == "https://example.com/sse"
        assert spec.command is None

    def test_headers_coerced_to_str_dict(self):
        spec = normalize_server(
            "api", {"url": "https://example.com/sse", "headers": {"X-N": 1}}
        )
        assert spec.headers == {"X-N": "1"}

    def test_headers_must_be_mapping(self):
        with pytest.raises(SpecError, match="headers"):
            normalize_server("api", {"url": "https://x.com", "headers": "a"})

    def test_non_http_url_rejected(self):
        with pytest.raises(SpecError, match="http"):
            normalize_server("api", {"url": "ftp://example.com"})


class TestTransportExclusivity:
    def test_neither_command_nor_url_rejected(self):
        with pytest.raises(SpecError, match="command"):
            normalize_server("x", {})

    def test_both_command_and_url_rejected(self):
        with pytest.raises(SpecError, match="同時"):
            normalize_server("x", {"command": "uvx", "url": "https://x.com"})


class TestNameValidation:
    def test_name_regex_accepts_safe_chars(self):
        assert NAME_RE.match("a-b_c.1")

    @pytest.mark.parametrize("bad", ["", "a b", "a/b", "a:b", "x" * 65, "中文"])
    def test_invalid_names_rejected(self, bad):
        with pytest.raises(SpecError, match="名稱"):
            normalize_server(bad, {"command": "uvx"})

    def test_name_is_stripped(self):
        assert normalize_server("  git  ", {"command": "uvx"}).name == "git"


class TestParseServers:
    def test_standard_mcp_servers_block_single(self):
        specs = parse_servers({"mcpServers": {"git": {"command": "uvx"}}})
        assert [s.name for s in specs] == ["git"]

    def test_standard_mcp_servers_block_multiple_keeps_order(self):
        specs = parse_servers(
            {
                "mcpServers": {
                    "git": {"command": "uvx"},
                    "api": {"url": "https://x.com/sse"},
                }
            }
        )
        assert [s.name for s in specs] == ["git", "api"]
        assert [s.transport for s in specs] == ["stdio", "remote"]

    def test_plain_name_to_config_mapping(self):
        specs = parse_servers({"fs": {"command": "npx", "args": ["-y", "pkg"]}})
        assert [s.name for s in specs] == ["fs"]

    def test_bare_config_infers_name_from_first_non_flag_arg(self):
        specs = parse_servers(
            {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-git", "/t"]}
        )
        assert [s.name for s in specs] == ["server-git"]

    def test_bare_config_without_args_infers_name_from_command(self):
        specs = parse_servers({"command": "/usr/bin/docker"})
        assert [s.name for s in specs] == ["docker"]

    def test_explicit_name_key_wins_over_inference(self):
        specs = parse_servers({"name": "mine", "command": "npx", "args": ["pkg"]})
        assert [s.name for s in specs] == ["mine"]

    def test_mapping_key_wins_over_inner_name_key(self):
        specs = parse_servers({"mcpServers": {"outer": {"name": "inner", "command": "uvx"}}})
        assert [s.name for s in specs] == ["outer"]

    def test_json_string_is_accepted(self):
        specs = parse_servers('{"mcpServers": {"git": {"command": "uvx"}}}')
        assert [s.name for s in specs] == ["git"]

    def test_json_embedded_in_natural_language_and_code_fence(self):
        text = (
            "幫我裝這個 mcp 喔\n"
            "```json\n"
            '{"mcpServers": {"git": {"command": "uvx", "args": ["mcp-server-git"]}}}\n'
            "```\n"
            "謝謝"
        )
        specs = parse_servers(text)
        assert specs[0].name == "git"
        assert specs[0].args == ("mcp-server-git",)

    def test_empty_input_rejected(self):
        with pytest.raises(SpecError):
            parse_servers("   ")

    def test_text_without_json_rejected(self):
        with pytest.raises(SpecError, match="JSON"):
            parse_servers("幫我安裝那個 git 的 mcp")

    def test_broken_json_rejected(self):
        with pytest.raises(SpecError, match="JSON"):
            parse_servers('{"mcpServers": {"git": }}')

    def test_non_object_json_rejected(self):
        with pytest.raises(SpecError):
            parse_servers("[1, 2, 3]")

    def test_empty_mcp_servers_block_rejected(self):
        with pytest.raises(SpecError):
            parse_servers({"mcpServers": {}})

    def test_server_config_must_be_object(self):
        with pytest.raises(SpecError, match="git"):
            parse_servers({"mcpServers": {"git": "uvx"}})

    def test_one_bad_server_reports_its_name(self):
        with pytest.raises(SpecError, match="api"):
            parse_servers(
                {"mcpServers": {"git": {"command": "uvx"}, "api": {"url": "ftp://x"}}}
            )


class TestRoundTrip:
    def test_to_config_round_trips_through_normalize(self):
        spec = normalize_server(
            "git", {"command": "uvx", "args": ["a"], "env": {"K": "V"}}
        )
        again = normalize_server(spec.name, spec.to_config())
        assert again == spec

    def test_remote_to_config_round_trips(self):
        spec = normalize_server(
            "api", {"url": "https://x.com/sse", "headers": {"A": "B"}}
        )
        assert normalize_server("api", spec.to_config()) == spec

    def test_to_config_omits_unused_transport_keys(self):
        cfg = normalize_server("git", {"command": "uvx"}).to_config()
        assert "url" not in cfg and "headers" not in cfg

    def test_spec_is_immutable(self):
        spec = normalize_server("git", {"command": "uvx"})
        with pytest.raises(Exception):
            spec.name = "other"  # type: ignore[misc]

    def test_spec_type_exported(self):
        assert isinstance(normalize_server("git", {"command": "uvx"}), ServerSpec)
