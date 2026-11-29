"""對話迴圈：歷史 → 人格 → skill 注入 → LLM → tool 執行 → 回填 → 收斂。

功能實作位置：
- MAX_ROUNDS            : 預設 tool 輪數上限（AC-7.2）
- ChatAgent.handle()    : 單次使用者訊息的完整處理（AC-7.1 / 7.4 / 7.5 / 17.1），以 PERSONA 為系統指示基底（AC-18）；歷史依 session 隔離（AC-31-C.1）
- ChatAgent._converse() : LLM 與 tool 的多輪迴圈（AC-7.1 / 7.2）
- ChatAgent._run_tools(): 執行 tool 並把結果或錯誤回填（AC-7.3）
- ChatAgent.last_usage  : 單次對話的用量累計（AC-19.6）
- ChatAgent.last_rounds / last_history : 這次跑了幾輪、帶了幾則歷史幾個人（AC-25.5）
- 模型端 log           : 失敗留 warning、DEBUG 印 system prompt（AC-25.11 / 25.12 / 25.17）
- 環境時間注入          : tz 有值就每輪把時間行放在人設之後、記憶之前（AC-26.1 / 26.6）
- 回覆歸屬              : 機器人回覆記下回給誰，並宣告本輪發話者（AC-28.1 / 28.7 / 28.9）
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Protocol, Sequence

from ..llm import ChatMessage, LLMError, LLMReply, ToolSpec
from ..skills.injector import build_system_prompt
from ..skills.parser import ParsedSkill
from ..db.history import add_message, get_history
from .clock import now_line
from .persona import PERSONA
from .speaker import facing, speakers, stamp, voiced
from .trace import prefix
from .usage import Usage, accumulate

log = logging.getLogger("tgbot")

MAX_ROUNDS = 8
MAX_HISTORY = 40
_EMPTY = "（模型沒有回覆內容）"
_LLM_FAIL = "呼叫模型失敗，請稍後再試或檢查設定。"
_UNEXPECTED = "處理訊息時發生未預期的錯誤。"
_MODEL_FAIL = "chat=%s 呼叫模型失敗（%s）。"
_MODEL_CRASH = "chat=%s 處理訊息時出錯（%s）。"
_BLANK = "請輸入訊息內容。"
_LIMIT = "已達工具呼叫輪數上限，先停在這裡。請縮小需求範圍再試。"


class Llm(Protocol):
    async def complete(
        self, *, system: str, messages: Sequence[ChatMessage], tools: Sequence[ToolSpec]
    ) -> LLMReply: ...


class Tools(Protocol):
    def specs(self) -> list[ToolSpec]: ...
    async def call(self, name: str, arguments: Any) -> str: ...


class ChatAgent:
    def __init__(
        self,
        *,
        conn: Any,
        llm: Llm,
        tools: Tools,
        skills: Callable[[], list[ParsedSkill]] | None = None,
        max_history: int = MAX_HISTORY,
        max_rounds: int = MAX_ROUNDS,
        tz: str | None = None,
    ) -> None:
        self._conn = conn
        self._llm = llm
        self._tools = tools
        self._skills = skills or (lambda: [])
        self._max_history = max_history
        self._max_rounds = max_rounds
        self._tz = (tz or "").strip()
        self.last_usage: Usage | None = None
        self.last_rounds = 0
        self.last_history = (0, 0)

    async def handle(
        self,
        chat_id: int,
        text: str,
        *,
        context: str = "",
        speaker: str = "",
        speaker_id: int | None = None,
        session_id: str = "",
    ) -> str:
        if not text or not text.strip():
            return _BLANK
        await add_message(
            self._conn,
            chat_id,
            "user",
            text,
            payload=stamp(speaker, speaker_id),
            max_history=self._max_history,
            session_id=session_id,
        )
        rows = await get_history(
            self._conn, chat_id, limit=self._max_history, session_id=session_id
        )
        history = [
            ChatMessage(role=r.role, content=voiced(r.role, r.content, r.payload)) for r in rows
        ]
        system = build_system_prompt(text, self._skills(), base=PERSONA)
        if self._tz:
            system = f"{system}\n\n{now_line(self._tz)}"
        if who := facing(speaker):
            system = f"{system}\n\n{who}"
        if context and context.strip():
            system = f"{system}\n\n{context.strip()}"
        self.last_usage = None
        self.last_rounds = 0
        self.last_history = (len(rows), speakers(rows))
        log.debug("%ssystem prompt:\n%s", prefix(), system)

        try:
            answer = await self._converse(system, history)
        except LLMError as exc:
            log.warning(_MODEL_FAIL, chat_id, exc)
            return _LLM_FAIL
        except Exception as exc:
            log.warning(_MODEL_CRASH, chat_id, exc)
            return _UNEXPECTED

        await add_message(
            self._conn,
            chat_id,
            "assistant",
            answer,
            payload=stamp(speaker, speaker_id),
            max_history=self._max_history,
            session_id=session_id,
        )
        return answer

    async def _converse(self, system: str, history: list[ChatMessage]) -> str:
        messages = list(history)
        specs = self._tools.specs()
        usage: Usage | None = None
        for _ in range(self._max_rounds):
            self.last_rounds += 1
            stream = getattr(self._llm, "stream", None)
            reply = await (stream or self._llm.complete)(system=system, messages=messages, tools=specs)
            self.last_usage = usage = accumulate(usage, reply)
            if not reply.has_tool_calls:
                return reply.text.strip() or _EMPTY
            messages.append(
                ChatMessage(role="assistant", content=reply.text, tool_calls=reply.tool_calls)
            )
            messages.extend(await self._run_tools(reply))
        return _LIMIT

    async def _run_tools(self, reply: LLMReply) -> list[ChatMessage]:
        out: list[ChatMessage] = []
        for call in reply.tool_calls:
            try:
                result = str(await self._tools.call(call.name, call.arguments))
            except Exception as exc:
                log.warning("%s工具 %r(%r) 失敗（%s）", prefix(), call.name, call.arguments, exc)
                result = f"工具 {call.name!r} 執行失敗: {exc}"
            out.append(ChatMessage(role="tool", content=result, tool_call_id=call.id))
        return out
