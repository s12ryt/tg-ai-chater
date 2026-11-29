"""啟動時的 log 設定與設定摘要。

- level_of()   L18  把 LOG_LEVEL 名稱轉成等級；不認得就退回 INFO
- setup()      L24  套用 basicConfig
- summary()    L28  組啟動設定摘要；密鑰欄位一律不出現
"""

from __future__ import annotations

import logging
from typing import Any

from .core.memory import VIBE_THRESHOLD, PERSON_THRESHOLD

FORMAT = "%(asctime)s %(levelname)s %(message)s"


def level_of(raw: str | None) -> int:
    """DEBUG / info / WARNING 都認得；空白、拼錯、NOTSET 一律當 INFO。"""
    level = logging.getLevelName((raw or "").strip().upper())
    return level if isinstance(level, int) and level > 0 else logging.INFO


def setup(raw: str | None) -> None:
    logging.basicConfig(level=level_of(raw), format=FORMAT)


def summary(settings: Any, context_limit: int | None = None) -> str:
    """只挑能幫人排查的欄位；token 與 api key 連碰都不碰。"""
    return (
        f"啟動設定：admin {len(settings.admin_ids)} 人、"
        f"核准人 {len(settings.patch_approver_ids)} 人、"
        f"模型 {settings.llm_provider}/{settings.llm_model}、"
        f"歷史 {settings.max_history} 則、工具上限 {settings.max_tool_rounds} 輪、"
        f"context 上限 {context_limit or '未設'}、"
        f"記憶門檻 側寫 {PERSON_THRESHOLD} 則 / 氛圍 {VIBE_THRESHOLD} 則"
    )
