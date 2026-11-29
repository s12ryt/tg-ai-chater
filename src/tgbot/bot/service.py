"""Telegram 指令的純邏輯層（不依賴 aiogram，可直接測試）。

功能實作位置：
- BotService.chat / start_text / help_text : 對話與說明（AC-8.1 / 8.2）；chat 附用量統計列（AC-19.5），歷史依 session 隔離（AC-31-C.3）
- BotService.open_session                 : 判定這則訊息屬於哪個 session：私聊連續、同人回覆接續、他人回覆只引述那一則（AC-31-C.4）
- BotService.anchor                       : 把送出的回覆綁到 session，之後被回覆才接得回去（AC-31-C.5）
- BotService.recall                        : 上一輪載入的記憶明細（AC-25.2 / 25.3）；chat 另印歷史與模型用量（AC-25.4 / 25.5），讀記憶失敗留 warning（AC-25.10）
- BotService.mcp_add / mcp_list / mcp_remove : MCP 管理（AC-8.3）
- BotService.skill_* / active_skills        : Skill 管理與注入來源（AC-8.4）
- BotService.patch_request / patch_decide / patch_list : 補丁流程與核准（AC-8.5 / 8.6）
- BotService.ctx_show / ctx_set             : 上下文總量設定（AC-19.4）
- BotService.privacy_prefix                 : 無痕前綴，空字串代表停用（AC-27.1）
- BotService.observe                        : 群組旁觀；機器人自己的回覆記成「機器人（回某人）」，且不替機器人做個人側寫（AC-29C.8 / 29C.9）
"""

from __future__ import annotations

import json
import logging
from typing import Any

from ..config import Settings
from ..core.auth import Action, require
from ..core.errors import detail, listing, not_found
from ..core.memory import Recall
from ..core.speaker import TO
from ..core.session import resolve
from ..db.bot_messages import bind, target_of
from ..db.history import seed
from ..db.models import PatchState
from ..db.patches import (
    PatchStateError,
    create_patch,
    get_patch,
    list_patches,
    record_patch_result,
    set_patch_state,
)
from ..db.servers import list_servers, remove_server, upsert_server
from ..db.settings import CONTEXT_LIMIT, get_setting, set_setting
from ..db.skills import add_skill, get_skill, list_skills, remove_skill, set_skill_enabled
from ..mcp.spec import SpecError, parse_servers
from ..patch.author import AuthorError
from ..patch.differ import DiffError
from ..patch.reloader import reload_modules
from ..skills.loader import load_from_bytes, load_from_text
from ..skills.parser import ParsedSkill, SkillParseError
from .gate import allowed
from .journal import history, modeled, recalled
from .stats import stats_line
from .usage import MCP_EXAMPLE, SKILL_EXAMPLE

log = logging.getLogger("tgbot")
_NO_MEMORY_DB = "chat=%s user=%s 讀記憶失敗，這輪改用無記憶對話（%s）。"
_NO_ANCHOR = "chat=%s session=%s 綁定失敗，這則回覆無法被接續（%s）。"
_BOT_ID = 0
_BOT_NAME = "機器人"
PREVIEW = 2500
START = (
    "我是 AI 對話機器人，直接傳訊息就能聊天。\n\n"
    "管理指令（限管理員）：\n"
    "/mcp add <JSON> — 安裝 MCP server\n"
    "/mcp list — 列出已安裝的 MCP\n"
    "/mcp remove <名稱> — 移除 MCP\n"
    "/skill add <SKILL.md 內容或網址> — 安裝技能\n"
    "/skill list|on|off|remove <名稱> — 管理技能\n"
    "/patch <需求> — 讓我修改自己的程式碼（需核准人按鈕確認）\n"
    "/patch list — 查看補丁紀錄\n"
    "/ctx set <正整數> — 設定上下文總量（tokens）\n"
    "/ctx — 查看上下文總量\n\n"
    "也可以直接上傳 .md 或 .zip 當作技能；群組裡要在訊息中 @我 才會安裝。"
)


class BotService:
    def __init__(
        self,
        *,
        settings: Settings,
        conn: Any,
        agent: Any,
        mcp: Any,
        author: Any,
        applier: Any,
        memory: Any = None,
    ) -> None:
        self._settings = settings
        self._conn = conn
        self._agent = agent
        self._mcp = mcp
        self._author = author
        self._applier = applier
        self._memory = memory

    def start_text(self) -> str:
        return START

    def help_text(self) -> str:
        return START

    def may_join(self, user_id: int | None) -> bool:
        """只有設定的管理員能把機器人拉進群組；沒設名單就誰都不行。"""
        return allowed(user_id, self._settings.admin_ids)

    @property
    def privacy_prefix(self) -> str:
        """無痕前綴；空字串代表停用（AC-27.1）。"""
        return self._settings.privacy_prefix

    def recall(self) -> Recall:
        """上一輪載入了哪些記憶；記憶元件缺席就當作沒有。"""
        return getattr(self._memory, "last_recall", None) or Recall()

    async def chat(
        self, chat_id: int, user_id: int | None, text: str, name: str = "", *, session_id: str = ""
    ) -> str:
        require(self._settings, user_id, Action.CHAT)
        context = await self._context(chat_id, user_id, name)
        log.info(recalled("", user_id=user_id, **vars(self.recall())))
        answer = await self._agent.handle(
            chat_id,
            text,
            context=context,
            speaker=name,
            speaker_id=user_id,
            session_id=session_id,
        )
        rows, people = getattr(self._agent, "last_history", (0, 0))
        log.info(history("", rows=rows, speakers=people))
        usage = getattr(self._agent, "last_usage", None)
        log.info(
            modeled(
                "",
                ms=round(usage.elapsed * 1000) if usage else 0,
                tokens=usage.prompt_tokens + usage.completion_tokens if usage else None,
                rounds=getattr(self._agent, "last_rounds", 0),
            )
        )
        who = name.strip()
        label = f"{_BOT_NAME}{TO.format(name=who)}" if who else _BOT_NAME
        await self.observe(chat_id, _BOT_ID, label, answer, profile=False)
        if usage is None:
            return answer
        return f"{answer}\n\n{stats_line(usage, await self.context_limit())}"

    async def open_session(
        self, chat_id: int, user_id: int | None, *, private: bool, reply_to: int | None, key: str
    ) -> str:
        """私聊沿用同一個 session；群組每則新開，只有回覆到機器人自己的訊息才接回去。

        別人回覆機器人給 A 的那則：B 開新 session，只把那一則引述進來（AC-31-C.4）。
        """
        target = None if private or reply_to is None else await target_of(self._conn, chat_id, reply_to)
        sid, needs = resolve(private=private, uid=user_id, target=target, key=key)
        if needs and target is not None and target.row_id:
            await seed(self._conn, target.row_id, sid)
        return sid

    async def anchor(
        self, chat_id: int, message_ids: list[int], session_id: str, user_id: int | None
    ) -> None:
        """把送出的回覆綁到 session；沒送出去、私聊或失敗都不影響回覆本身。"""
        if not session_id or user_id is None or not message_ids:
            return
        try:
            await bind(self._conn, chat_id, message_ids, session_id, user_id)
        except Exception as exc:
            log.warning(_NO_ANCHOR, chat_id, session_id, exc)

    async def context_limit(self) -> int | None:
        """讀上下文總量設定；未設定或讀取失敗回 None，不得中斷對話。"""
        try:
            raw = await get_setting(self._conn, CONTEXT_LIMIT)
            return int(raw) if raw else None
        except Exception:
            return None

    async def _context(self, chat_id: int, user_id: int | None, name: str = "") -> str:
        """取印象記憶；記憶元件缺席或失效時降級為無記憶對話。"""
        if self._memory is None or user_id is None:
            return ""
        try:
            return await self._memory.context_for(chat_id=chat_id, user_id=user_id, name=name)
        except Exception as exc:
            log.warning(_NO_MEMORY_DB, chat_id, user_id, exc)
            return ""

    async def observe(
        self, chat_id: int, user_id: int | None, name: str, text: str, *, profile: bool = True
    ) -> bool:
        """累積群組旁觀發言，永不回覆、永不拋例外（AC-17.3 / 17.9）。

        profile=False 只有機器人自己的回覆會用；預設路徑不提這個參數，
        舊的記憶元件照樣接得住（AC-29C.8）。
        """
        if self._memory is None or user_id is None:
            return False
        off = {} if profile else {"profile": False}
        try:
            return await self._memory.observe(
                chat_id=chat_id, user_id=user_id, name=name, text=text, **off
            )
        except Exception:
            return False

    async def ctx_show(self, user_id: int | None) -> str:
        require(self._settings, user_id, Action.MANAGE)
        raw = await get_setting(self._conn, CONTEXT_LIMIT)
        if not raw:
            return "上下文總量：未設定。管理員可用 /ctx set <正整數> 設定，例如：/ctx set 128000"
        return f"上下文總量：{int(raw):,} tokens"

    async def ctx_set(self, user_id: int | None, raw: str) -> str:
        require(self._settings, user_id, Action.MANAGE)
        clean = raw.strip()
        try:
            limit = int(clean)
            if limit <= 0:
                raise ValueError
        except ValueError:
            return detail(
                "無法設定上下文總量",
                cause=f"收到 {clean!r}，必須是正整數",
                fix="請輸入模型上下文窗口的 token 數，例如：/ctx set 128000",
            )
        await set_setting(self._conn, CONTEXT_LIMIT, str(limit))
        return f"上下文總量已設定為 {limit:,} tokens。"

    async def mcp_add(self, user_id: int | None, payload: str) -> str:
        require(self._settings, user_id, Action.MANAGE)
        try:
            specs = parse_servers(payload)
        except SpecError as exc:
            return detail(
                "MCP 設定無法解析",
                cause=str(exc),
                fix=f"請貼上這種格式的 JSON（可直接複製修改）：\n{MCP_EXAMPLE}",
            )

        lines: list[str] = []
        for spec in specs:
            try:
                tools = await self._mcp.install(spec)
            except Exception as exc:
                lines.append(
                    detail(
                        f"MCP server {spec.name!r} 安裝失敗",
                        cause=str(exc),
                        fix="確認 command 可在本機執行（或 url 可連線），修正後重新 /mcp add。",
                    )
                )
                continue
            await upsert_server(self._conn, spec.name, json.dumps(spec.to_config()))
            listed = ", ".join(tools) or "（沒有工具）"
            lines.append(f"✓ {spec.name}（{spec.transport}）工具: {listed}")
        return "\n\n".join(lines)

    async def mcp_list(self, user_id: int | None) -> str:
        require(self._settings, user_id, Action.MANAGE)
        rows = await list_servers(self._conn)
        if not rows:
            return "目前沒有安裝任何 MCP server。"
        return "\n".join(f"• {r.name}: {r.config}" for r in rows)

    async def mcp_remove(self, user_id: int | None, name: str) -> str:
        require(self._settings, user_id, Action.MANAGE)
        if not await remove_server(self._conn, name):
            names = [r.name for r in await list_servers(self._conn)]
            return not_found("MCP server", name, names)
        await self._mcp.uninstall(name)
        return f"已移除 MCP server {name!r}。"

    async def _store_skill(self, skill: ParsedSkill) -> str:
        await add_skill(self._conn, skill.name, skill.description, skill.body)
        return f"已安裝技能 {skill.name}：{skill.description}"

    @staticmethod
    def _skill_error(exc: SkillParseError) -> str:
        return detail(
            "技能解析失敗",
            cause=str(exc),
            fix=f"最小可用的 SKILL.md 範例：\n{SKILL_EXAMPLE}",
        )

    async def skill_add_text(self, user_id: int | None, payload: str) -> str:
        require(self._settings, user_id, Action.MANAGE)
        try:
            return await self._store_skill(load_from_text(payload))
        except SkillParseError as exc:
            return self._skill_error(exc)

    async def skill_add_file(self, user_id: int | None, data: bytes, filename: str) -> str:
        require(self._settings, user_id, Action.MANAGE)
        try:
            return await self._store_skill(load_from_bytes(data, filename))
        except SkillParseError as exc:
            return self._skill_error(exc)

    async def skill_add_url(self, user_id: int | None, url: str) -> str:
        require(self._settings, user_id, Action.MANAGE)
        from ..skills.loader import load_from_url

        try:
            return await self._store_skill(await load_from_url(url))
        except SkillParseError as exc:
            return self._skill_error(exc)

    async def skill_list(self, user_id: int | None) -> str:
        require(self._settings, user_id, Action.MANAGE)
        rows = await list_skills(self._conn)
        if not rows:
            return "目前沒有安裝任何技能。"
        return "\n".join(
            f"• {r.name}（{'啟用' if r.enabled else '停用'}）: {r.description}" for r in rows
        )

    async def _skill_names(self) -> list[str]:
        return [r.name for r in await list_skills(self._conn)]

    async def skill_toggle(self, user_id: int | None, name: str, enabled: bool) -> str:
        require(self._settings, user_id, Action.MANAGE)
        if not await set_skill_enabled(self._conn, name, enabled):
            return not_found("技能", name, await self._skill_names())
        return f"技能 {name!r} 已{'啟用' if enabled else '停用'}。"

    async def skill_remove(self, user_id: int | None, name: str) -> str:
        require(self._settings, user_id, Action.MANAGE)
        names = await self._skill_names()
        if not await remove_skill(self._conn, name):
            return not_found("技能", name, names)
        return f"已移除技能 {name!r}。"

    async def active_skills(self) -> list[ParsedSkill]:
        rows = await list_skills(self._conn, enabled_only=True)
        return [
            ParsedSkill(name=r.name, description=r.description, body=r.content, meta={})
            for r in rows
        ]

    async def patch_request(
        self, chat_id: int, user_id: int | None, request: str
    ) -> tuple[int | None, str]:
        require(self._settings, user_id, Action.MANAGE)
        if not request or not request.strip():
            return None, detail(
                "沒有收到補丁需求",
                cause="/patch 後面必須寫出要改什麼",
                fix="例如：/patch 讓 /help 顯示版本號\n查看紀錄請用 /patch list",
            )
        try:
            diff = await self._author.write(request)
        except (AuthorError, DiffError) as exc:
            return None, detail(
                "產生補丁失敗",
                cause=str(exc),
                fix="把需求講得更具體（指出檔案或指令名稱）後重試。",
            )

        patch_id = await create_patch(self._conn, chat_id, int(user_id), request, diff)
        preview = diff if len(diff) <= PREVIEW else diff[:PREVIEW] + "\n…（已截斷）"
        return patch_id, f"補丁 #{patch_id} 等待核准：\n\n```diff\n{preview}\n```"

    async def patch_decide(self, patch_id: int, user_id: int | None, *, approve: bool) -> str:
        require(self._settings, user_id, Action.APPROVE_PATCH)
        row = await get_patch(self._conn, patch_id)
        if row is None:
            pending = await list_patches(self._conn, state=PatchState.PENDING)
            ids = [f"#{r.id}" for r in pending]
            return detail(
                f"找不到補丁 #{patch_id}",
                cause="這個編號不存在，可能已被清除或輸入錯誤",
                fix=f"等待核准的補丁：{listing(ids, empty='目前沒有等待核准的補丁')}",
            )

        target = PatchState.APPROVED if approve else PatchState.REJECTED
        try:
            await set_patch_state(self._conn, patch_id, target, actor_id=int(user_id))
        except PatchStateError:
            return f"補丁 #{patch_id} 已處理過（目前狀態 {row.state}），無法重複操作。"
        if not approve:
            return f"補丁 #{patch_id} 已拒絕。"

        outcome = await self._applier.apply(row.diff)
        await record_patch_result(
            self._conn,
            patch_id,
            snapshot_ref=outcome.snapshot_ref or None,
            test_output=outcome.test_output or None,
            error=outcome.error or None,
        )
        if outcome.applied:
            await set_patch_state(self._conn, patch_id, PatchState.APPLIED)
            reload_info = reload_modules(outcome.paths)
            return f"補丁 #{patch_id} 套用成功。\n{reload_info.summary()}"

        final = PatchState.ROLLED_BACK if outcome.rolled_back else PatchState.FAILED
        if final is PatchState.ROLLED_BACK:
            await set_patch_state(self._conn, patch_id, PatchState.APPLIED)
        await set_patch_state(self._conn, patch_id, final)
        tail = f"\n{outcome.test_output[-800:]}" if outcome.test_output else ""
        verb = "已回滾" if outcome.rolled_back else "套用失敗"
        return f"補丁 #{patch_id} {verb}：{outcome.error}{tail}"

    async def patch_list(self, user_id: int | None) -> str:
        require(self._settings, user_id, Action.MANAGE)
        rows = await list_patches(self._conn)
        if not rows:
            return "目前沒有補丁紀錄。"
        return "\n".join(f"#{r.id} [{r.state}] {r.request[:60]}" for r in rows)
