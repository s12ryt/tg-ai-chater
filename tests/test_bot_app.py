"""AC-8 路由層：指令分派、權限拒絕回覆、按鈕授權、附件處理。"""

import pytest

from tgbot.bot.app import build_router
from tgbot.bot.text import callback_data
from tgbot.core.auth import Action, PermissionDenied


class FakeService:
    def __init__(self, *, deny=None):
        self.deny = deny
        self.calls: list[tuple[str, tuple]] = []
        self.patch_result: tuple[int | None, str] = (7, "diff 預覽")

    def _check(self, name, args):
        self.calls.append((name, args))
        if self.deny == name:
            raise PermissionDenied(Action.MANAGE)

    def start_text(self):
        return "START"

    def help_text(self):
        return "HELP"

    async def chat(self, chat_id, uid, text, name="", **kw):
        self._check("chat", (chat_id, uid, text))
        return "聊天回覆"

    async def open_session(self, *args, **kwargs):
        return ""

    async def anchor(self, *args, **kwargs):
        return None

    async def mcp_add(self, uid, payload):
        self._check("mcp_add", (uid, payload))
        return "mcp added"

    async def mcp_list(self, uid):
        self._check("mcp_list", (uid,))
        return "mcp list"

    async def mcp_remove(self, uid, name):
        self._check("mcp_remove", (uid, name))
        return "mcp removed"

    async def skill_add_text(self, uid, payload):
        self._check("skill_add_text", (uid, payload))
        return "skill text"

    async def skill_add_url(self, uid, url):
        self._check("skill_add_url", (uid, url))
        return "skill url"

    async def skill_add_file(self, uid, data, filename):
        self._check("skill_add_file", (uid, data, filename))
        return "skill file"

    async def skill_list(self, uid):
        self._check("skill_list", (uid,))
        return "skill list"

    async def skill_toggle(self, uid, name, enabled):
        self._check("skill_toggle", (uid, name, enabled))
        return "skill toggled"

    async def skill_remove(self, uid, name):
        self._check("skill_remove", (uid, name))
        return "skill removed"

    async def patch_request(self, chat_id, uid, request):
        self._check("patch_request", (chat_id, uid, request))
        return self.patch_result

    async def patch_decide(self, patch_id, uid, *, approve):
        self.calls.append(("patch_decide", (patch_id, uid, approve)))
        if self.deny == "patch_decide":
            raise PermissionDenied(Action.APPROVE_PATCH)
        return "決定完成"

    async def patch_list(self, uid):
        self._check("patch_list", (uid,))
        return "patch list"


class FakeMessage:
    def __init__(self, text="", *, uid=11, chat_id=22, document=None, chat_type="private"):
        self.text = text
        self.chat = type("C", (), {"id": chat_id, "type": chat_type})()
        self.from_user = type("U", (), {"id": uid})() if uid is not None else None
        self.document = document
        self.entities = None
        self.reply_to_message = None
        self.is_topic_message = False
        self.message_thread_id = None
        self.sent: list[tuple[str, object]] = []

    async def answer(self, text, reply_markup=None):
        self.sent.append((text, reply_markup))

    async def reply(self, text, reply_markup=None):
        self.sent.append((text, reply_markup))


class FakeBot:
    def __init__(self, uid=777, username="MyChatBot"):
        self._me = type("M", (), {"id": uid, "username": username})()
        self.actions: list[int] = []

    async def me(self):
        return self._me

    async def send_chat_action(self, chat_id, action, message_thread_id=None, **kw):
        self.actions.append(chat_id)
        return True


class FakeQuery:
    def __init__(self, data, uid=33):
        self.data = data
        self.from_user = type("U", (), {"id": uid})()
        self.message = FakeMessage()
        self.answers: list[tuple[str | None, bool]] = []

    async def answer(self, text=None, show_alert=False):
        self.answers.append((text, show_alert))


class Command:
    def __init__(self, args):
        self.args = args


def handler(router, name):
    for observer in (router.message, router.callback_query):
        for item in observer.handlers:
            if item.callback.__name__ == name:
                return item.callback
    raise AssertionError(f"handler {name} not found")


@pytest.fixture
def service():
    return FakeService()


@pytest.fixture
def router(service):
    return build_router(service)


class TestBasicCommands:
    async def test_start(self, router):
        msg = FakeMessage()
        await handler(router, "on_start")(msg)
        assert msg.sent[0][0] == "START"

    async def test_help(self, router):
        msg = FakeMessage()
        await handler(router, "on_help")(msg)
        assert msg.sent[0][0] == "HELP"

    async def test_plain_text_routes_to_chat(self, router, service):
        msg = FakeMessage("你好")
        await handler(router, "on_text")(msg, FakeBot())
        assert msg.sent[0][0] == "聊天回覆"
        assert service.calls[0][0] == "chat"

    async def test_long_reply_split_into_parts(self, router, service):
        service.chat = lambda *a, **kw: _long()
        msg = FakeMessage("x")
        await handler(router, "on_text")(msg, FakeBot())
        assert len(msg.sent) > 1


async def _long():
    return "y" * 9000


class TestMcpRouting:
    async def test_add_passes_payload(self, router, service):
        msg = FakeMessage()
        await handler(router, "on_mcp")(msg, Command('add {"mcpServers":{}}'), FakeBot())
        assert service.calls[-1] == ("mcp_add", (11, '{"mcpServers":{}}'))

    async def test_list(self, router, service):
        await handler(router, "on_mcp")(FakeMessage(), Command("list"), FakeBot())
        assert service.calls[-1][0] == "mcp_list"

    async def test_remove_passes_name(self, router, service):
        await handler(router, "on_mcp")(FakeMessage(), Command("remove git"), FakeBot())
        assert service.calls[-1] == ("mcp_remove", (11, "git"))

    async def test_unknown_verb_shows_usage(self, router, service):
        msg = FakeMessage()
        await handler(router, "on_mcp")(msg, Command("bogus"), FakeBot())
        assert "用法" in msg.sent[0][0]
        assert service.calls == []

    async def test_no_args_shows_usage(self, router):
        msg = FakeMessage()
        await handler(router, "on_mcp")(msg, Command(None), FakeBot())
        assert "用法" in msg.sent[0][0]

    async def test_permission_denied_message(self, service):
        service.deny = "mcp_add"
        msg = FakeMessage()
        await handler(build_router(service), "on_mcp")(msg, Command("add {}"), FakeBot())
        assert "管理" in msg.sent[0][0]


class TestSkillRouting:
    async def test_add_text(self, router, service):
        await handler(router, "on_skill")(FakeMessage(), Command("add ---\nname: a\n"), FakeBot())
        assert service.calls[-1][0] == "skill_add_text"

    async def test_add_url_detected(self, router, service):
        await handler(router, "on_skill")(FakeMessage(), Command("add https://x.com/s.md"), FakeBot())
        assert service.calls[-1] == ("skill_add_url", (11, "https://x.com/s.md"))

    async def test_on_toggle(self, router, service):
        await handler(router, "on_skill")(FakeMessage(), Command("on git"), FakeBot())
        assert service.calls[-1] == ("skill_toggle", (11, "git", True))

    async def test_off_toggle(self, router, service):
        await handler(router, "on_skill")(FakeMessage(), Command("off git"), FakeBot())
        assert service.calls[-1] == ("skill_toggle", (11, "git", False))

    async def test_remove(self, router, service):
        await handler(router, "on_skill")(FakeMessage(), Command("remove git"), FakeBot())
        assert service.calls[-1] == ("skill_remove", (11, "git"))

    async def test_list(self, router, service):
        await handler(router, "on_skill")(FakeMessage(), Command("list"), FakeBot())
        assert service.calls[-1][0] == "skill_list"

    async def test_usage_when_unknown(self, router):
        msg = FakeMessage()
        await handler(router, "on_skill")(msg, Command("zzz"), FakeBot())
        assert "用法" in msg.sent[0][0]


class TestDocumentRouting:
    class Doc:
        def __init__(self, name, size=100):
            self.file_name = name
            self.file_size = size

    class FakeBot:
        def __init__(self, data=b"content"):
            self.data = data

        async def me(self):
            return type("Me", (), {"id": 777, "username": "MyChatBot"})()

        async def download(self, doc):
            import io

            return io.BytesIO(self.data)

    async def test_md_document_accepted(self, router, service):
        msg = FakeMessage(document=self.Doc("s.md"))
        await handler(router, "on_document")(msg, self.FakeBot())
        assert service.calls[-1][0] == "skill_add_file"

    async def test_zip_document_accepted(self, router, service):
        msg = FakeMessage(document=self.Doc("s.zip"))
        await handler(router, "on_document")(msg, self.FakeBot())
        assert service.calls[-1][0] == "skill_add_file"

    async def test_other_extension_rejected(self, router, service):
        msg = FakeMessage(document=self.Doc("s.exe"))
        await handler(router, "on_document")(msg, self.FakeBot())
        assert "只接受" in msg.sent[0][0]
        assert service.calls == []

    async def test_oversized_document_rejected(self, router, service):
        msg = FakeMessage(document=self.Doc("s.md", size=99_000_000))
        await handler(router, "on_document")(msg, self.FakeBot())
        assert "過大" in msg.sent[0][0]
        assert service.calls == []

    async def test_document_bytes_passed_through(self, router, service):
        msg = FakeMessage(document=self.Doc("s.md"))
        await handler(router, "on_document")(msg, self.FakeBot(b"SKILL"))
        assert service.calls[-1][1][1] == b"SKILL"


class TestPatchRouting:
    async def test_request_attaches_keyboard(self, router, service):
        msg = FakeMessage()
        await handler(router, "on_patch")(msg, Command("改個東西"), FakeBot())
        markup = msg.sent[-1][1]
        assert markup is not None
        data = [b.callback_data for row in markup.inline_keyboard for b in row]
        assert callback_data(7, approve=True) in data
        assert callback_data(7, approve=False) in data

    async def test_failed_request_has_no_keyboard(self, router, service):
        service.patch_result = (None, "產生補丁失敗")
        msg = FakeMessage()
        await handler(router, "on_patch")(msg, Command("改"), FakeBot())
        assert msg.sent[-1][1] is None

    async def test_patch_list_routed(self, router, service):
        await handler(router, "on_patch")(FakeMessage(), Command("list"), FakeBot())
        assert service.calls[-1][0] == "patch_list"

    async def test_request_denied_message(self, service):
        service.deny = "patch_request"
        msg = FakeMessage()
        await handler(build_router(service), "on_patch")(msg, Command("改"), FakeBot())
        assert "管理" in msg.sent[0][0]

    async def test_long_preview_split_with_keyboard_on_last(self, router, service):
        service.patch_result = (7, "d" * 9000)
        msg = FakeMessage()
        await handler(router, "on_patch")(msg, Command("改"), FakeBot())
        assert len(msg.sent) > 1
        assert msg.sent[-1][1] is not None
        assert all(m[1] is None for m in msg.sent[:-1])


class TestCallbackRouting:
    async def test_approve_callback_uses_presser_id(self, router, service):
        query = FakeQuery(callback_data(7, approve=True), uid=55)
        await handler(router, "on_decision")(query)
        assert service.calls[-1] == ("patch_decide", (7, 55, True))

    async def test_reject_callback(self, router, service):
        query = FakeQuery(callback_data(7, approve=False), uid=55)
        await handler(router, "on_decision")(query)
        assert service.calls[-1] == ("patch_decide", (7, 55, False))

    async def test_result_posted_back(self, router):
        query = FakeQuery(callback_data(7, approve=True))
        await handler(router, "on_decision")(query)
        assert query.message.sent[0][0] == "決定完成"

    async def test_denied_callback_shows_alert(self, service):
        service.deny = "patch_decide"
        query = FakeQuery(callback_data(7, approve=True))
        await handler(build_router(service), "on_decision")(query)
        assert query.answers[-1][1] is True
        assert "核准" in query.answers[-1][0]

    async def test_malformed_callback_ignored(self, router, service):
        query = FakeQuery("garbage")
        await handler(router, "on_decision")(query)
        assert service.calls == []
