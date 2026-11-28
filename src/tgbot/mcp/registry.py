"""MCP 工具聚合為 LLM function calling 清單，並在呼叫前做防呆。

功能實作位置：
- ToolRegistry.specs / names / schema_of : 工具清單與 schema 查詢（AC-4.10、AC-11.1）
- ToolRegistry.owns                      : 判斷限定名是否屬於 MCP（AC-4.9）
- ToolRegistry.call                      : 名稱與參數防呆後分派（AC-11.1 ~ 11.8）
- _bad_name / _missing / _recover        : 三段式診斷訊息（AC-11.2 / 11.5 / 11.6）

名稱或參數任一不合法時一律不送出呼叫，並回傳三段式字串而非拋例外。
"""

from __future__ import annotations

from typing import Any

from ..core.errors import detail, listing, not_found, suggest
from ..llm import ToolSpec
from .manager import McpError, McpManager, ToolInfo
from .validate import field_names, kind_of, required_names, validate_arguments

PREFIX = "mcp__"
SEP = "__"
_FORMAT = f"{PREFIX}<server>{SEP}<tool>"
_JOIN = "、"


class ToolRegistry:
    def __init__(self, manager: McpManager) -> None:
        self._manager = manager

    def owns(self, name: str) -> bool:
        return name.startswith(PREFIX) and SEP in name[len(PREFIX) :]

    def _index(self) -> dict[str, ToolInfo]:
        return {
            f"{PREFIX}{server}{SEP}{tool.name}": tool
            for server in self._manager.server_names()
            for tool in self._manager.tools_of(server)
        }

    def names(self) -> tuple[str, ...]:
        return tuple(self._index())

    def schema_of(self, name: str) -> dict[str, Any] | None:
        tool = self._index().get(name)
        return None if tool is None else tool.input_schema

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name=qname,
                description=tool.description,
                parameters=tool.input_schema or None,
            )
            for qname, tool in self._index().items()
        ]

    def _fields_hint(self, schema: Any) -> str:
        fields = field_names(schema)
        if not fields:
            return "該工具沒有宣告參數欄位，傳入空物件 {} 即可。"
        lines = [f"可用欄位：{listing(fields)}"]
        required = required_names(schema)
        if required:
            lines.append(f"必填欄位：{_JOIN.join(required)}")
        return "\n".join(lines)

    def _bad_name(self, name: str, index: dict[str, ToolInfo]) -> str:
        example = next(iter(index), "")
        cause = f"限定名必須是 {_FORMAT} 三段式"
        if example:
            cause += f"，例如 {example}"
        hits = suggest(name, index)
        fix = [f"最接近的是：{_JOIN.join(hits)}"] if hits else []
        fix.append(f"可用的工具：{listing(index, empty='尚未安裝任何 MCP server')}")
        return detail(f"工具名稱 {name!r} 格式不正確", cause=cause, fix="\n".join(fix))

    def _missing(self, name: str, server: str, index: dict[str, ToolInfo]) -> str:
        connected = self._manager.server_names()
        if server not in connected:
            return detail(
                f"MCP server {server!r} 未連線",
                cause=f"工具 {name!r} 需要先安裝並連線該 server",
                fix=f"目前已連線：{listing(connected, empty='尚未安裝任何 MCP server')}\n"
                "用 /mcp add <JSON> 安裝後再試。",
            )
        return not_found("工具", name, index)

    def _recover(self, exc: McpError) -> str:
        if exc.kind == "timeout":
            return (
                f"單次呼叫上限為 {self._manager.timeout} 秒，"
                "請縮小查詢範圍（減少筆數、縮短路徑）後重試。"
            )
        return "確認參數符合該工具要求；若是 server 環境問題，請用 /mcp remove 後重新安裝。"

    async def _dispatch(self, name: str, arguments: Any) -> str:
        index = self._index()
        if not self.owns(name):
            return self._bad_name(name, index)
        server, _, tool = name[len(PREFIX) :].partition(SEP)
        if name not in index:
            return self._missing(name, server, index)
        schema = index[name].input_schema
        if not isinstance(arguments, dict):
            return detail(
                f"工具 {name!r} 的參數必須是物件（JSON object）",
                cause=f"實際收到 {kind_of(arguments)}",
                fix=self._fields_hint(schema),
            )
        problems = validate_arguments(schema, arguments)
        if problems:
            return detail(
                f"工具 {name!r} 的參數不符合規格，已阻止呼叫",
                cause="\n".join(f"- {line}" for line in problems),
                fix=self._fields_hint(schema),
            )
        return str(await self._manager.call(server, tool, arguments))

    async def call(self, name: str, arguments: Any) -> str:
        try:
            return await self._dispatch(name, arguments)
        except McpError as exc:
            return detail(
                f"工具 {name!r} 執行失敗", cause=str(exc), fix=self._recover(exc)
            )
        except Exception as exc:  # 最後防線：AC-11.8 保證永不拋出
            return detail(
                f"工具 {name!r} 執行時發生未預期錯誤",
                cause=f"{type(exc).__name__}: {exc}",
                fix="請改用其他工具或稍後重試；若持續發生請回報這段訊息。",
            )
