"""追蹤碼與內容裁切。log 要能把同一次處理串起來，又不能把整篇訊息倒進檔案。

- tag()     L23  產生短追蹤碼，讓一次處理的所有 log 連得起來
- snip()    L28  裁掉過長的訊息內容，只留開頭
- traced()  L35  進入一段處理時綁定追蹤碼，離開自動還原
- current() L45  讀目前綁定的追蹤碼；沒綁就是空字串
- prefix()  L50  組出 log 行首的 [碼]；沒碼就不加東西
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from secrets import token_hex

SNIP = 30
_CUT = "…"
_BYTES = 3
_current: ContextVar[str] = ContextVar("tgbot_trace", default="")


def tag() -> str:
    """一次處理一個短碼。群裡多人同時聊，靠這個把散落的 log 認回來。"""
    return token_hex(_BYTES)


def snip(text: str, limit: int = SNIP) -> str:
    """只留開頭，換行壓成空白，長了就標一個省略號。"""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[:limit] + _CUT


@contextmanager
def traced() -> Iterator[str]:
    """綁一個新碼；離開時還原成外層的碼，巢狀也不會錯亂。"""
    code = tag()
    token = _current.set(code)
    try:
        yield code
    finally:
        _current.reset(token)


def current() -> str:
    """目前綁定的碼；不在任何處理範圍內就是空字串。"""
    return _current.get()


def prefix(code: str = "") -> str:
    """有碼就回行首的 [碼] 加一個空格；沒碼回空字串，log 行開頭就不會多東西。"""
    mark = code or current()
    return f"[{mark}] " if mark else ""
