"""資料列型別、補丁狀態機與記憶範圍定義（AC-2.5、AC-2.6、AC-15.5）。

功能實作位置：
1. PatchState       L16  補丁狀態枚舉
2. ALLOWED          L28  合法狀態轉移表
3. Scope            L38  印象範圍（本群個人 / 全局個人 / 群氛圍）
4. MessageRow / BotMessageRow / ServerRow / SkillRow / PatchRow  L48  第一階段資料列
5. ObservationRow / ImpressionRow                L99  記憶資料列
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class PatchState(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPLIED = "applied"
    ROLLED_BACK = "rolled_back"
    FAILED = "failed"


ALLOWED: dict[PatchState, frozenset[PatchState]] = {
    PatchState.PENDING: frozenset({PatchState.APPROVED, PatchState.REJECTED}),
    PatchState.APPROVED: frozenset({PatchState.APPLIED, PatchState.FAILED}),
    PatchState.APPLIED: frozenset({PatchState.ROLLED_BACK}),
    PatchState.REJECTED: frozenset(),
    PatchState.ROLLED_BACK: frozenset(),
    PatchState.FAILED: frozenset(),
}


class Scope(str, Enum):
    """印象的作用範圍；CHAT 本群個人、GLOBAL 跨群個人、VIBE 群體氛圍。"""

    CHAT = "chat"
    GLOBAL = "global"
    VIBE = "vibe"


@dataclass(frozen=True, slots=True)
class MessageRow:
    id: int
    chat_id: int
    role: str
    content: str
    payload: dict[str, Any] | None
    created_at: str
    session_id: str = ""


@dataclass(frozen=True, slots=True)
class BotMessageRow:
    """機器人送出的 Telegram 訊息 → 所屬 session；被回覆時據此接續（AC-31-B.5）。"""

    chat_id: int
    message_id: int
    session_id: str
    user_id: int
    row_id: int = 0


@dataclass(frozen=True, slots=True)
class ServerRow:
    name: str
    config: dict[str, Any]
    created_at: str


@dataclass(frozen=True, slots=True)
class SkillRow:
    name: str
    description: str
    content: str
    enabled: bool
    created_at: str


@dataclass(frozen=True, slots=True)
class PatchRow:
    id: int
    chat_id: int
    requester_id: int
    approver_id: int | None
    request: str
    diff: str
    state: PatchState
    snapshot_ref: str | None
    test_output: str | None
    error: str | None
    created_at: str


@dataclass(frozen=True, slots=True)
class ObservationRow:
    id: int
    chat_id: int
    user_id: int
    name: str
    content: str
    created_at: str


@dataclass(frozen=True, slots=True)
class ImpressionRow:
    scope: Scope
    chat_id: int
    subject_id: int
    name: str
    summary: str
    observed: int
    cursor_id: int
    updated_at: str
