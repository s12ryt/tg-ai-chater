"""拉群守門的端到端行為：真實 ChatMemberUpdated 走過 Dispatcher。

對應真實需求：只能由設定的管理員拉機器人進群，否則自動退出（AC-22）。

功能實作位置：
- GuardSession        : 假 session，記錄 SendMessage 與 LeaveChat
- GuardSvc            : 假服務，只提供 may_join 判定
- joined_event()      : 組出真實 ChatMemberUpdated
- TestAdminInvite     : 管理員拉群要留下（AC-22.1）
- TestStrangerInvite  : 非管理員要先說一句再退出（AC-22.2 ~ 22.4、22.8）
- TestNotAJoin        : 私聊與狀態升降不可誤觸發退出（AC-22.5 ~ 22.7）
- TestGuardFailsafe   : 發訊息或退出失敗都不得爆 handler（AC-22.9、22.10）
"""

from __future__ import annotations

from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import Chat, ChatMemberUpdated, Message, Update, User

from tgbot.bot.app import build_dispatcher

pytestmark = pytest.mark.asyncio

BOT_ID = 777
ADMIN = 101
STRANGER = 202
GROUP = -100
TOKEN = "777:TESTTESTTESTTESTTESTTESTTESTTESTTES"
NOW = 1_700_000_000


class GuardSession(BaseSession):
    """記錄機器人實際對 Telegram 做了什麼。"""

    def __init__(self, *, mute: bool = False, stuck: bool = False) -> None:
        super().__init__()
        self.sent: list[str] = []
        self.left: list[int] = []
        self._mute = mute
        self._stuck = stuck

    async def close(self) -> None:
        return None

    async def make_request(self, bot: Any, method: Any, timeout: int | None = None) -> Any:
        name = type(method).__name__
        if name == "GetMe":
            return User(id=BOT_ID, is_bot=True, first_name="Cute", username="cute_ai_bot")
        if name == "SendMessage":
            if self._mute:
                raise RuntimeError("沒有發言權")
            self.sent.append(method.text)
            return Message(
                message_id=2, date=NOW, chat=Chat(id=GROUP, type="supergroup"), text=method.text
            )
        if name == "LeaveChat":
            if self._stuck:
                raise RuntimeError("退不出去")
            self.left.append(method.chat_id)
            return True
        return True

    async def stream_content(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover
        yield b""


class GuardSvc:
    """只需要守門判定，其餘用不到。"""

    def __init__(self, admins: tuple[int, ...] = (ADMIN,)) -> None:
        self._admins = admins

    def may_join(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self._admins

    async def chat(self, chat_id: int, user_id: int | None, text: str, name: str = "") -> str:
        return "好啊"

    async def observe(self, *args: Any, **kwargs: Any) -> None:
        return None

    def start_text(self) -> str:
        return "開始"

    def help_text(self) -> str:
        return "說明"

    def kinds(self) -> tuple[str, ...]:
        return ()


_RIGHTS = (
    "can_be_edited",
    "is_anonymous",
    "can_manage_chat",
    "can_delete_messages",
    "can_manage_video_chats",
    "can_restrict_members",
    "can_promote_members",
    "can_change_info",
    "can_invite_users",
    "can_post_stories",
    "can_edit_stories",
    "can_delete_stories",
    "can_send_welcome_messages",
)


def _member(status: str) -> dict[str, Any]:
    """組出 ChatMember 的原始 dict，讓 pydantic 自己挑子型別；必填欄位依狀態補齊。"""
    raw: dict[str, Any] = {
        "status": status,
        "user": {"id": BOT_ID, "is_bot": True, "first_name": "Cute"},
    }
    if status == "kicked":
        raw["until_date"] = 0
    if status == "administrator":
        raw.update(dict.fromkeys(_RIGHTS, False))
    return raw


def joined_event(
    *,
    old: str = "left",
    new: str = "member",
    chat_type: str = "supergroup",
    by: int | None = STRANGER,
) -> ChatMemberUpdated:
    raw: dict[str, Any] = {
        "chat": {"id": GROUP if chat_type != "private" else 5, "type": chat_type},
        "date": NOW,
        "old_chat_member": _member(old),
        "new_chat_member": _member(new),
    }
    if by is not None:
        raw["from"] = {"id": by, "is_bot": False, "first_name": "某人"}
    else:
        raw["from"] = {"id": 0, "is_bot": False, "first_name": "匿名"}
    event = ChatMemberUpdated.model_validate(raw)
    if by is None:
        return event.model_copy(update={"from_user": None})
    return event


async def _feed(event: ChatMemberUpdated, svc: Any, session: GuardSession) -> None:
    bot = Bot(token=TOKEN, session=session)
    dispatcher = build_dispatcher(svc)
    await dispatcher.feed_update(bot, Update(update_id=1, my_chat_member=event))


class TestAdminInvite:
    async def test_admin_invite_stays(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(by=ADMIN), svc, session)
        assert session.left == []

    async def test_admin_invite_says_nothing(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(by=ADMIN), svc, session)
        assert session.sent == []


class TestStrangerInvite:
    async def test_stranger_invite_leaves(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(by=STRANGER), svc, session)
        assert session.left == [GROUP]

    async def test_stranger_invite_explains_first(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(by=STRANGER), svc, session)
        assert session.sent and "管理員" in session.sent[0]

    async def test_refusal_is_three_part(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(by=STRANGER), svc, session)
        text = session.sent[0]
        assert "問題：" in text and "原因：" in text and "怎麼修：" in text

    async def test_empty_admin_list_leaves(self) -> None:
        session, svc = GuardSession(), GuardSvc(admins=())
        await _feed(joined_event(by=ADMIN), svc, session)
        assert session.left == [GROUP]

    async def test_channel_is_guarded_too(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(chat_type="channel", by=STRANGER), svc, session)
        assert session.left == [GROUP]


class TestNotAJoin:
    async def test_private_unblock_never_leaves(self) -> None:
        """私聊被 block 再 unblock 也會送 kicked→member，絕不可退出。"""
        session, svc = GuardSession(), GuardSvc()
        await _feed(
            joined_event(old="kicked", new="member", chat_type="private", by=STRANGER),
            svc,
            session,
        )
        assert session.left == []

    async def test_promotion_is_not_a_join(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(old="member", new="administrator", by=STRANGER), svc, session)
        assert session.left == []

    async def test_leaving_is_not_a_join(self) -> None:
        session, svc = GuardSession(), GuardSvc()
        await _feed(joined_event(old="member", new="left", by=STRANGER), svc, session)
        assert session.left == []


class TestGuardFailsafe:
    async def test_leaves_even_when_muted(self) -> None:
        session, svc = GuardSession(mute=True), GuardSvc()
        await _feed(joined_event(by=STRANGER), svc, session)
        assert session.left == [GROUP]

    async def test_leave_failure_does_not_raise(self) -> None:
        session, svc = GuardSession(stuck=True), GuardSvc()
        await _feed(joined_event(by=STRANGER), svc, session)
        assert session.left == []
