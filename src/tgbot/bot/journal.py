"""把一次處理的事實組成一行 log。純字串工作，不碰 Telegram、不碰資料庫。

- heard()    L27  收到誰的訊息、在哪個群、為什麼被叫到、說了什麼
- recalled() L46  記憶載到哪幾塊、共幾字、有沒有被預算裁切
- history()  L62  這次帶了幾則歷史、裡面有幾個不同說話者
- modeled()  L67  模型這一趟：耗時、token、工具輪數
- answered() L73  回覆送出：總耗時、分幾段
- ignored()  L78  無痕訊息：只記下誰與哪裡，內容一個字都不留

追蹤碼可以明傳；不傳就取目前綁定的碼（core.trace.traced）。
"""

from __future__ import annotations

from ..core.trace import prefix, snip

_NO_MEMORY = "完全沒有記憶"
_CLIPPED = "（已裁切）"
_PLUS = "+"
_UNKNOWN = "?"


def _head(trace: str, label: str) -> str:
    return f"{prefix(trace)}{label}"


def heard(
    trace: str = "",
    *,
    chat_id: int,
    chat_type: str,
    user_id: int | None,
    name: str,
    trigger: str,
    text: str,
) -> str:
    """收到訊息。名字可能是空的，user_id 也可能讀不到，照樣要印得出來。"""
    who = f"{user_id}" if user_id is not None else _UNKNOWN
    label = f"{who} {name}".strip()
    return (
        f"{_head(trace, '收到')} chat={chat_id} {chat_type} user={label}"
        f" 觸發={trigger} 長度={len(text)}「{snip(text)}」"
    )


def recalled(
    trace: str = "",
    *,
    user_id: int | None,
    blocks: tuple[str, ...],
    chars: int,
    clipped: bool,
) -> str:
    """記憶載入明細。一塊都沒有時要講出來，別讓人以為是忘了印。"""
    head = f"{_head(trace, '記憶')} user={user_id}"
    if not blocks:
        return f"{head} {_NO_MEMORY}"
    mark = _CLIPPED if clipped else ""
    return f"{head} 載入={_PLUS.join(blocks)} 共 {chars} 字{mark}"


def history(trace: str = "", *, rows: int, speakers: int) -> str:
    """歷史組成。群裡說話者人數對不上，就是身分又漏了。"""
    return f"{_head(trace, '歷史')} {rows}則 {speakers}人"


def modeled(trace: str = "", *, ms: int, tokens: int | None, rounds: int) -> str:
    """模型這一趟。token 讀不到就寫問號，不要印出 None。"""
    used = tokens if tokens is not None else _UNKNOWN
    return f"{_head(trace, '模型')} 耗時={ms}ms token={used} 工具={rounds}輪"


def answered(trace: str = "", *, ms: int, parts: int) -> str:
    """回覆送出。parts 是真正送出去的段數，中斷就會少於總段數。"""
    return f"{_head(trace, '完成')} 耗時={ms}ms 分={parts}段"


def ignored(trace: str = "", *, chat_id: int, user_id: int | None) -> str:
    """無痕訊息。只留誰與哪裡，內容一個字都不能進 log（AC-27.8）。"""
    who = f"{user_id}" if user_id is not None else _UNKNOWN
    return f"{_head(trace, '無痕')} chat={chat_id} user={who} 整則忽略，沒進記憶"
