"""看不懂的訊息：型別判斷與說明文字。

功能實作位置：
- _KINDS     : Telegram 附件欄位與中文名稱的對應表
- kind_of()  : 純函式，判斷這則訊息是哪種附件（認不出來回 "unknown"）
- explain()  : 走 errors.detail() 的三段式說明（NF-8）

對應真實缺陷：log 只留下 `Update is not handled. Duration 0 ms`，
使用者傳了貼圖或語音卻完全沒反應，也看不出機器人收到了什麼。
"""

from __future__ import annotations

from typing import Any

from ..core.errors import detail

_KINDS: tuple[tuple[str, str], ...] = (
    ("sticker", "貼圖"),
    ("animation", "動圖"),
    ("voice", "語音"),
    ("video_note", "視訊訊息"),
    ("audio", "音訊"),
    ("video", "影片"),
    ("photo", "圖片"),
    ("document", "檔案"),
    ("poll", "投票"),
    ("location", "位置"),
    ("contact", "聯絡人"),
    ("dice", "骰子"),
)

_FALLBACK = "這種訊息"


def kind_of(message: Any) -> str:
    """附件型別的英文代號，給 log 用；認不出來回 "unknown"。"""
    for name, _ in _KINDS:
        if getattr(message, name, None):
            return name
    return "unknown"


def explain(kind: str) -> str:
    """告訴使用者這種訊息還讀不了，以及怎麼改成讀得到的形式。"""
    label = dict(_KINDS).get(kind, _FALLBACK)
    return detail(
        f"我還讀不了{label}",
        cause="目前只看得懂文字，圖片和影片要帶說明文字才讀得到",
        fix=f"把想問的事寫成文字，或在{label}加一段說明文字再傳一次",
    )
