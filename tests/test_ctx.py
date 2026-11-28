"""上下文總量設定：db/settings.py、/ctx 服務與路由（AC-19.3、AC-19.4）。"""

from types import SimpleNamespace

import aiosqlite
import pytest

from tgbot.bot.app import build_router
from tgbot.bot.service import BotService
from tgbot.core.auth import PermissionDenied
from tgbot.db.schema import init_schema
from tgbot.db.settings import CONTEXT_LIMIT, get_setting, set_setting


class FakeSettings:
    def __init__(self, admins=(1,)):
        self.admins = set(admins)

    def is_admin(self, user_id):
        return user_id in self.admins

    def can_approve_patch(self, user_id):
        return False


class FakeMessage:
    def __init__(self, uid=1):
        self.from_user = SimpleNamespace(id=uid) if uid is not None else None
        self.chat = SimpleNamespace(id=-100, type="supergroup")
        self.is_topic_message = False
        self.message_thread_id = None
        self.sent = []

    async def answer(self, text, **kwargs):
        self.sent.append(text)

    async def reply(self, text, **kwargs):
        self.sent.append(text)


class FakeBot:
    async def send_chat_action(self, chat_id, action, message_thread_id=None, **kw):
        return True


class FakeService:
    def __init__(self):
        self.calls = []

    async def ctx_show(self, uid):
        self.calls.append(("show", uid))
        return "目前總量"

    async def ctx_set(self, uid, raw):
        self.calls.append(("set", uid, raw))
        return "已設定"


def handler(name, service):
    for item in build_router(service).message.handlers:
        if getattr(item.callback, "__name__", "") == name:
            return item.callback
    return None


@pytest.fixture
async def conn():
    db = await aiosqlite.connect(":memory:")
    await init_schema(db)
    yield db
    await db.close()


def service(conn, admins=(1,)):
    return BotService(
        settings=FakeSettings(admins), conn=conn, agent=None, mcp=None, author=None, applier=None
    )


async def test_setting_roundtrip_and_overwrite(conn):
    assert await get_setting(conn, CONTEXT_LIMIT) is None
    await set_setting(conn, CONTEXT_LIMIT, "128000")
    await set_setting(conn, CONTEXT_LIMIT, "64000")
    assert await get_setting(conn, CONTEXT_LIMIT) == "64000"


async def test_init_schema_is_idempotent_with_settings_table(conn):
    await init_schema(conn)
    await set_setting(conn, CONTEXT_LIMIT, "1")
    assert await get_setting(conn, CONTEXT_LIMIT) == "1"


async def test_ctx_show_before_set_says_unset(conn):
    assert "未設定" in await service(conn).ctx_show(1)


async def test_ctx_set_then_show(conn):
    svc = service(conn)
    assert "128,000" in await svc.ctx_set(1, "128000")
    assert "128,000" in await svc.ctx_show(1)


@pytest.mark.parametrize("raw", ["abc", "0", "-5", "1.5", "", "12 34"])
async def test_ctx_set_rejects_non_positive_integers(conn, raw):
    text = await service(conn).ctx_set(1, raw)
    assert "問題" in text and "怎麼修" in text
    assert await get_setting(conn, CONTEXT_LIMIT) is None


async def test_ctx_requires_admin(conn):
    svc = service(conn, admins=(1,))
    with pytest.raises(PermissionDenied):
        await svc.ctx_show(2)
    with pytest.raises(PermissionDenied):
        await svc.ctx_set(2, "1000")


async def test_router_routes_ctx_subcommands():
    svc = FakeService()
    msg = FakeMessage()
    await handler("on_ctx", svc)(msg, SimpleNamespace(args=""), FakeBot())
    await handler("on_ctx", svc)(msg, SimpleNamespace(args="set 128000"), FakeBot())
    assert svc.calls == [("show", 1), ("set", 1, "128000")]


async def test_router_rejects_unknown_verb_with_usage():
    msg = FakeMessage()
    await handler("on_ctx", FakeService())(msg, SimpleNamespace(args="magic"), FakeBot())
    assert "用法" in msg.sent[-1] and "問題" in msg.sent[-1]
