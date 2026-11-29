"""側寫產生：個人印象與群氛圍交給 LLM，全局印象以規則合併（AC-16.2 ~ 16.5）。

功能實作位置：
1. PERSON_SYSTEM / VIBE_SYSTEM  L19 / L26  兩種摘要指令；別人的觀點不可寫成這個人的（AC-29A.6）
2. transcript                   L35  把觀察列整理成可讀逐行文字
3. ask                          L44  呼叫 LLM 取純文字摘要（空白視為失敗）
4. refresh_person / refresh_vibe L52 / L95  寫入個人與群氛圍側寫；around 是只當背景的群內對話（AC-29A.1）
5. refresh_global               L125  以各群側寫合併出全局側寫（不呼叫 LLM），每條標出來源群（AC-29B.1）
"""

from __future__ import annotations

from typing import Any, Sequence

from ..db.impressions import list_impressions, upsert_impression
from ..db.models import ImpressionRow, ObservationRow, Scope
from ..llm import ChatMessage

PERSON_SYSTEM = (
    "你是對話記錄的觀察者。根據既有印象與最近發言，更新對這個人的側寫。"
    "只寫三到五句繁體中文，描述說話風格、關注話題與明顯偏好。"
    "開頭先寫出這個人的名字，後面才接描述，這樣群裡才分得出側寫屬於誰。"
    "背景對話只用來理解這個人的話在回應什麼，別人的觀點不可以寫成這個人的。"
    "不要逐條複述發言，不要臆測隱私，不要加標題或項目符號。"
)
VIBE_SYSTEM = (
    "你是聊天室的觀察者。根據最近的群組發言，描述這個群的整體氛圍。"
    "只寫兩到四句繁體中文，說明常見話題、說話風格與互動調性。"
    "不要點名個別成員的隱私，不要逐條複述發言，不要加標題或項目符號。"
)
MAX_LINE = 200
_NONE = "（無）"


def transcript(rows: Sequence[ObservationRow], *, with_name: bool = False) -> str:
    """把觀察列整理成每行一句的文字，單行過長者截斷。"""
    lines = []
    for row in rows:
        body = row.content[:MAX_LINE]
        lines.append(f"- {row.name or row.user_id}: {body}" if with_name else f"- {body}")
    return "\n".join(lines)


async def ask(llm: Any, system: str, body: str) -> str:
    """取得摘要文字；回空字串代表這次不更新。"""
    reply = await llm.complete(
        system=system, messages=[ChatMessage(role="user", content=body)], tools=[]
    )
    return reply.text.strip()


async def refresh_person(
    conn: Any,
    llm: Any,
    *,
    chat_id: int,
    user_id: int,
    name: str,
    rows: Sequence[ObservationRow],
    old: ImpressionRow | None,
    cursor_id: int,
    pending: int,
    around: Sequence[ObservationRow] = (),
) -> bool:
    """更新某人在本群的側寫；LLM 無產出時不寫入也不推進游標。

    around 是同期的群內對話，只當背景，讓「對啊我也這樣」這種話看得出在回應什麼。
    """
    body = (
        f"要側寫的人：{name}\n"
        f"現有印象：{old.summary if old else _NONE}\n\n"
        f"這個人的發言：\n{transcript(rows, with_name=True)}"
    )
    if around:
        body += (
            "\n\n當時的群內對話（只是背景，不要寫進側寫）：\n"
            f"{transcript(around, with_name=True)}"
        )
    summary = await ask(llm, PERSON_SYSTEM, body)
    if not summary:
        return False
    await upsert_impression(
        conn,
        scope=Scope.CHAT,
        chat_id=chat_id,
        subject_id=user_id,
        name=name,
        summary=summary,
        observed=(old.observed if old else 0) + pending,
        cursor_id=cursor_id,
    )
    return True


async def refresh_vibe(
    conn: Any,
    llm: Any,
    *,
    chat_id: int,
    rows: Sequence[ObservationRow],
    old: ImpressionRow | None,
    cursor_id: int,
    pending: int,
) -> bool:
    """更新群氛圍摘要；LLM 無產出時不寫入也不推進游標。"""
    body = (
        f"現有氛圍：{old.summary if old else _NONE}\n\n"
        f"最近發言：\n{transcript(rows, with_name=True)}"
    )
    summary = await ask(llm, VIBE_SYSTEM, body)
    if not summary:
        return False
    await upsert_impression(
        conn,
        scope=Scope.VIBE,
        chat_id=chat_id,
        subject_id=0,
        summary=summary,
        observed=(old.observed if old else 0) + pending,
        cursor_id=cursor_id,
    )
    return True


async def refresh_global(
    conn: Any, *, subject_id: int, name: str, limit: int, budget: int
) -> None:
    """把最近更新的幾個群側寫合併為全局側寫，長度以 budget 為上限。

    每條標出來源群，不然幾個群的印象會混成一團看不出哪句來自哪裡。
    """
    rows = await list_impressions(conn, scope=Scope.CHAT, subject_id=subject_id, limit=limit)
    if not rows:
        return
    await upsert_impression(
        conn,
        scope=Scope.GLOBAL,
        chat_id=0,
        subject_id=subject_id,
        name=name,
        summary="\n".join(f"- 群 {row.chat_id}：{row.summary}" for row in rows)[:budget],
        observed=sum(row.observed for row in rows),
    )
