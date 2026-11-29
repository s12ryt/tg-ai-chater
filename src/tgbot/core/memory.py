"""印象記憶：旁觀累積、達門檻摘要、回覆時組出注入文字（AC-16）。

功能實作位置：
1. 預設參數與 log 常數   L29  WINDOW / RECENT / 門檻 / TITLES / _BLOCKS；導讀 _GUIDE L43、Recall L62
2. MemoryKeeper.observe L93  寫入旁觀原文並按門檻觸發摘要（失敗不拋、不推進游標）；寫入留 log（AC-25.7）；profile=False 只推氛圍（AC-29C.1）
3. MemoryKeeper._person L114  個人側寫門檻判定與更新（含全局合併）；還差幾則走 DEBUG、刷新留 log（AC-25.8 / 25.9）；另餵群內背景當上下文（AC-29A.1）
4. MemoryKeeper._vibe   L170  群氛圍門檻判定與更新（獨立游標）；log 同上
5. MemoryKeeper.context_for L208  依固定順序組出注入文字並受預算裁切，並記下 last_recall；最前面前置導讀（AC-29D.1）
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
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
from .trace import prefix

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
_GUIDE = (
    "# 怎麼讀下面的記憶\n"
    "「這個群的氛圍」講的是整個群，不是 {who} 一個人。\n"
    "「關於 {who}」兩段才是這個人，一段只看本群，一段是其他群累積的。\n"
    "「最近說過」是 {who} 自己的原話，裡面沒有別人的發言。"
)
_BLOCKS = ("氛圍", "本群側寫", "跨群側寫", "最近發言")
_NOTED = "旁觀 chat=%s user=%s %s 記下一則"
_WAIT_PERSON = "旁觀 chat=%s user=%s 本群側寫 %s/%s 則，還差 %s 則"
_WAIT_VIBE = "旁觀 chat=%s 群氛圍 %s/%s 則，還差 %s 則"
_PERSON_DONE = "側寫 chat=%s user=%s 本群側寫已刷新（累積 %s 則，游標 %s → %s，耗時 %sms）"
_PERSON_SAME = "側寫 chat=%s user=%s 本群側寫這次沒更新（累積 %s 則）"
_VIBE_DONE = "側寫 chat=%s 群氛圍已刷新（累積 %s 則，游標 %s → %s，耗時 %sms）"
_PROFILE_FAIL = "側寫 chat=%s user=%s 更新失敗（%s）；這輪跳過。"

log = logging.getLogger("tgbot")


@dataclass(frozen=True)
class Recall:
    """一次 context_for 載入了什麼；給 log 用，不影響回傳文字。"""

    blocks: tuple[str, ...] = ()
    chars: int = 0
    clipped: bool = False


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
        self.last_recall = Recall()

    async def observe(
        self, *, chat_id: int, user_id: int, name: str, text: str, profile: bool = True
    ) -> bool:
        """累積一句旁觀發言，回傳是否更新了側寫；LLM 失敗時靜默跳過。

        profile=False 用在機器人自己的回覆：進得了群氛圍，但不替機器人做個人側寫。
        """
        body = (text or "").strip()
        if not body:
            return False
        await add_observation(self._conn, chat_id, user_id, name, body, window=self._window)
        log.info("%s" + _NOTED, prefix(), chat_id, user_id, name)
        changed = False
        try:
            if profile:
                changed = await self._person(chat_id, user_id, name)
            changed = await self._vibe(chat_id) or changed
        except Exception as exc:
            log.warning("%s" + _PROFILE_FAIL, prefix(), chat_id, user_id, exc)
        return changed

    async def _person(self, chat_id: int, user_id: int, name: str) -> bool:
        old = await get_impression(
            self._conn, scope=Scope.CHAT, chat_id=chat_id, subject_id=user_id
        )
        pending = await pending_count(
            self._conn, chat_id, user_id=user_id, after=old.cursor_id if old else 0
        )
        if pending < self._person_threshold:
            log.debug(
                "%s" + _WAIT_PERSON,
                prefix(),
                chat_id,
                user_id,
                pending,
                self._person_threshold,
                self._person_threshold - pending,
            )
            return False
        started = time.perf_counter()
        cursor = await latest_observation_id(self._conn, chat_id, user_id=user_id)
        updated = await refresh_person(
            self._conn,
            self._llm,
            chat_id=chat_id,
            user_id=user_id,
            name=name,
            rows=await recent_observations(
                self._conn, chat_id, user_id=user_id, limit=self._window
            ),
            around=await recent_observations(self._conn, chat_id, limit=self._window),
            old=old,
            cursor_id=cursor,
            pending=pending,
        )
        if not updated:
            log.info("%s" + _PERSON_SAME, prefix(), chat_id, user_id, pending)
            return False
        await refresh_global(
            self._conn,
            subject_id=user_id,
            name=name,
            limit=self._groups,
            budget=self._budget,
        )
        log.info(
            "%s" + _PERSON_DONE,
            prefix(),
            chat_id,
            user_id,
            pending,
            old.cursor_id if old else 0,
            cursor,
            round((time.perf_counter() - started) * 1000),
        )
        return True

    async def _vibe(self, chat_id: int) -> bool:
        old = await get_impression(self._conn, scope=Scope.VIBE, chat_id=chat_id, subject_id=0)
        pending = await pending_count(
            self._conn, chat_id, after=old.cursor_id if old else 0
        )
        if pending < self._vibe_threshold:
            log.debug(
                "%s" + _WAIT_VIBE,
                prefix(),
                chat_id,
                pending,
                self._vibe_threshold,
                self._vibe_threshold - pending,
            )
            return False
        started = time.perf_counter()
        cursor = await latest_observation_id(self._conn, chat_id)
        done = await refresh_vibe(
            self._conn,
            self._llm,
            chat_id=chat_id,
            rows=await recent_observations(self._conn, chat_id, limit=self._window),
            old=old,
            cursor_id=cursor,
            pending=pending,
        )
        if done:
            log.info(
                "%s" + _VIBE_DONE,
                prefix(),
                chat_id,
                pending,
                old.cursor_id if old else 0,
                cursor,
                round((time.perf_counter() - started) * 1000),
            )
        return done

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
        loaded: list[str] = []
        clipped = False
        for raw, body, block in zip(TITLES, bodies, _BLOCKS):
            title = raw.format(who=who)
            if not body:
                continue
            piece = f"{title}\n{body}"
            if not out:
                cut = piece[: self._budget]
                clipped = len(cut) < len(piece)
                out.append(cut)
                used = len(cut)
                loaded.append(block)
            elif used + len(_GAP) + len(piece) <= self._budget:
                out.append(piece)
                used += len(_GAP) + len(piece)
                loaded.append(block)
            else:
                clipped = True
        guide = _GUIDE.format(who=who)
        if out and used + len(_GAP) + len(guide) <= self._budget:
            out.insert(0, guide)
            used += len(_GAP) + len(guide)
        self.last_recall = Recall(blocks=tuple(loaded), chars=used, clipped=clipped)
        return _GAP.join(out)

    async def _summary(self, scope: Scope, chat_id: int, subject_id: int) -> str:
        row = await get_impression(
            self._conn, scope=scope, chat_id=chat_id, subject_id=subject_id
        )
        return row.summary if row else ""
