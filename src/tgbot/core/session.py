"""對話 session 判定：群組每則新 session，同一人用「回覆」接續（AC-31-A）。

功能實作位置：
1. resolve  L14  決定這則訊息落在哪個 session、要不要帶入被回覆的那一則
"""

from __future__ import annotations

from ..db.models import BotMessageRow


def resolve(
    *,
    private: bool,
    uid: int | None,
    target: BotMessageRow | None,
    key: str,
) -> tuple[str, bool]:
    """回 (session_id, seed)。

    私聊永遠落在 ""（連續對話）。群組：回覆到自己引出的那則機器人訊息就接續同一 session；
    其餘（直接 @、回覆別人的、回覆到沒綁定的舊訊息）一律開新 session，key 由呼叫端給。
    seed 代表要先把被回覆的那一則引進新 session，讓回覆者知道自己在回什麼。
    """
    if private:
        return "", False
    if target is not None and uid is not None and target.user_id == uid:
        return target.session_id, False
    return key, target is not None
