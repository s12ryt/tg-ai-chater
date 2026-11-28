"""MCP server 設定正規化。

功能實作位置：
- SpecError                : 設定錯誤（AC-4.3 / 4.4 / 4.6、AC-13.1 / 13.2）
- ServerSpec               : 不可變設定物件 + to_config()（AC-4.5）
- _check_name()            : 名稱規則與不合法原因（AC-13.2）
- normalize_server()       : 單一 server 正規化與驗證（AC-4.2 ~ 4.6）
- parse_servers()          : 多格式輸入解析，含自然語言夾帶 JSON（AC-4.1 / 4.2）
- _extract_json()          : 從任意文字抽出第一個 JSON 物件
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from ..core.errors import detail, listing
from .validate import kind_of

NAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")
_BAD_CHAR_RE = re.compile(r"[^a-zA-Z0-9_.-]")
_TRANSPORT_KEYS = ("command", "url")
STDIO_EXAMPLE = '{"mcpServers": {"git": {"command": "uvx", "args": ["mcp-server-git"]}}}'
REMOTE_EXAMPLE = '{"mcpServers": {"api": {"url": "https://example.com/mcp"}}}'
_TEMPLATE = f"本機（stdio）：\n{STDIO_EXAMPLE}\n遠端（HTTP）：\n{REMOTE_EXAMPLE}"


class SpecError(Exception):
    """MCP server 設定無效。"""


@dataclass(frozen=True, slots=True)
class ServerSpec:
    name: str
    transport: str
    command: str | None = None
    args: tuple[str, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)

    def to_config(self) -> dict[str, Any]:
        if self.transport == "stdio":
            return {"command": self.command, "args": list(self.args), "env": dict(self.env)}
        return {"url": self.url, "headers": dict(self.headers)}


def _str_map(value: Any, label: str) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise SpecError(
            detail(
                f"{label} 必須是物件（key/value 對應）",
                cause=f"實際收到 {kind_of(value)}",
                fix=f'改成 "{label}": {{"KEY": "VALUE"}}',
            )
        )
    return {str(k): str(v) for k, v in value.items()}


def _str_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise SpecError(
            detail(
                "args 必須是陣列",
                cause=f"實際收到 {kind_of(value)}",
                fix='改成 "args": ["mcp-server-git", "--repo", "."]',
            )
        )
    return tuple(str(v) for v in value)


def _check_name(raw: Any) -> str:
    clean = str(raw).strip()
    if NAME_RE.match(clean):
        return clean
    if not clean:
        cause = "名稱為空"
    elif len(clean) > 64:
        cause = f"名稱長度 {len(clean)} 字，超過上限 64 字"
    else:
        bad = sorted(set(_BAD_CHAR_RE.findall(clean)))
        cause = f"含不允許的字元：{listing(bad)}"
    hint = _BAD_CHAR_RE.sub("_", clean)[:64].strip("_") or "my-server"
    raise SpecError(
        detail(
            f"server 名稱不合法：{clean!r}",
            cause=cause,
            fix=f"只允許英數與 _ . -（最多 64 字），例如 {hint!r}",
        )
    )


def normalize_server(name: Any, config: Any) -> ServerSpec:
    clean = _check_name(name)
    if not isinstance(config, Mapping):
        raise SpecError(
            detail(
                f"server {clean!r} 的設定必須是物件",
                cause=f"實際收到 {kind_of(config)}",
                fix=f"格式範例：\n{_TEMPLATE}",
            )
        )

    command = config.get("command")
    url = config.get("url")
    has = [k for k in _TRANSPORT_KEYS if str(config.get(k) or "").strip()]
    if len(has) == 2:
        raise SpecError(
            detail(
                f"server {clean!r} 不可同時提供 command 與 url",
                cause="command 代表本機 stdio、url 代表遠端 HTTP，只能選一種",
                fix=f"刪掉其中一個欄位：\n{_TEMPLATE}",
            )
        )
    if not has:
        raise SpecError(
            detail(
                f"server {clean!r} 沒有指定連線方式",
                cause="缺少 command（本機）與 url（遠端），兩者必須有一個",
                fix=f"補上其中一個：\n{_TEMPLATE}",
            )
        )

    if has[0] == "command":
        return ServerSpec(
            name=clean,
            transport="stdio",
            command=str(command).strip(),
            args=_str_tuple(config.get("args")),
            env=_str_map(config.get("env"), "env"),
        )

    target = str(url).strip()
    if not target.lower().startswith(("http://", "https://")):
        raise SpecError(
            detail(
                f"server {clean!r} 的 url 不是合法網址",
                cause=f"實際收到 {target!r}，缺少 http:// 或 https:// 前綴",
                fix=f"改成 https 網址：\n{REMOTE_EXAMPLE}",
            )
        )
    return ServerSpec(
        name=clean,
        transport="remote",
        url=target,
        headers=_str_map(config.get("headers"), "headers"),
    )


def _extract_json(text: str) -> Any:
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    raise SpecError(
        detail(
            "找不到可解析的 JSON 設定",
            cause="訊息裡沒有成對且合法的 JSON 物件",
            fix=f"貼上這種格式（可直接複製修改）：\n{_TEMPLATE}",
        )
    )


def _infer_name(config: Mapping[str, Any]) -> str:
    explicit = str(config.get("name") or "").strip()
    if explicit:
        return explicit
    for arg in _str_tuple(config.get("args")):
        if not arg.startswith("-"):
            return arg.rstrip("/").split("/")[-1]
    command = str(config.get("command") or config.get("url") or "").strip()
    return command.rstrip("/").replace("\\", "/").split("/")[-1]


def parse_servers(payload: Any) -> list[ServerSpec]:
    if isinstance(payload, str):
        if not payload.strip():
            raise SpecError(
                detail(
                    "設定內容為空",
                    cause="沒有收到任何設定文字",
                    fix=f"貼上 JSON 設定：\n{_TEMPLATE}",
                )
            )
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            payload = _extract_json(payload)

    if not isinstance(payload, Mapping):
        raise SpecError(
            detail(
                "設定必須是 JSON 物件",
                cause=f"實際收到 {kind_of(payload)}",
                fix=f"最外層要用大括號包起來：\n{_TEMPLATE}",
            )
        )

    block = payload.get("mcpServers")
    if isinstance(block, Mapping):
        if not block:
            raise SpecError(
                detail(
                    "mcpServers 裡沒有任何 server",
                    cause="mcpServers 是空物件",
                    fix=f"至少填一個 server：\n{_TEMPLATE}",
                )
            )
        return [normalize_server(n, c) for n, c in block.items()]
    if block is not None:
        raise SpecError(
            detail(
                "mcpServers 必須是物件",
                cause=f"實際收到 {kind_of(block)}",
                fix=f"格式範例：\n{_TEMPLATE}",
            )
        )

    if any(k in payload for k in _TRANSPORT_KEYS):
        return [normalize_server(_infer_name(payload), payload)]

    if not payload:
        raise SpecError(
            detail(
                "設定內容為空",
                cause="JSON 物件裡沒有任何欄位",
                fix=f"格式範例：\n{_TEMPLATE}",
            )
        )
    return [normalize_server(n, c) for n, c in payload.items()]
