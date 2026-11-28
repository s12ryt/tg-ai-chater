"""印象記憶：旁觀累積、達門檻摘要、回覆時組出注入文字（AC-16）。

功能實作位置：
1. 預設參數與區塊標題   L20  WINDOW / RECENT / 門檻 / TITLES
2. MemoryKeeper.observe L52  寫入旁觀原文並按門檻觸發摘要（失敗不拋、不推進游標）
3. MemoryKeeper._person L72  個人側寫門檻判定與更新（含全局合併）
4. MemoryKeeper._vibe   L96  群氛圍門檻判定與更新（獨立游標）
5. MemoryKeeper.context_for L112  依固定順序組出注入文字並受預算裁切
"""

from __future__ import annotations

from typing import Any

from ..db.impressions import get_impression
from ..db.models import Scope
from ..db.observations import (
    add_observation,
    latest_observation_id,
    pending_count,
    recent_observations,
)
from .profile import refresh_global, refresh_person, refresh_vibe, transcript

WINDOW = 30
RECENT = 6
PERSON_THRESHOLD = 10
VIBE_THRESHOLD = 30
BUDGET = 1200
GROUPS = 3
TITLES = (
    "# 這個群的氛圍",
    "# 關於 {who}（本群）",
    "# 關於 {who}（其他群累積）",
    "# {who} 最近說過",
)
_GAP = "\n\n"
_ANON = "這位使用者"


class MemoryKeeper:
    def __init__(
        self,
        *,
        conn: Any,
        llm: Any,
        window: int = WINDOW,
        recent: int = RECENT,
        person_threshold: int = PERSON_THRESHOLD,
        vibe_threshold: int = VIBE_THRESHOLD,
        budget: int = BUDGET,
        groups: int = GROUPS,
    ) -> None:
        self._conn = conn
        self._llm = llm
        self._window = window
        self._recent = recent
        self._person_threshold = person_threshold
        self._vibe_threshold = vibe_threshold
        self._budget = budget
        self._groups = groups

    async def observe(self, *, chat_id: int, user_id: int, name: str, text: str) -> bool:
        """累積一句旁觀發言，回傳是否更新了側寫；LLM 失敗時靜默跳過。"""
        body = (text or "").strip()
        if not body:
            return False
        await add_observation(self._conn, chat_id, user_id, name, body, window=self._window)
        changed = False
        try:
            changed = await self._person(chat_id, user_id, name)
            changed = await self._vibe(chat_id) or changed
        except Exception:
            return changed
        return changed

    async def _person(self, chat_id: int, user_id: int, name: str) -> bool:
        old = await get_impression(
            self._conn, scope=Scope.CHAT, chat_id=chat_id, subject_id=user_id
        )
        pending = await pending_count(
            self._conn, chat_id, user_id=user_id, after=old.cursor_id if old else 0
        )
        if pending < self._person_threshold:
            return False
        updated = await refresh_person(
            self._conn,
            self._llm,
            chat_id=chat_id,
            user_id=user_id,
            name=name,
            rows=await recent_observations(
                self._conn, chat_id, user_id=user_id, limit=self._window
            ),
            old=old,
            cursor_id=await latest_observation_id(self._conn, chat_id, user_id=user_id),
            pending=pending,
        )
        if not updated:
            return False
        await refresh_global(
            self._conn,
            subject_id=user_id,
            name=name,
            limit=self._groups,
            budget=self._budget,
        )
        return True

    async def _vibe(self, chat_id: int) -> bool:
        old = await get_impression(self._conn, scope=Scope.VIBE, chat_id=chat_id, subject_id=0)
        pending = await pending_count(
            self._conn, chat_id, after=old.cursor_id if old else 0
        )
        if pending < self._vibe_threshold:
            return False
        return await refresh_vibe(
            self._conn,
            self._llm,
            chat_id=chat_id,
            rows=await recent_observations(self._conn, chat_id, limit=self._window),
            old=old,
            cursor_id=await latest_observation_id(self._conn, chat_id),
            pending=pending,
        )

    async def context_for(self, *, chat_id: int, user_id: int, name: str = "") -> str:
        """組出要併入 system prompt 的記憶文字；無記憶回空字串。"""
        rows = await recent_observations(
            self._conn, chat_id, user_id=user_id, limit=self._recent
        )
        bodies = (
            await self._summary(Scope.VIBE, chat_id, 0),
            await self._summary(Scope.CHAT, chat_id, user_id),
            await self._summary(Scope.GLOBAL, 0, user_id),
            transcript(rows, with_name=True),
        )
        who = name.strip() or _ANON
        out: list[str] = []
        used = 0
        for raw, body in zip(TITLES, bodies):
            title = raw.format(who=who)
            if not body:
                continue
            piece = f"{title}\n{body}"
            if not out:
                out.append(piece[: self._budget])
                used = len(out[0])
            elif used + len(_GAP) + len(piece) <= self._budget:
                out.append(piece)
                used += len(_GAP) + len(piece)
        return _GAP.join(out)

    async def _summary(self, scope: Scope, chat_id: int, subject_id: int) -> str:
        row = await get_impression(
            self._conn, scope=scope, chat_id=chat_id, subject_id=subject_id
        )
        return row.summary if row else ""
