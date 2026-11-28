"""MCP 連線生命週期管理。

功能實作位置：
- McpError            : 連線／呼叫錯誤（AC-4.7 / 4.12）
- ToolInfo            : 遠端工具描述
- McpManager.connect  : 建立連線並列出工具，失敗不污染既有 server（AC-4.7）
- McpManager.disconnect / aclose : 釋放資源（AC-4.8）
- McpManager.call     : 轉送工具呼叫並套用逾時（AC-4.12）
- default_connector   : 真實 MCP SDK 連線（stdio / streamable HTTP）
"""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

from .spec import ServerSpec

DEFAULT_TIMEOUT = 60.0


class McpError(Exception):
    """MCP server 連線或工具呼叫失敗；kind 供上層給出對應的修正建議。"""

    def __init__(self, message: str, *, kind: str = "") -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True, slots=True)
class ToolInfo:
    name: str
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)


class Session(Protocol):
    async def list_tools(self) -> list[ToolInfo]: ...
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any: ...
    async def aclose(self) -> None: ...


Connector = Callable[[ServerSpec], Awaitable[Session]]


async def _shutdown(session: Session) -> None:
    try:
        await session.aclose()
    except Exception:  # 關閉失敗不應阻斷移除
        pass


class McpManager:
    def __init__(self, *, connector: Connector, timeout: float = DEFAULT_TIMEOUT) -> None:
        self._connector = connector
        self._timeout = timeout
        self._sessions: dict[str, Session] = {}
        self._tools: dict[str, tuple[ToolInfo, ...]] = {}

    @property
    def timeout(self) -> float:
        return self._timeout

    async def _guard(self, coro: Awaitable[Any], what: str) -> Any:
        try:
            return await asyncio.wait_for(coro, self._timeout)
        except asyncio.TimeoutError:
            raise McpError(
                f"{what} 逾時（超過 {self._timeout} 秒）", kind="timeout"
            ) from None
        except McpError:
            raise
        except Exception as exc:
            raise McpError(f"{what} 失敗: {exc}") from exc

    async def connect(self, spec: ServerSpec) -> tuple[ToolInfo, ...]:
        session = await self._guard(self._connector(spec), f"連線 MCP server {spec.name!r}")
        try:
            tools = tuple(await self._guard(session.list_tools(), f"讀取 {spec.name!r} 工具清單"))
        except McpError:
            await _shutdown(session)
            raise
        old = self._sessions.get(spec.name)
        if old is not None:
            await _shutdown(old)
        self._sessions[spec.name] = session
        self._tools[spec.name] = tools
        return tools

    async def disconnect(self, name: str) -> bool:
        session = self._sessions.pop(name, None)
        self._tools.pop(name, None)
        if session is None:
            return False
        await _shutdown(session)
        return True

    async def aclose(self) -> None:
        for name in list(self._sessions):
            await self.disconnect(name)

    def server_names(self) -> tuple[str, ...]:
        return tuple(self._sessions)

    def tools_of(self, name: str) -> tuple[ToolInfo, ...]:
        return self._tools.get(name, ())

    async def call(self, server: str, tool: str, arguments: dict[str, Any]) -> Any:
        session = self._sessions.get(server)
        if session is None:
            raise McpError(f"MCP server {server!r} 未連線")
        if tool not in {t.name for t in self._tools.get(server, ())}:
            raise McpError(f"MCP server {server!r} 沒有工具 {tool!r}")
        return await self._guard(session.call_tool(tool, arguments), f"呼叫 {server}/{tool}")


class _SdkSession:
    """把 MCP SDK ClientSession 包成本模組的 Session 介面。"""

    def __init__(self, session: Any, stack: AsyncExitStack) -> None:
        self._session = session
        self._stack = stack

    async def list_tools(self) -> list[ToolInfo]:
        result = await self._session.list_tools()
        return [
            ToolInfo(t.name, t.description or "", dict(t.inputSchema or {}))
            for t in result.tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        result = await self._session.call_tool(name, arguments)
        parts = [getattr(c, "text", None) or "" for c in getattr(result, "content", [])]
        return "\n".join(p for p in parts if p) or "(無輸出)"

    async def aclose(self) -> None:
        await self._stack.aclose()


async def default_connector(spec: ServerSpec) -> Session:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.client.streamable_http import streamablehttp_client

    stack = AsyncExitStack()
    try:
        if spec.transport == "stdio":
            params = StdioServerParameters(
                command=spec.command, args=list(spec.args), env=dict(spec.env) or None
            )
            read, write = await stack.enter_async_context(stdio_client(params))
        else:
            read, write, _ = await stack.enter_async_context(
                streamablehttp_client(spec.url, headers=dict(spec.headers))
            )
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return _SdkSession(session, stack)
    except BaseException:
        await stack.aclose()
        raise
