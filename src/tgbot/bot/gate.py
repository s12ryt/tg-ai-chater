"""拉群守門：只有設定的管理員能把機器人拉進群組（AC-22）。

功能實作位置：
- joined()  : 純函式，這次成員變動是不是「被拉進群的那一刻」（L24）
- allowed() : 純函式，拉群的人是否為管理員，fail-closed（L37）
- refusal() : 退出前要說的三段式說明（L46）

私聊被 block 再 unblock 也會送來 kicked→member，所以 joined() 一定要看 chat 型別，
否則機器人會去 leaveChat 使用者的私聊。
"""

from __future__ import annotations

from collections.abc import Iterable

from ..core.errors import detail

_OUT = frozenset({"left", "kicked"})
_IN = frozenset({"member", "administrator", "restricted", "creator"})
_PRIVATE = "private"


def joined(old_status: str, new_status: str, chat_type: str) -> bool:
    """從群外變成群內才算被拉進來；私聊永遠不算。"""
    if chat_type == _PRIVATE:
        return False
    return old_status in _OUT and new_status in _IN


def allowed(user_id: int | None, admin_ids: Iterable[int]) -> bool:
    """只有名單上的管理員能拉；沒名單或讀不到身分都算不行。"""
    return user_id is not None and user_id in set(admin_ids)


def refusal() -> str:
    """告訴拉的人為什麼機器人要走。"""
    return detail(
        "我只能由管理員邀請進群",
        cause="這次邀請的人不在機器人的管理員名單裡",
        fix="請管理員自己把我拉進來，或把這個人的使用者 ID 加進 ADMIN_IDS",
    )
