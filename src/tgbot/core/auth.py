"""權限判定。

功能位置：
- Action           : 行為枚舉（CHAT 公開 / MANAGE 管理 / APPROVE_PATCH 補丁核准）
- PermissionDenied : 拒絕例外，帶 action
- can              : 判定布林（fail-closed，user_id 為 None 一律拒絕）
- require          : 判定失敗時拋 PermissionDenied
- describe_denial  : 產生對使用者可讀且不洩漏 ID 名單的拒絕訊息
"""

from __future__ import annotations

from enum import Enum

from ..config import Settings


class Action(str, Enum):
    CHAT = "chat"
    MANAGE = "manage"
    APPROVE_PATCH = "approve_patch"


_MESSAGES = {
    Action.CHAT: "無法辨識你的使用者身分，請改用一般聊天視窗再試。",
    Action.MANAGE: "這是管理指令，只有管理員可以使用。",
    Action.APPROVE_PATCH: "你沒有補丁核准權限，請由指定的核准人操作。",
}


class PermissionDenied(Exception):
    def __init__(self, action: Action) -> None:
        super().__init__(_MESSAGES[action])
        self.action = action


def can(settings: Settings, user_id: int | None, action: Action) -> bool:
    if user_id is None:
        return False
    if action is Action.CHAT:
        return True
    if action is Action.MANAGE:
        return settings.is_admin(user_id)
    return settings.can_approve_patch(user_id)


def require(settings: Settings, user_id: int | None, action: Action) -> None:
    if not can(settings, user_id, action):
        raise PermissionDenied(action)


def describe_denial(action: Action) -> str:
    return _MESSAGES[action]
