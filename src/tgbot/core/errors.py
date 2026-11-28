"""三段式錯誤訊息與防呆提示的唯一格式器（NF-8）。

功能位置：
- detail    : 組出「問題 / 原因 / 怎麼修」三段式文字，空白段自動省略（AC-9.1 ~ 9.4）
- suggest   : difflib 的不分大小寫相似建議，標準庫實作（AC-9.5 / 9.6、NF-10）
- listing   : 列出可用項目，超量截斷並回報剩餘數（AC-9.7 / 9.8、NF-9）
- not_found : 「找不到 X」+ 相似建議 + 可用清單合成單一訊息（AC-9.9）

CUTOFF 取 0.75：工具名帶 `mcp__<server>__` 長共同前綴，門檻過低會把整個
server 的工具都當成相似候選。
"""

from __future__ import annotations

from collections.abc import Iterable
from difflib import get_close_matches

LIST_LIMIT = 10
SUGGEST_LIMIT = 3
CUTOFF = 0.75
EMPTY = "目前沒有可用項目"

_LABELS = ("問題", "原因", "怎麼修")
_SEP = "\n"
_JOIN = "、"


def detail(problem: str, *, cause: str = "", fix: str = "") -> str:
    head = problem.strip()
    if not head:
        raise ValueError("problem 不可為空")
    parts = [f"{_LABELS[0]}：{head}"]
    for label, body in zip(_LABELS[1:], (cause, fix)):
        text = body.strip()
        if text:
            parts.append(f"{label}：{text}")
    return _SEP.join(parts)


def _clean(items: Iterable[str]) -> list[str]:
    return [text for text in (str(item).strip() for item in items) if text]


def suggest(
    name: str, candidates: Iterable[str], *, limit: int = SUGGEST_LIMIT
) -> tuple[str, ...]:
    key = name.strip().lower()
    if not key or limit <= 0:
        return ()
    pool: dict[str, str] = {}
    for item in _clean(candidates):
        pool.setdefault(item.lower(), item)
    if not pool:
        return ()
    hits = get_close_matches(key, list(pool), n=limit, cutoff=CUTOFF)
    return tuple(pool[hit] for hit in hits)


def listing(
    items: Iterable[str], *, limit: int = LIST_LIMIT, empty: str = EMPTY
) -> str:
    names = _clean(items)
    if not names:
        return empty
    if 0 < limit < len(names):
        return f"{_JOIN.join(names[:limit])}（還有 {len(names) - limit} 個）"
    return _JOIN.join(names)


def not_found(
    kind: str, name: str, candidates: Iterable[str], *, limit: int = LIST_LIMIT
) -> str:
    pool = _clean(candidates)
    hits = suggest(name, pool)
    available = listing(pool, limit=limit, empty=f"尚未安裝任何{kind}")
    cause = f"最接近的是：{_JOIN.join(hits)}" if hits else f"沒有名稱接近的{kind}"
    return detail(
        f"找不到{kind}「{name}」",
        cause=cause,
        fix=f"目前可用的{kind}：{available}",
    )
