"""無依賴 token 估算與 usage 解析（AC-19.1、AC-19.2、D17、D19）。

功能實作位置：
1. estimate_text    CJK 逐字、英數逐詞、符號折半的啟發式字數
2. estimate_json    物件序列化後以 estimate_text 計
3. estimate_request system + 訊息（含 tool call / result）+ 工具定義的總和
4. usage_of         從上游 usage 取兩個計數，缺漏或非非負整數回 None
5. fill_usage       上游沒給完整 usage 時補估算值並標記
"""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

from .types import ChatMessage, LLMReply, ToolSpec

PER_MESSAGE = 4
PER_TOOL = 8
_CJK = re.compile(r"[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]")
_WORD = re.compile(r"[A-Za-z0-9]+")
_SYMBOL = re.compile(r"[^\sA-Za-z0-9\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]")


def estimate_text(text: str) -> int:
    if not text:
        return 0
    cjk = len(_CJK.findall(text))
    rest = _CJK.sub(" ", text)
    words = sum(max(1, (len(word) + 2) // 4) for word in _WORD.findall(rest))
    return cjk + words + (len(_SYMBOL.findall(rest)) + 1) // 2


def estimate_json(value: Any) -> int:
    return estimate_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def estimate_request(
    system: str, messages: Sequence[ChatMessage], tools: Sequence[ToolSpec] = ()
) -> int:
    total = estimate_text(system) + (PER_MESSAGE if system else 0)
    total += sum(
        PER_TOOL + estimate_text(tool.name) + estimate_text(tool.description) + estimate_json(tool.schema)
        for tool in tools
    )
    for msg in messages:
        total += PER_MESSAGE + estimate_text(msg.content)
        for call in msg.tool_calls:
            total += PER_MESSAGE + estimate_text(call.name) + estimate_json(call.arguments)
    return total


def usage_of(raw: Any, prompt_key: str, completion_key: str) -> tuple[int | None, int | None]:
    data = raw if isinstance(raw, dict) else {}

    def pick(key: str) -> int | None:
        value = data.get(key)
        ok = isinstance(value, int) and not isinstance(value, bool) and value >= 0
        return value if ok else None

    prompt, completion = pick(prompt_key), pick(completion_key)
    return (prompt, completion) if prompt is not None and completion is not None else (None, None)


def fill_usage(
    reply: LLMReply,
    messages: Sequence[ChatMessage],
    tools: Sequence[ToolSpec] = (),
    system: str | None = None,
) -> LLMReply:
    if reply.prompt_tokens is not None:
        return reply
    return LLMReply(
        text=reply.text,
        tool_calls=reply.tool_calls,
        prompt_tokens=estimate_request(system or "", messages, tools),
        completion_tokens=estimate_text(reply.text)
        + sum(estimate_json(call.arguments) for call in reply.tool_calls),
        elapsed=reply.elapsed,
        first_latency=reply.first_latency,
        usage_estimated=True,
    )
