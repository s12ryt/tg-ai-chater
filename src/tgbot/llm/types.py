"""LLM 抽象層的統一資料型別（AC-3.1、AC-3.2）。

功能實作位置：
1. LLMError        L17  供應商無關錯誤型別
2. ToolSpec        L21  工具宣告 + 兩家 tools 格式序列化
3. ToolCall        L45  模型要求的單次工具呼叫
4. ChatMessage     L53  供應商無關對話訊息
5. LLMReply        L63  統一回覆（文字 + tool_calls + usage + 計時）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

EMPTY_SCHEMA: dict[str, Any] = {"type": "object", "properties": {}}


class LLMError(Exception):
    """LLM 呼叫失敗（已遮蔽敏感資訊）；status 為上游 HTTP 狀態碼，連線層錯誤為 None。"""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any] | None = None

    @property
    def schema(self) -> dict[str, Any]:
        return self.parameters if self.parameters else dict(EMPTY_SCHEMA)

    def to_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.schema,
            },
        }

    def to_anthropic(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "input_schema": self.schema}


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: str
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True, slots=True)
class LLMReply:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    elapsed: float = 0.0
    usage_estimated: bool = False
    first_latency: float | None = None

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)
