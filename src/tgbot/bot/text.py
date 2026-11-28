"""Telegram 文字與 callback 工具。

功能實作位置：
- LIMIT / CB_APPROVE / CB_REJECT : Telegram 限制與 callback 前綴
- chunk()          : 超長訊息分段且不丟內容（AC-8.7）
- callback_data()  : 組出核准／拒絕按鈕的 callback 字串
- parse_callback() : 解析 callback 字串為 (patch_id, approve)（AC-8.6）
"""

from __future__ import annotations

LIMIT = 4096
CB_APPROVE = "patch_ok"
CB_REJECT = "patch_no"


def chunk(text: str, limit: int = LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    rest = text
    while len(rest) > limit:
        cut = rest.rfind("\n", 1, limit + 1)
        cut = cut + 1 if cut > 0 else limit
        parts.append(rest[:cut])
        rest = rest[cut:]
    if rest:
        parts.append(rest)
    return parts


def callback_data(patch_id: int, *, approve: bool) -> str:
    return f"{CB_APPROVE if approve else CB_REJECT}:{patch_id}"


def parse_callback(data: str) -> tuple[int, bool] | None:
    prefix, _, raw = (data or "").partition(":")
    if prefix not in (CB_APPROVE, CB_REJECT) or not raw.isdigit():
        return None
    return int(raw), prefix == CB_APPROVE
