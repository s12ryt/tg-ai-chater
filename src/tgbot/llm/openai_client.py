"""OpenAI 相容 chat/completions 客戶端（AC-3.3、AC-3.5、AC-3.8、AC-19.1、AC-19.7）。

功能實作位置：
1. encode_messages   ChatMessage + system -> OpenAI messages（含 tool_calls / role=tool）
2. parse_reply       choices[0].message + usage -> LLMReply
3. complete          組 payload、送出、解析、計時；上游沒給 usage 時改用估算（含工具定義）
4. stream            SSE 串流：組裝文字與 tool call delta、記錄首字延遲；400 時退回不帶 stream_options
"""

from __future__ import annotations

import json
from time import perf_counter
from typing import Any, AsyncIterator, Sequence

from .base import BaseClient
from .sse import ToolCalls, events, opened
from .tokens import fill_usage, usage_of
from .types import ChatMessage, LLMError, LLMReply, ToolCall, ToolSpec


class OpenAIClient(BaseClient):
    @staticmethod
    def encode_messages(
        messages: Sequence[ChatMessage], system: str | None = None
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system}] if system else []
        for msg in messages:
            if msg.role == "tool":
                out.append({"role": "tool", "tool_call_id": msg.tool_call_id, "content": msg.content})
                continue
            item: dict[str, Any] = {"role": msg.role, "content": msg.content}
            if msg.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments, ensure_ascii=False),
                        },
                    }
                    for call in msg.tool_calls
                ]
            out.append(item)
        return out

    @staticmethod
    def parse_reply(body: dict[str, Any], *, elapsed: float = 0.0) -> LLMReply:
        choices = body.get("choices") or []
        if not choices:
            return LLMReply()
        message = choices[0].get("message") or {}
        calls: list[ToolCall] = []
        for raw in message.get("tool_calls") or []:
            fn = raw.get("function") or {}
            calls.append(
                ToolCall(
                    id=raw.get("id") or "",
                    name=fn.get("name") or "",
                    arguments=_load_args(fn.get("arguments")),
                )
            )
        prompt, completion = usage_of(body.get("usage"), "prompt_tokens", "completion_tokens")
        return LLMReply(
            text=message.get("content") or "",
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
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self.encode_messages(messages, system),
        }
        if tools:
            payload["tools"] = [tool.to_openai() for tool in tools]
        return payload, {
            "Authorization": f"Bearer {self._api_key}",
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
        body = await self._post("/chat/completions", payload, headers)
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
        reply = None
        for extra in ({"stream": True, "stream_options": {"include_usage": True}}, {"stream": True}):
            try:
                async with opened(self, "/chat/completions", payload | extra, headers) as (response, started):
                    reply = await self.read_stream(events(response), started)
                break
            except LLMError as exc:
                if exc.status != 400 or "stream_options" not in extra:
                    raise
        return fill_usage(reply, messages, tools or (), system)

    @staticmethod
    async def read_stream(chunks: AsyncIterator[dict[str, Any]], started: float) -> LLMReply:
        texts: list[str] = []
        calls = ToolCalls()
        first_at: list[float] = []
        usage: Any = None
        async for chunk in chunks:
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                raw_calls = delta.get("tool_calls") or []
                if (delta.get("content") or raw_calls) and not first_at:
                    first_at.append(perf_counter())
                if delta.get("content"):
                    texts.append(delta["content"])
                for raw in raw_calls:
                    fn = raw.get("function") or {}
                    calls.add(
                        raw.get("index", 0),
                        raw.get("id") or "",
                        fn.get("name") or "",
                        fn.get("arguments") or "",
                    )
        prompt, completion = usage_of(usage, "prompt_tokens", "completion_tokens")
        return LLMReply(
            text="".join(texts),
            tool_calls=calls.build(),
            prompt_tokens=prompt,
            completion_tokens=completion,
            elapsed=perf_counter() - started,
            first_latency=first_at[0] - started if first_at else None,
        )


def _load_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}
