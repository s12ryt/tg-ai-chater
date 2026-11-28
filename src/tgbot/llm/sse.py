"""SSE 串流：事件解析、tool call delta 組裝、帶錯誤遮蔽的串流請求（AC-19.7、D20）。

功能實作位置：
1. events()  : 把 SSE 回應逐行解析成事件 dict，略過 [DONE] 與非 JSON 行
2. ToolCalls : 依 index 累加 tool call 的 id、名稱與參數片段，結束時組成 ToolCall
3. opened()  : 以串流方式送出請求並 yield (response, 起始時間)；連線錯誤轉 LLMError
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Any, AsyncIterator

import httpx

from .types import LLMError, ToolCall

_DONE = "data: [DONE]"


async def events(response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    async for line in response.aiter_lines():
        if not line.startswith("data:") or line.strip() == _DONE:
            continue
        try:
            yield json.loads(line[5:].strip())
        except ValueError:
            continue


class ToolCalls:
    def __init__(self) -> None:
        self._parts: dict[int, list[str]] = {}

    def add(self, index: int, call_id: str = "", name: str = "", fragment: str = "") -> None:
        part = self._parts.setdefault(index, ["", "", ""])
        part[0] = part[0] or call_id
        part[1] = part[1] or name
        part[2] += fragment

    def build(self) -> tuple[ToolCall, ...]:
        calls = []
        for index in sorted(self._parts):
            call_id, name, raw = self._parts[index]
            try:
                arguments = json.loads(raw or "{}")
            except ValueError:
                arguments = {}
            calls.append(
                ToolCall(id=call_id, name=name, arguments=arguments if isinstance(arguments, dict) else {})
            )
        return tuple(calls)


@asynccontextmanager
async def opened(
    client: Any, path: str, payload: dict[str, Any], headers: dict[str, str]
) -> AsyncIterator[tuple[httpx.Response, float]]:
    started = perf_counter()
    try:
        async with client._http.stream(
            "POST", f"{client.base_url}{path}", json=payload, headers=headers, timeout=client.timeout
        ) as response:
            await client._check(response)
            yield response, started
    except httpx.HTTPError as exc:
        raise LLMError(client._mask(f"LLM 連線失敗: {exc}")) from None
