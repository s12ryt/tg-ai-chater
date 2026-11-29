"""aiogram 掛載層：把 BotService 接到 Telegram 事件。

功能實作位置：
- _send() / _reply()  : 唯一發送出口；沒發言權只留 log（AC-8.7 分段送出）；蒐集送出的訊息供 session 綁定（AC-31）
- _display()          : 發話者名稱
- _vanished()         : 帶無痕前綴就整則丟掉，只留一行不含內容的 log（AC-27）
- _observe()          : 群組旁觀累積，失敗不中斷 polling（AC-17.9）
- _thinking()         : 等模型期間持續送 typing，慢模型不會看起來像沒反應
- build_router()      : 建立所有 handler（AC-8.1 ~ 8.8、AC-17.6 ~ 17.8、AC-19.4、AC-30）
- on_membership()     : 只有管理員能拉機器人進群，否則說一聲就退出（AC-22）
- _trace()            : 每則訊息綁一個追蹤碼，讓 log 串得起來（AC-25.15）
- _denied()           : 權限被拒時記下是誰、想做什麼（AC-25.13）
- build_dispatcher()  : 組裝 Dispatcher
"""

from __future__ import annotations

import asyncio
import time
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from ..core.auth import PermissionDenied, describe_denial
from ..core.mention import Trigger, body_of, classify_message
from ..core.privacy import PREFIX, hidden
from ..core.trace import traced
from .gate import joined, refusal
from .journal import answered, heard, ignored
from .service import BotService
from .text import callback_data, chunk, parse_callback
from .unknown import explain, kind_of
from .usage import CALLED_WITHOUT_TEXT, file_reject, usage_text


log = logging.getLogger("tgbot")

_MUTED = "無法在 chat=%s 發言（%s）；私人群組請確認機器人未被限制發言，或把它設為管理員。"
_NO_TYPING = "chat=%s 無法顯示輸入中狀態（%s）；仍會照常回覆。"
_UNREAD = "chat=%s 收到還讀不了的 %s（%s），沒有回覆。"
_UNASKED = "chat=%s 收到沒點名的檔案（%s），沒有回覆。"
_UNINVITED = "chat=%s 由非管理員 user=%s 拉進來，已自動退出。"
_FALLBACK = "chat=%s 回覆串失敗，改普通發送（%s）。"
_PARTS = "chat=%s 回覆在第 %s/%s 段中斷，前面已送出 %s 段。"
_DENIED = "chat=%s user=%s 權限不足，想做 %s 被拒。"
_TYPING = "typing"
_BEAT = 4.0


async def _send(
    message: Message, text: str, *, quote: bool = False, out: list | None = None, **extra: Any
) -> bool:
    """唯一發送出口。quote 用 Telegram 回覆串起原訊息；原訊息被刪就退回普通發送。

    群組限制機器人發言時 Telegram 會回錯，留下 log 而不是讓 handler 整個爆掉。
    送出的訊息物件蒐集到 out，之後才知道這則回覆屬於哪個 session（AC-31）。
    """
    if quote:
        try:
            sent = await message.reply(text, **extra)
            if out is not None and sent is not None:
                out.append(sent)
            return True
        except TelegramAPIError as exc:
            log.info(_FALLBACK, message.chat.id, exc)
    try:
        sent = await message.answer(text, **extra)
    except TelegramAPIError as exc:
        log.warning(_MUTED, message.chat.id, exc)
        return False
    if out is not None and sent is not None:
        out.append(sent)
    return True


async def _reply(message: Message, text: str) -> tuple[int, list[Message]]:
    """分段送出並回傳成功送出的段數與訊息物件；第一段串起使用者那則訊息，群組裡才看得出在回誰。"""
    parts = list(chunk(text))
    sent: list[Message] = []
    for index, part in enumerate(parts):
        if not await _send(message, part, quote=index == 0, out=sent):
            log.info(_PARTS, message.chat.id, index + 1, len(parts), index)
            return index, sent
    return len(parts), sent


def _display(user: Any) -> str:
    """取發話者的可讀名稱，供印象記憶標註是誰說的。"""
    if user is None:
        return ""
    return (
        getattr(user, "full_name", "")
        or getattr(user, "username", "")
        or str(getattr(user, "id", ""))
    )


def _uid(message: Message) -> int | None:
    return message.from_user.id if message.from_user else None


def _denied(chat_id: int | None, uid: int | None, exc: PermissionDenied) -> None:
    """權限被拒只留 log；使用者照樣收到說明文字。"""
    log.info(_DENIED, chat_id, uid, exc.action.value)


def _vanished(service: BotService, message: Message, decision: Any, uid: int | None) -> bool:
    """帶無痕前綴就整則丟掉：不送模型、不寫歷史也不寫旁觀，只留一行 log（AC-27）。"""
    mark = getattr(service, "privacy_prefix", PREFIX)
    if not (hidden(decision.text, mark) or hidden(body_of(message), mark)):
        return False
    log.info(ignored(chat_id=message.chat.id, user_id=uid))
    return True


async def _observe(service: BotService, message: Message, uid: int | None) -> None:
    """旁觀累積：不回覆，且任何失敗都不得中斷 polling（AC-17.9）。"""
    try:
        await service.observe(
            message.chat.id, uid, _display(message.from_user), body_of(message)
        )
    except Exception:
        return


def _keyboard(patch_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ 核准套用", callback_data=callback_data(patch_id, approve=True)),
                InlineKeyboardButton(text="❌ 拒絕", callback_data=callback_data(patch_id, approve=False)),
            ]
        ]
    )


@asynccontextmanager
async def _thinking(bot: Bot, message: Message) -> AsyncIterator[None]:
    """立刻顯示「輸入中…」並每 _BEAT 秒刷新，直到回覆送出。

    真實 log 曾有單則 65 秒無任何回饋，使用者會以為機器人沒反應。
    第一次在 yield 前就送完，所以不管模型多快都看得到。
    """
    topic = getattr(message, "is_topic_message", False)
    thread = getattr(message, "message_thread_id", None) if topic else None

    async def poke() -> bool:
        try:
            await bot.send_chat_action(message.chat.id, _TYPING, message_thread_id=thread)
        except Exception as exc:
            log.warning(_NO_TYPING, message.chat.id, exc)
            return False
        return True

    async def beat() -> None:
        while True:
            await asyncio.sleep(_BEAT)
            if not await poke():
                return

    task = asyncio.create_task(beat()) if await poke() else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


def build_router(service: BotService) -> Router:
    router = Router()

    async def guarded(message: Message, coro, bot: Bot) -> list[Message]:
        started = time.perf_counter()
        try:
            async with _thinking(bot, message):
                answer = await coro
            parts, sent = await _reply(message, answer)
        except PermissionDenied as exc:
            _denied(message.chat.id, _uid(message), exc)
            await _reply(message, describe_denial(exc.action))
            return []
        log.info(answered(ms=round((time.perf_counter() - started) * 1000), parts=parts))
        return sent

    @router.message(Command("start"))
    async def on_start(message: Message) -> None:
        await _reply(message, service.start_text())

    @router.message(Command("help"))
    async def on_help(message: Message) -> None:
        await _reply(message, service.help_text())

    @router.message(Command("mcp"))
    async def on_mcp(message: Message, command: CommandObject, bot: Bot) -> None:
        uid = message.from_user.id if message.from_user else None
        args = (command.args or "").strip()
        verb, _, rest = args.partition(" ")
        if verb == "list":
            await guarded(message, service.mcp_list(uid), bot)
        elif verb == "remove":
            await guarded(message, service.mcp_remove(uid, rest.strip()), bot)
        elif verb == "add":
            await guarded(message, service.mcp_add(uid, rest.strip()), bot)
        else:
            await _reply(message, usage_text("mcp", verb))

    @router.message(Command("skill"))
    async def on_skill(message: Message, command: CommandObject, bot: Bot) -> None:
        uid = message.from_user.id if message.from_user else None
        args = (command.args or "").strip()
        verb, _, rest = args.partition(" ")
        rest = rest.strip()
        if verb == "list":
            await guarded(message, service.skill_list(uid), bot)
        elif verb in ("on", "off"):
            await guarded(message, service.skill_toggle(uid, rest, verb == "on"), bot)
        elif verb == "remove":
            await guarded(message, service.skill_remove(uid, rest), bot)
        elif verb == "add" and rest.startswith(("http://", "https://")):
            await guarded(message, service.skill_add_url(uid, rest), bot)
        elif verb == "add":
            await guarded(message, service.skill_add_text(uid, rest), bot)
        else:
            await _reply(message, usage_text("skill", verb))

    @router.message(Command("ctx"))
    async def on_ctx(message: Message, command: CommandObject, bot: Bot) -> None:
        uid = message.from_user.id if message.from_user else None
        verb, _, rest = (command.args or "").strip().partition(" ")
        if not verb:
            await guarded(message, service.ctx_show(uid), bot)
        elif verb == "set":
            await guarded(message, service.ctx_set(uid, rest.strip()), bot)
        else:
            await _reply(message, usage_text("ctx", verb))

    @router.message(Command("patch"))
    async def on_patch(message: Message, command: CommandObject, bot: Bot) -> None:
        uid = message.from_user.id if message.from_user else None
        args = (command.args or "").strip()
        if args == "list":
            await guarded(message, service.patch_list(uid), bot)
            return
        try:
            async with _thinking(bot, message):
                patch_id, text = await service.patch_request(message.chat.id, uid, args)
        except PermissionDenied as exc:
            _denied(message.chat.id, uid, exc)
            await _reply(message, describe_denial(exc.action))
            return
        parts = chunk(text)
        for part in parts[:-1]:
            if not await _send(message, part):
                return
        await _send(
            message, parts[-1], reply_markup=_keyboard(patch_id) if patch_id else None
        )

    @router.callback_query(F.data.func(lambda d: parse_callback(d) is not None))
    async def on_decision(query: CallbackQuery) -> None:
        parsed = parse_callback(query.data or "")
        if parsed is None:
            return
        patch_id, approve = parsed
        uid = query.from_user.id if query.from_user else None
        try:
            text = await service.patch_decide(patch_id, uid, approve=approve)
        except PermissionDenied as exc:
            _denied(query.message.chat.id if query.message else None, uid, exc)
            await query.answer(describe_denial(exc.action), show_alert=True)
            return
        await query.answer()
        if query.message:
            await _reply(query.message, text)

    @router.message(F.document)
    async def on_document(message: Message, bot: Bot) -> None:
        """群組裡沒被點名的檔案不出聲；被點名才檢查並安裝（AC-30）。"""
        me = await bot.me()
        decision = classify_message(
            message, bot_id=me.id, bot_username=me.username or ""
        )
        if decision.is_ambient:
            log.info(_UNASKED, message.chat.id, decision.trigger.name)
            return
        doc = message.document
        uid = message.from_user.id if message.from_user else None
        reject = file_reject(
            (doc.file_name or "") if doc else "", (doc.file_size or 0) if doc else 0
        )
        if reject:
            await _reply(message, reject)
            return
        buffer = await bot.download(doc)
        data = buffer.read() if buffer else b""
        await guarded(message, service.skill_add_file(uid, data, doc.file_name), bot)

    @router.message(F.text | F.caption)
    async def on_text(message: Message, bot: Bot) -> None:
        uid = _uid(message)
        me = await bot.me()
        decision = classify_message(
            message, bot_id=me.id, bot_username=me.username or ""
        )
        if _vanished(service, message, decision, uid):
            return
        if decision.is_ambient:
            await _observe(service, message, uid)
            return
        log.info(
            heard(
                chat_id=message.chat.id,
                chat_type=message.chat.type,
                user_id=uid,
                name=_display(message.from_user),
                trigger=decision.trigger.name,
                text=decision.text or body_of(message),
            )
        )
        if decision.text:
            name = _display(message.from_user)
            chat_id = message.chat.id
            parent = getattr(message, "reply_to_message", None) if decision.reply_to_bot else None
            sid = await service.open_session(
                chat_id,
                uid,
                private=decision.trigger is Trigger.PRIVATE,
                reply_to=getattr(parent, "message_id", None) if parent else None,
                key=f"{chat_id}:{getattr(message, 'message_id', 0)}",
            )
            sent = await guarded(
                message,
                service.chat(chat_id, uid, decision.text, name, session_id=sid),
                bot,
            )
            await service.anchor(chat_id, [m.message_id for m in sent], sid, uid)
        else:
            await _reply(message, CALLED_WITHOUT_TEXT)

    @router.message()
    async def on_other(message: Message, bot: Bot) -> None:
        """沒有文字的附件。至少留 log，被叫到時也要說一聲，不能靜默丟棄。"""
        kind = kind_of(message)
        me = await bot.me()
        decision = classify_message(
            message, bot_id=me.id, bot_username=me.username or ""
        )
        log.info(_UNREAD, message.chat.id, kind, decision.trigger.name)
        if decision.is_ambient:
            return
        await _reply(message, explain(kind))

    @router.my_chat_member()
    async def on_membership(event: ChatMemberUpdated, bot: Bot) -> None:
        """只有管理員能把我拉進群；其他人拉就說一聲再退出（AC-22）。"""
        old, new = event.old_chat_member, event.new_chat_member
        if not joined(old.status, new.status, event.chat.type):
            return
        uid = event.from_user.id if event.from_user else None
        if service.may_join(uid):
            return
        log.warning(_UNINVITED, event.chat.id, uid)
        with suppress(Exception):
            await bot.send_message(event.chat.id, refusal())
        with suppress(Exception):
            await bot.leave_chat(event.chat.id)

    @router.message.outer_middleware()
    async def _trace(
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        """每則訊息綁一個追蹤碼；同一次處理的 log 都帶同一個碼。"""
        with traced():
            return await handler(event, data)

    return router


def build_dispatcher(service: BotService) -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(service))
    return dispatcher
