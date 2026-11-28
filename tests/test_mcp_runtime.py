"""AC-4.7 ~ AC-4.12：MCP 連線生命週期與動態工具聚合。"""

import asyncio

import pytest

from tgbot.llm import ToolSpec
from tgbot.mcp.manager import McpError, McpManager, ToolInfo
from tgbot.mcp.registry import ToolRegistry
from tgbot.mcp.spec import normalize_server


class FakeSession:
    def __init__(self, tools, *, fail_call=None, delay=0.0):
        self._tools = tools
        self._fail_call = fail_call
        self._delay = delay
        self.closed = False
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self):
        return self._tools

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._fail_call:
            raise RuntimeError(self._fail_call)
        return f"ok:{name}:{sorted(arguments)}"

    async def aclose(self):
        self.closed = True


def tool(name, desc="d", schema=None):
    return ToolInfo(name=name, description=desc, input_schema=schema or {})


def make_connector(mapping):
    async def connector(spec):
        value = mapping[spec.name]
        if isinstance(value, Exception):
            raise value
        return value

    return connector


STDIO = normalize_server("git", {"command": "uvx"})
REMOTE = normalize_server("api", {"url": "https://x.com/sse"})


class TestConnect:
    async def test_connect_returns_tools(self):
        session = FakeSession([tool("commit"), tool("log")])
        mgr = McpManager(connector=make_connector({"git": session}))
        names = await mgr.connect(STDIO)
        assert [t.name for t in names] == ["commit", "log"]
        assert mgr.server_names() == ("git",)

    async def test_connect_remote_server(self):
        mgr = McpManager(connector=make_connector({"api": FakeSession([tool("get")])}))
        await mgr.connect(REMOTE)
        assert mgr.server_names() == ("api",)

    async def test_failed_connect_raises_mcp_error_with_name(self):
        mgr = McpManager(connector=make_connector({"git": RuntimeError("boom")}))
        with pytest.raises(McpError, match="git"):
            await mgr.connect(STDIO)

    async def test_failed_connect_keeps_original_cause_text(self):
        mgr = McpManager(connector=make_connector({"git": RuntimeError("boom")}))
        with pytest.raises(McpError, match="boom"):
            await mgr.connect(STDIO)

    async def test_failed_connect_does_not_pollute_existing_servers(self):
        good = FakeSession([tool("commit")])
        mgr = McpManager(
            connector=make_connector({"git": good, "api": RuntimeError("down")})
        )
        await mgr.connect(STDIO)
        with pytest.raises(McpError):
            await mgr.connect(REMOTE)
        assert mgr.server_names() == ("git",)
        assert [t.name for t in mgr.tools_of("git")] == ["commit"]
        assert good.closed is False

    async def test_reconnect_same_name_closes_previous_session(self):
        first = FakeSession([tool("a")])
        second = FakeSession([tool("b")])
        order = iter([first, second])

        async def connector(spec):
            return next(order)

        mgr = McpManager(connector=connector)
        await mgr.connect(STDIO)
        await mgr.connect(STDIO)
        assert first.closed is True
        assert [t.name for t in mgr.tools_of("git")] == ["b"]

    async def test_connect_timeout_reported_as_mcp_error(self):
        async def connector(spec):
            await asyncio.sleep(1)

        mgr = McpManager(connector=connector, timeout=0.01)
        with pytest.raises(McpError, match="逾時"):
            await mgr.connect(STDIO)

    async def test_connect_timeout_leaves_no_server(self):
        async def connector(spec):
            await asyncio.sleep(1)

        mgr = McpManager(connector=connector, timeout=0.01)
        with pytest.raises(McpError):
            await mgr.connect(STDIO)
        assert mgr.server_names() == ()


class TestDisconnect:
    async def test_disconnect_releases_session_and_removes_tools(self):
        session = FakeSession([tool("commit")])
        mgr = McpManager(connector=make_connector({"git": session}))
        await mgr.connect(STDIO)
        assert await mgr.disconnect("git") is True
        assert session.closed is True
        assert mgr.server_names() == ()
        assert mgr.tools_of("git") == ()

    async def test_disconnect_unknown_returns_false(self):
        mgr = McpManager(connector=make_connector({}))
        assert await mgr.disconnect("nope") is False

    async def test_disconnect_swallows_close_error_but_removes_server(self):
        class Bad(FakeSession):
            async def aclose(self):
                raise RuntimeError("close failed")

        mgr = McpManager(connector=make_connector({"git": Bad([tool("a")])}))
        await mgr.connect(STDIO)
        assert await mgr.disconnect("git") is True
        assert mgr.server_names() == ()

    async def test_aclose_releases_all(self):
        a = FakeSession([tool("a")])
        b = FakeSession([tool("b")])
        mgr = McpManager(connector=make_connector({"git": a, "api": b}))
        await mgr.connect(STDIO)
        await mgr.connect(REMOTE)
        await mgr.aclose()
        assert (a.closed, b.closed) == (True, True)
        assert mgr.server_names() == ()

    async def test_aclose_is_idempotent(self):
        mgr = McpManager(connector=make_connector({"git": FakeSession([tool("a")])}))
        await mgr.connect(STDIO)
        await mgr.aclose()
        await mgr.aclose()


class TestCallTool:
    async def test_call_routes_to_session(self):
        session = FakeSession([tool("commit")])
        mgr = McpManager(connector=make_connector({"git": session}))
        await mgr.connect(STDIO)
        out = await mgr.call("git", "commit", {"msg": "hi"})
        assert out == "ok:commit:['msg']"
        assert session.calls == [("commit", {"msg": "hi"})]

    async def test_call_unknown_server_raises_mcp_error(self):
        mgr = McpManager(connector=make_connector({}))
        with pytest.raises(McpError, match="nope"):
            await mgr.call("nope", "t", {})

    async def test_call_unknown_tool_raises_mcp_error(self):
        mgr = McpManager(connector=make_connector({"git": FakeSession([tool("a")])}))
        await mgr.connect(STDIO)
        with pytest.raises(McpError, match="zzz"):
            await mgr.call("git", "zzz", {})

    async def test_call_timeout_raises_mcp_error(self):
        session = FakeSession([tool("slow")], delay=1)
        mgr = McpManager(connector=make_connector({"git": session}), timeout=0.01)
        await mgr.connect(STDIO)
        with pytest.raises(McpError, match="逾時"):
            await mgr.call("git", "slow", {})

    async def test_call_failure_wrapped_with_original_message(self):
        session = FakeSession([tool("a")], fail_call="upstream exploded")
        mgr = McpManager(connector=make_connector({"git": session}))
        await mgr.connect(STDIO)
        with pytest.raises(McpError, match="upstream exploded"):
            await mgr.call("git", "a", {})


class TestRegistry:
    async def _hub(self, mapping, **kw):
        mgr = McpManager(connector=make_connector(mapping), **kw)
        return mgr, ToolRegistry(mgr)

    async def test_specs_are_namespaced(self):
        mgr, reg = await self._hub({"git": FakeSession([tool("commit")])})
        await mgr.connect(STDIO)
        assert [s.name for s in reg.specs()] == ["mcp__git__commit"]

    async def test_specs_return_toolspec_instances_with_schema(self):
        schema = {"type": "object", "properties": {"m": {"type": "string"}}}
        mgr, reg = await self._hub({"git": FakeSession([tool("c", "desc", schema)])})
        await mgr.connect(STDIO)
        spec = reg.specs()[0]
        assert isinstance(spec, ToolSpec)
        assert spec.description == "desc"
        assert spec.to_openai()["function"]["parameters"] == schema

    async def test_same_tool_name_on_two_servers_does_not_collide(self):
        mgr, reg = await self._hub(
            {"git": FakeSession([tool("run")]), "api": FakeSession([tool("run")])}
        )
        await mgr.connect(STDIO)
        await mgr.connect(REMOTE)
        assert sorted(s.name for s in reg.specs()) == ["mcp__api__run", "mcp__git__run"]

    async def test_specs_empty_when_nothing_connected(self):
        _, reg = await self._hub({})
        assert reg.specs() == []

    async def test_specs_drop_after_disconnect(self):
        mgr, reg = await self._hub({"git": FakeSession([tool("c")])})
        await mgr.connect(STDIO)
        await mgr.disconnect("git")
        assert reg.specs() == []

    async def test_call_dispatches_by_qualified_name(self):
        session = FakeSession([tool("commit")])
        mgr, reg = await self._hub({"git": session})
        await mgr.connect(STDIO)
        assert await reg.call("mcp__git__commit", {"msg": "x"}) == "ok:commit:['msg']"

    async def test_call_unknown_tool_returns_readable_text(self):
        _, reg = await self._hub({})
        out = await reg.call("mcp__git__nope", {})
        assert "mcp__git__nope" in out
        assert "工具" in out

    async def test_call_malformed_name_returns_readable_text(self):
        _, reg = await self._hub({})
        assert "工具" in await reg.call("not_a_mcp_tool", {})

    async def test_call_error_returned_as_text_not_raised(self):
        session = FakeSession([tool("a")], fail_call="kaboom")
        mgr, reg = await self._hub({"git": session})
        await mgr.connect(STDIO)
        out = await reg.call("mcp__git__a", {})
        assert "kaboom" in out

    async def test_call_timeout_returned_as_text(self):
        session = FakeSession([tool("slow")], delay=1)
        mgr, reg = await self._hub({"git": session}, timeout=0.01)
        await mgr.connect(STDIO)
        assert "逾時" in await reg.call("mcp__git__slow", {})

    async def test_owns_identifies_namespaced_names(self):
        _, reg = await self._hub({})
        assert reg.owns("mcp__git__a") is True
        assert reg.owns("local_tool") is False

    async def test_non_dict_arguments_reported_as_text(self):
        mgr, reg = await self._hub({"git": FakeSession([tool("a")])})
        await mgr.connect(STDIO)
        assert "參數" in await reg.call("mcp__git__a", "oops")
