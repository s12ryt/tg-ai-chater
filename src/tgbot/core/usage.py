"""單次對話的用量累計（AC-19.1、AC-19.6）。

功能實作位置：
1. Usage     : 一次對話的用量（最後一輪 prompt、各輪輸出與耗時總和、首字延遲、生成時間、是否估算）
2. accumulate: 把一輪 LLMReply 併入 Usage
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    elapsed: float = 0.0
    estimated: bool = False
    first_latency: float | None = None
    generation: float = 0.0


def accumulate(previous: Usage | None, reply: Any) -> Usage:
    """上下文已用以最後一輪為準，輸出、耗時與生成時間為各輪總和；首字延遲取第一輪；任一輪估算即標估算。"""
    old = previous or Usage()
    elapsed = getattr(reply, "elapsed", 0.0) or 0.0
    first = getattr(reply, "first_latency", None)
    return Usage(
        prompt_tokens=getattr(reply, "prompt_tokens", 0) or 0,
        completion_tokens=old.completion_tokens + (getattr(reply, "completion_tokens", 0) or 0),
        elapsed=old.elapsed + elapsed,
        estimated=old.estimated or bool(getattr(reply, "usage_estimated", False)),
        first_latency=old.first_latency if old.first_latency is not None else first,
        generation=old.generation + (max(0.0, elapsed - first) if first is not None else 0.0),
    )
