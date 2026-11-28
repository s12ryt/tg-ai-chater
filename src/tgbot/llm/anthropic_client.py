"""Anthropic messages 客戶端（AC-3.4、AC-3.5、AC-19.1、AC-19.7）。

功能實作位置：
1. encode_messages   拆出 system、tool_use / tool_result 區塊，合併相鄰 tool_result
2. parse_reply       content 陣列 + usage -> LLMReply
3. complete          組 payload、送出、解析、計時；上游沒給 usage 時改用估算（含工具定義）
4. stream            SSE 串流：組裝文字、tool_use 與參數片段、記錄首字延遲
"""

from __future__ import annotations

from time import perf_counter
from typing import Any, AsyncIterator, Sequence

from .base import BaseClient
from .sse import ToolCalls, events, opened
from .tokens import fill_usage, usage_of
from .types import ChatMessage, LLMReply, ToolCall, ToolSpec

API_VERSION = "2023-06-01"
MAX_TOKENS = 4096


class AnthropicClient(BaseClient):
    @staticmethod
    def encode_messages(
        messages: Sequence[ChatMessage], system: str | None = None
    ) -> tuple[str, list[dict[str, Any]]]:
        systems: list[str] = [system] if system else []
        out: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    systems.append(msg.content)
                continue
            if msg.role == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": msg.tool_call_id,
                    "content": msg.content,
                }
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
                continue
            if msg.tool_calls:
                blocks: list[dict[str, Any]] = []
                if msg.content:
                    blocks.append({"type": "text", "text": msg.content})
                blocks.extend(
                    {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
                    for call in msg.tool_calls
                )
                out.append({"role": msg.role, "content": blocks})
            else:
                out.append({"role": msg.role, "content": msg.content})
        return "\n\n".join(systems), out

    @staticmethod
    def parse_reply(body: dict[str, Any], *, elapsed: float = 0.0) -> LLMReply:
        texts: list[str] = []
        calls: list[ToolCall] = []
        for block in body.get("content") or []:
            kind = block.get("type")
            if kind == "text":
                texts.append(block.get("text") or "")
            elif kind == "tool_use":
                args = block.get("input")
                calls.append(
                    ToolCall(
                        id=block.get("id") or "",
                        name=block.get("name") or "",
                        arguments=args if isinstance(args, dict) else {},
                    )
                )
        prompt, completion = usage_of(body.get("usage"), "input_tokens", "output_tokens")
        return LLMReply(
            text="\n".join(texts),
            tool_calls=tuple(calls),
            prompt_tokens=prompt if completion is not None else None,
            completion_tokens=completion if prompt is not None else None,
            elapsed=elapsed,
        )

    def _request(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolSpec] | None,
        system: str | None,
    ) -> tuple[dict[str, Any], dict[str, str]]:
        system_text, encoded = self.encode_messages(messages, system)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": encoded,
            "max_tokens": MAX_TOKENS,
        }
        if system_text:
            payload["system"] = system_text
        if tools:
            payload["tools"] = [tool.to_anthropic() for tool in tools]
        return payload, {
            "x-api-key": self._api_key,
            "anthropic-version": API_VERSION,
            "Content-Type": "application/json",
        }

    async def complete(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolSpec] | None = None,
        *,
        system: str | None = None,
    ) -> LLMReply:
        payload, headers = self._request(messages, tools, system)
        started = perf_counter()
        body = await self._post("/messages", payload, headers)
        reply = self.parse_reply(body, elapsed=perf_counter() - started)
        return fill_usage(reply, messages, tools or (), system)

    async def stream(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[ToolSpec] | None = None,
        *,
        system: str | None = None,
    ) -> LLMReply:
        payload, headers = self._request(messages, tools, system)
        async with opened(self, "/messages", payload | {"stream": True}, headers) as (response, started):
            reply = await self.read_stream(events(response), started)
        return fill_usage(reply, messages, tools or (), system)

    @staticmethod
    async def read_stream(stream: AsyncIterator[dict[str, Any]], started: float) -> LLMReply:
        blocks: dict[int, str] = {}
        calls = ToolCalls()
        first_at: list[float] = []
        usage: dict[str, Any] = {}
        async for event in stream:
            kind = event.get("type")
            index = event.get("index", 0)
            delta = event.get("delta") or {}
            if kind == "message_start":
                usage.update((event.get("message") or {}).get("usage") or {})
            elif kind == "content_block_start":
                block = event.get("content_block") or {}
                if block.get("type") == "tool_use":
                    calls.add(index, block.get("id") or "", block.get("name") or "")
                    first_at or first_at.append(perf_counter())
            elif kind == "content_block_delta" and delta.get("type") in ("text_delta", "input_json_delta"):
                first_at or first_at.append(perf_counter())
                if delta["type"] == "text_delta":
                    blocks[index] = blocks.get(index, "") + (delta.get("text") or "")
                else:
                    calls.add(index, fragment=delta.get("partial_json") or "")
            elif kind == "message_delta":
                usage.update(event.get("usage") or {})
        prompt, completion = usage_of(usage, "input_tokens", "output_tokens")
        return LLMReply(
            text="\n".join(blocks[i] for i in sorted(blocks)),
            tool_calls=calls.build(),
            prompt_tokens=prompt,
            completion_tokens=completion,
            elapsed=perf_counter() - started,
            first_latency=first_at[0] - started if first_at else None,
        )
