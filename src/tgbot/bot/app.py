"""aiogram 掛載層：把 BotService 接到 Telegram 事件。

功能實作位置：
- _reply() / _display(): 長訊息分段送出（AC-8.7）與發話者名稱
- _observe()          : 群組旁觀累積，失敗不中斷 polling（AC-17.9）
- build_router()      : 建立所有 handler（AC-8.1 ~ 8.8、AC-17.6 ~ 17.8、AC-19.4）
- build_dispatcher()  : 組裝 Dispatcher
"""

from __future__ import annotations

from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..core.auth import PermissionDenied, describe_denial
from ..core.mention import classify_message
from .service import BotService
from .text import callback_data, chunk, parse_callback
from .usage import CALLED_WITHOUT_TEXT, file_reject, usage_text


async def _reply(message: Message, text: str) -> None:
    for part in chunk(text):
        await message.answer(part)


def _display(user: Any) -> str:
    """取發話者的可讀名稱，供印象記憶標註是誰說的。"""
    if user is None:
        return ""
    return (
        getattr(user, "full_name", "")
        or getattr(user, "username", "")
        or str(getattr(user, "id", ""))
    )


async def _observe(service: BotService, message: Message, uid: int | None) -> None:
    """旁觀累積：不回覆，且任何失敗都不得中斷 polling（AC-17.9）。"""
    try:
        await service.observe(
            message.chat.id, uid, _display(message.from_user), message.text or ""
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


def build_router(service: BotService) -> Router:
    router = Router()

    async def guarded(message: Message, coro):
        try:
            await _reply(message, await coro)
        except PermissionDenied as exc:
            await message.answer(describe_denial(exc.action))

    @router.message(Command("start"))
    async def on_start(message: Message) -> None:
        await _reply(message, service.start_text())

    @router.message(Command("help"))
    async def on_help(message: Message) -> None:
        await _reply(message, service.help_text())

    @router.message(Command("mcp"))
    async def on_mcp(message: Message, command: CommandObject) -> None:
        uid = message.from_user.id if message.from_user else None
        args = (command.args or "").strip()
        verb, _, rest = args.partition(" ")
        if verb == "list":
            await guarded(message, service.mcp_list(uid))
        elif verb == "remove":
            await guarded(message, service.mcp_remove(uid, rest.strip()))
        elif verb == "add":
            await guarded(message, service.mcp_add(uid, rest.strip()))
        else:
            await _reply(message, usage_text("mcp", verb))

    @router.message(Command("skill"))
    async def on_skill(message: Message, command: CommandObject) -> None:
        uid = message.from_user.id if message.from_user else None
        args = (command.args or "").strip()
        verb, _, rest = args.partition(" ")
        rest = rest.strip()
        if verb == "list":
            await guarded(message, service.skill_list(uid))
        elif verb in ("on", "off"):
            await guarded(message, service.skill_toggle(uid, rest, verb == "on"))
        elif verb == "remove":
            await guarded(message, service.skill_remove(uid, rest))
        elif verb == "add" and rest.startswith(("http://", "https://")):
            await guarded(message, service.skill_add_url(uid, rest))
        elif verb == "add":
            await guarded(message, service.skill_add_text(uid, rest))
        else:
            await _reply(message, usage_text("skill", verb))

    @router.message(Command("ctx"))
    async def on_ctx(message: Message, command: CommandObject) -> None:
        uid = message.from_user.id if message.from_user else None
        verb, _, rest = (command.args or "").strip().partition(" ")
        if not verb:
            await guarded(message, service.ctx_show(uid))
        elif verb == "set":
            await guarded(message, service.ctx_set(uid, rest.strip()))
        else:
            await _reply(message, usage_text("ctx", verb))

    @router.message(Command("patch"))
    async def on_patch(message: Message, command: CommandObject) -> None:
        uid = message.from_user.id if message.from_user else None
        args = (command.args or "").strip()
        if args == "list":
            await guarded(message, service.patch_list(uid))
            return
        try:
            patch_id, text = await service.patch_request(message.chat.id, uid, args)
        except PermissionDenied as exc:
            await message.answer(describe_denial(exc.action))
            return
        parts = chunk(text)
        for part in parts[:-1]:
            await message.answer(part)
        await message.answer(
            parts[-1], reply_markup=_keyboard(patch_id) if patch_id else None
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
            await query.answer(describe_denial(exc.action), show_alert=True)
            return
        await query.answer()
        if query.message:
            for part in chunk(text):
                await query.message.answer(part)

    @router.message(F.document)
    async def on_document(message: Message, bot: Bot) -> None:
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
        await guarded(message, service.skill_add_file(uid, data, doc.file_name))

    @router.message(F.text)
    async def on_text(message: Message, bot: Bot) -> None:
        uid = message.from_user.id if message.from_user else None
        me = await bot.me()
        decision = classify_message(
            message, bot_id=me.id, bot_username=me.username or ""
        )
        if decision.is_ambient:
            await _observe(service, message, uid)
        elif decision.text:
            await guarded(message, service.chat(message.chat.id, uid, decision.text))
        else:
            await _reply(message, CALLED_WITHOUT_TEXT)

    return router


def build_dispatcher(service: BotService) -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(service))
    return dispatcher
