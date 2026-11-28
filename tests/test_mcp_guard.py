"""MCP 工具呼叫層防呆整合測試（AC-11）。"""

from __future__ import annotations

import asyncio

import pytest

from tgbot.mcp.manager import McpError, McpManager, ToolInfo
from tgbot.mcp.registry import ToolRegistry
from tgbot.mcp.spec import normalize_server

SCHEMA = {
    "type": "object",
    "properties": {"path": {"type": "string"}, "depth": {"type": "integer"}},
    "required": ["path"],
}
TOOLS = (
    ToolInfo(name="log", description="show log", input_schema=SCHEMA),
    ToolInfo(name="diff", description="show diff"),
)


class FakeSession:
    def __init__(self, tools, *, boom: str = "", slow: bool = False) -> None:
        self._tools = tools
        self._boom = boom
        self._slow = slow
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self):
        return list(self._tools)

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if self._slow:
            await asyncio.sleep(5)
        if self._boom:
            raise RuntimeError(self._boom)
        return f"ok:{name}"

    async def aclose(self):
        return None


async def build(tools=TOOLS, *, server: str = "git", **kw):
    session = FakeSession(tools, **kw)

    async def connector(spec):
        return session

    mgr = McpManager(connector=connector, timeout=0.05)
    await mgr.connect(normalize_server(server, {"command": "uvx"}))
    return mgr, ToolRegistry(mgr), session


class TestIntrospection:
    async def test_names_are_qualified(self):
        _, reg, _ = await build()
        assert reg.names() == ("mcp__git__log", "mcp__git__diff")

    async def test_schema_of_known_tool(self):
        _, reg, _ = await build()
        assert reg.schema_of("mcp__git__log") == SCHEMA

    async def test_schema_of_tool_without_schema(self):
        _, reg, _ = await build()
        assert reg.schema_of("mcp__git__diff") == {}

    async def test_schema_of_unknown_tool_is_none(self):
        _, reg, _ = await build()
        assert reg.schema_of("mcp__git__zzz") is None

    async def test_manager_exposes_timeout(self):
        mgr, _, _ = await build()
        assert mgr.timeout == 0.05


class TestUnknownTool:
    async def test_lists_available_tools(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__zzzzzzzz", {})
        assert "mcp__git__log" in out
        assert "mcp__git__diff" in out

    async def test_suggests_similar_tool(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__lgo", {})
        assert "原因：" in out
        assert "mcp__git__log" in out

    async def test_three_section_format(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__lgo", {})
        assert out.startswith("問題：")
        assert "怎麼修：" in out

    async def test_not_dispatched(self):
        _, reg, session = await build()
        await reg.call("mcp__git__zzz", {})
        assert session.calls == []


class TestBadName:
    async def test_missing_prefix_explains_format(self):
        _, reg, _ = await build()
        out = await reg.call("git_log", {})
        assert "格式" in out
        assert "mcp__<server>__<tool>" in out

    async def test_missing_separator_explains_format(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git", {})
        assert "mcp__<server>__<tool>" in out

    async def test_includes_real_example(self):
        _, reg, _ = await build()
        out = await reg.call("whatever", {})
        assert "mcp__git__log" in out

    async def test_suggests_similar_even_without_prefix(self):
        _, reg, _ = await build()
        out = await reg.call("mcp_git__log", {})
        assert "最接近的是：mcp__git__log" in out

    async def test_not_dispatched(self):
        _, reg, session = await build()
        await reg.call("git_log", {})
        assert session.calls == []


class TestArguments:
    async def test_non_dict_reports_actual_type(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__log", ["."])
        assert "物件" in out
        assert "array" in out

    async def test_non_dict_lists_required_field(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__log", "oops")
        assert "path" in out

    async def test_non_dict_not_dispatched(self):
        _, reg, session = await build()
        await reg.call("mcp__git__log", 5)
        assert session.calls == []

    async def test_schema_violation_not_dispatched(self):
        _, reg, session = await build()
        await reg.call("mcp__git__log", {"depth": "deep"})
        assert session.calls == []

    async def test_schema_violation_lists_all_problems(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__log", {"depth": "deep"})
        assert "path" in out
        assert "depth" in out
        assert "integer" in out

    async def test_schema_violation_lists_available_fields(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__log", {"depth": 1})
        assert "怎麼修：" in out
        assert "path" in out

    async def test_schema_violation_is_three_section(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__git__log", {})
        assert out.startswith("問題：")
        assert "原因：" in out
        assert "怎麼修：" in out

    async def test_valid_arguments_dispatched(self):
        _, reg, session = await build()
        out = await reg.call("mcp__git__log", {"path": ".", "depth": 2})
        assert out == "ok:log"
        assert session.calls == [("log", {"path": ".", "depth": 2})]

    async def test_tool_without_schema_accepts_anything(self):
        _, reg, session = await build()
        assert await reg.call("mcp__git__diff", {"free": "form"}) == "ok:diff"
        assert session.calls == [("diff", {"free": "form"})]


class TestServerOffline:
    async def test_unconnected_server_lists_connected(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__other__log", {"path": "."})
        assert "未連線" in out
        assert "git" in out

    async def test_unconnected_server_hints_install_command(self):
        _, reg, _ = await build()
        out = await reg.call("mcp__other__log", {"path": "."})
        assert "/mcp add" in out


class TestTimeout:
    async def test_error_carries_timeout_kind(self):
        mgr, _, _ = await build(slow=True)
        with pytest.raises(McpError) as err:
            await mgr.call("git", "log", {"path": "."})
        assert err.value.kind == "timeout"

    async def test_reports_seconds_and_action(self):
        _, reg, _ = await build(slow=True)
        out = await reg.call("mcp__git__log", {"path": "."})
        assert "逾時" in out
        assert "0.05" in out
        assert "縮小" in out

    async def test_plain_error_has_default_kind(self):
        assert McpError("boom").kind == ""


class TestServerError:
    async def test_error_text_preserved(self):
        _, reg, _ = await build(boom="disk on fire")
        out = await reg.call("mcp__git__log", {"path": "."})
        assert "disk on fire" in out
        assert "原因：" in out

    async def test_error_has_fix_section(self):
        _, reg, _ = await build(boom="disk on fire")
        out = await reg.call("mcp__git__log", {"path": "."})
        assert "怎麼修：" in out


class TestNeverRaises:
    @pytest.mark.parametrize(
        "name,args",
        [
            ("", {}),
            ("mcp__", {}),
            ("mcp____", {}),
            ("mcp__git__log", None),
            ("mcp__git__log", 0),
            ("mcp__git__log", [1, 2]),
            ("mcp__git__log", {"path": 1}),
            ("x" * 300, {}),
        ],
    )
    async def test_bad_inputs_return_text(self, name, args):
        _, reg, _ = await build()
        out = await reg.call(name, args)
        assert isinstance(out, str)
        assert out.strip() != ""

    async def test_unexpected_exception_is_contained(self, monkeypatch):
        mgr, reg, _ = await build()

        async def boom(*_a, **_k):
            raise ValueError("internal failure")

        monkeypatch.setattr(mgr, "call", boom)
        out = await reg.call("mcp__git__log", {"path": "."})
        assert "internal failure" in out
        assert out.startswith("問題：")

    async def test_empty_registry_still_readable(self):
        async def connector(spec):
            return FakeSession(())

        mgr = McpManager(connector=connector, timeout=0.05)
        reg = ToolRegistry(mgr)
        out = await reg.call("mcp__git__log", {})
        assert "未連線" in out
        assert out.strip() != ""
