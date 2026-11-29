"""AC-31：每個對話各自一個 session，只有同一用戶用「回覆」回機器人才接續。

1. TestResolve      session 判定的四條規則（純函式）
2. TestSchema       舊資料庫自動補 session_id 欄位，重複呼叫無副作用
3. TestHistory      同 chat 不同 session 互不相通，裁切只算自己的
4. TestSeed         別的用戶回覆時，只引述他回覆的那一則
5. TestBotMessages  機器人送出的訊息綁到 session、查得回來
6. TestAgent        handle 依 session 讀寫；預設 "" 等於舊行為
7. TestMention      Decision 帶 reply_to_bot（@ 又回覆時 trigger 仍是 MENTION）
8. TestService      open_session / anchor / chat 透傳 session
9. TestSend         _reply 回傳段數與送出的訊息；假傳輸回 None 仍算送出
10. TestAppFlow     app 整合：@ 開新、同人回覆接續、他人回覆只帶一則、私聊連續
"""

from __future__ import annotations

import aiosqlite
import pytest

from tgbot.bot.app import _reply, build_router
from tgbot.bot.service import BotService
from tgbot.config import Settings
from tgbot.core.agent import ChatAgent
from tgbot.core.mention import Decision, Trigger, classify_message
from tgbot.core.session import resolve
from tgbot.db.bot_messages import bind, target_of
from tgbot.db.conn import open_db
from tgbot.db.history import add_message, clear_history, get_history, seed
from tgbot.db.models import BotMessageRow
from tgbot.db.schema import init_schema
from tgbot.llm import ChatMessage, LLMReply, ToolSpec

BOT_ID = 777
BOT_NAME = "MyChatBot"
GROUP = -100
USER = 11
OTHER = 22
QUOTED = "我回覆的是機器人這則訊息：「好」"
OLD_MESSAGES = """
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER NOT NULL,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        payload TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
"""


def settings(tmp_path) -> Settings:
    return Settings(
        tg_token="t",
        admin_ids=frozenset({USER, OTHER}),
        patch_approver_ids=frozenset({USER}),
        llm_provider="openai",
        llm_model="m",
        llm_api_key="k",
        llm_base_url="https://x",
        llm_timeout=1.0,
        db_path=tmp_path / "bot.db",
        skills_dir=tmp_path / "skills",
        project_root=tmp_path,
        max_history=40,
        max_tool_rounds=4,
        mcp_tool_timeout=5.0,
        skill_inject_budget=6000,
    )


class FakeLLM:
    def __init__(self, answer="好"):
        self._answer = answer
        self.seen: list[tuple[str, list[ChatMessage], list[ToolSpec]]] = []

    async def complete(self, *, system, messages, tools):
        self.seen.append((system, list(messages), list(tools)))
        return LLMReply(text=self._answer)


class FakeTools:
    def specs(self):
        return []

    async def call(self, name, arguments):
        return ""


class SpyAgent:
    """記下每輪拿到的 session_id。"""

    def __init__(self):
        self.sessions: list[str] = []

    async def handle(self, chat_id, text, *, context="", **kw):
        self.sessions.append(kw.get("session_id"))
        return "回覆"


class Boom:
    async def execute(self, *args):
        raise RuntimeError("db down")


class Out:
    def __init__(self, message_id: int):
        self.message_id = message_id


class Loud:
    """送得出東西的訊息；每送一段 message_id 加一。"""

    chat = type("C", (), {"id": GROUP})()

    def __init__(self):
        self.n = 100

    async def reply(self, text, **kw):
        return await self._out()

    async def answer(self, text, **kw):
        return await self._out()

    async def _out(self):
        self.n += 1
        return Out(self.n)


class Mute(Loud):
    """假傳輸不回傳訊息物件，仍要算成功送出。"""

    async def _out(self):
        return None


class Msg:
    def __init__(self, world, text, *, mid, uid, name, chat_type, reply, entities):
        self._w = world
        self.text = text
        self.message_id = mid
        self.chat = type("C", (), {"id": GROUP, "type": chat_type})()
        self.from_user = (
            type("U", (), {"id": uid, "full_name": name, "username": "u"})() if uid else None
        )
        self.entities = entities
        self.reply_to_message = (
            type("M", (), {"message_id": reply, "from_user": type("U", (), {"id": BOT_ID})()})()
            if reply
            else None
        )
        self.is_topic_message = False
        self.message_thread_id = None

    async def _out(self, text, **kw):
        self._w.out.append(5000 + len(self._w.out))
        return Out(self._w.out[-1])

    reply = _out
    answer = _out


def mention(text: str, token: str = f"@{BOT_NAME}") -> tuple[str, list]:
    whole = f"{token} {text}"
    return whole, [
        type(
            "E",
            (),
            {"type": "mention", "offset": 0, "length": len(token), "user": None},
        )()
    ]


def tg_msg(*, text="嗨", chat_type="supergroup", entities=None, reply_from=None):
    return type(
        "M",
        (),
        {
            "text": text,
            "chat": type("C", (), {"type": chat_type})(),
            "entities": entities,
            "reply_to_message": (
                type("R", (), {"from_user": type("U", (), {"id": reply_from})()})()
                if reply_from
                else None
            ),
        },
    )()


def bound(session_id, user_id, row_id=5):
    return BotMessageRow(
        chat_id=GROUP, message_id=900, session_id=session_id, user_id=user_id, row_id=row_id
    )


def handler(router, name):
    for observer in (router.message, router.callback_query):
        for item in observer.handlers:
            if item.callback.__name__ == name:
                return item.callback
    raise AssertionError(name)


class FakeBot:
    async def me(self):
        return type("Me", (), {"id": BOT_ID, "username": BOT_NAME})()

    async def send_chat_action(self, chat_id, action, message_thread_id=None, **kw):
        return True


def service(conn, tmp_path, agent=None) -> BotService:
    return BotService(
        settings=settings(tmp_path),
        conn=conn,
        agent=agent or SpyAgent(),
        mcp=None,
        author=None,
        applier=None,
    )


def texts(llm, turn):
    return [(m.role, m.content) for m in llm.seen[turn][1]]


class World:
    """整合測試的假 Telegram：真 service、真 agent、真資料庫，只換掉 LLM 與傳輸。"""

    def __init__(self, conn, tmp_path, answer="好"):
        self.llm = FakeLLM(answer)
        agent = ChatAgent(conn=conn, llm=self.llm, tools=FakeTools())
        self.svc = service(conn, tmp_path, agent)
        self.on_text = handler(build_router(self.svc), "on_text")
        self.out: list[int] = []

    async def say(self, text, *, mid, uid=USER, name="A", chat_type="supergroup", reply=None, entities=None):
        await self.on_text(
            Msg(self, text, mid=mid, uid=uid, name=name, chat_type=chat_type, reply=reply, entities=entities),
            FakeBot(),
        )

    def seen(self, turn):
        return texts(self.llm, turn)


@pytest.fixture
async def conn(tmp_path):
    db = await open_db(tmp_path / "bot.db")
    yield db
    await db.close()


class TestResolve:
    def test_private_chat_is_one_continuous_session(self):
        assert resolve(private=True, uid=USER, target=None, key="k") == ("", False)

    def test_private_chat_ignores_reply_binding(self):
        assert resolve(private=True, uid=USER, target=bound("s1", USER), key="k") == ("", False)

    def test_group_message_without_reply_opens_new_session(self):
        assert resolve(private=False, uid=USER, target=None, key="-100:1") == ("-100:1", False)

    def test_same_user_replying_continues_session(self):
        assert resolve(private=False, uid=USER, target=bound("s1", USER), key="-100:9") == ("s1", False)

    def test_other_user_replying_opens_new_session_with_seed(self):
        assert resolve(private=False, uid=OTHER, target=bound("s1", USER), key="-100:9") == ("-100:9", True)

    def test_anonymous_user_never_continues(self):
        got = resolve(private=False, uid=None, target=bound("s1", None), key="-100:9")
        assert got == ("-100:9", True)


class TestSchema:
    async def test_old_database_gets_session_column(self, tmp_path):
        db = await aiosqlite.connect(tmp_path / "old.db")
        await db.execute(OLD_MESSAGES)
        await db.execute("INSERT INTO messages(chat_id, role, content) VALUES (?,?,?)", (GROUP, "user", "舊訊息"))
        await db.commit()
        await init_schema(db)
        await init_schema(db)
        cur = await db.execute("SELECT content, session_id FROM messages WHERE chat_id=?", (GROUP,))
        assert (await cur.fetchone())[1] == ""
        cur = await db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bot_messages'")
        assert await cur.fetchone() is not None
        await db.close()

    async def test_new_database_has_session_index(self, conn):
        cur = await conn.execute("PRAGMA table_info(messages)")
        columns = {row[1] for row in await cur.fetchall()}
        assert "session_id" in columns


class TestHistory:
    async def test_sessions_in_same_chat_do_not_leak(self, conn):
        await add_message(conn, GROUP, "user", "A1", session_id="s1")
        await add_message(conn, GROUP, "user", "B1", session_id="s2")
        assert [r.content for r in await get_history(conn, GROUP, session_id="s1")] == ["A1"]
        assert [r.content for r in await get_history(conn, GROUP, session_id="s2")] == ["B1"]

    async def test_default_session_keeps_old_behaviour(self, conn):
        await add_message(conn, GROUP, "user", "舊")
        await add_message(conn, GROUP, "assistant", "答")
        assert [r.session_id for r in await get_history(conn, GROUP)] == ["", ""]

    async def test_trim_counts_only_its_own_session(self, conn):
        for i in range(3):
            await add_message(conn, GROUP, "user", f"s1-{i}", session_id="s1", max_history=2)
        await add_message(conn, GROUP, "user", "s2-0", session_id="s2", max_history=2)
        assert [r.content for r in await get_history(conn, GROUP, session_id="s1")] == ["s1-1", "s1-2"]
        assert [r.content for r in await get_history(conn, GROUP, session_id="s2")] == ["s2-0"]

    async def test_clear_history_removes_reply_bindings(self, conn):
        await add_message(conn, GROUP, "user", "x", session_id="s1")
        await bind(conn, GROUP, [900], "s1", USER)
        assert await clear_history(conn, GROUP) == 1
        assert await target_of(conn, GROUP, 900) is None


class TestSeed:
    async def test_seed_copies_only_that_assistant_row(self, conn):
        await add_message(conn, GROUP, "user", "A 問", session_id="s1")
        await add_message(
            conn, GROUP, "assistant", "給A的答", payload={"name": "A", "user_id": USER}, session_id="s1"
        )
        row = (await get_history(conn, GROUP, session_id="s1"))[-1].id
        assert await seed(conn, row, "s2") == 1
        rows = await get_history(conn, GROUP, session_id="s2")
        assert [(r.role, r.content, r.payload) for r in rows] == [
            ("user", "我回覆的是機器人這則訊息：「給A的答」", None)
        ]

    async def test_seed_of_missing_row_does_nothing(self, conn):
        assert await seed(conn, 999, "s2") == 0
        assert await get_history(conn, GROUP, session_id="s2") == []

    async def test_seed_refuses_user_rows(self, conn):
        await add_message(conn, GROUP, "user", "問題", session_id="s1")
        row = (await get_history(conn, GROUP, session_id="s1"))[0].id
        assert await seed(conn, row, "s2") == 0


class TestBotMessages:
    async def test_bind_then_lookup(self, conn):
        row = await add_message(conn, GROUP, "assistant", "答", session_id="s1")
        await bind(conn, GROUP, [900, 901], "s1", USER)
        got = await target_of(conn, GROUP, 901)
        assert (got.session_id, got.user_id, got.row_id) == ("s1", USER, row)

    async def test_unknown_message_is_none(self, conn):
        assert await target_of(conn, GROUP, 1) is None

    async def test_rebinding_overwrites(self, conn):
        await bind(conn, GROUP, [900], "s1", USER)
        await bind(conn, GROUP, [900], "s2", OTHER)
        got = await target_of(conn, GROUP, 900)
        assert (got.session_id, got.user_id) == ("s2", OTHER)

    async def test_bind_without_assistant_row_points_to_zero(self, conn):
        await bind(conn, GROUP, [900], "s1", USER)
        assert (await target_of(conn, GROUP, 900)).row_id == 0


class TestAgent:
    async def test_sessions_do_not_leak_into_model_input(self, conn):
        bot = ChatAgent(conn=conn, llm=FakeLLM(), tools=FakeTools())
        await bot.handle(GROUP, "A 的問題", speaker="A", speaker_id=USER, session_id="s1")
        await bot.handle(GROUP, "B 的問題", speaker="B", speaker_id=OTHER, session_id="s2")
        assert texts(bot._llm, 1) == [("user", "B：B 的問題")]

    async def test_default_session_keeps_history_shared(self, conn):
        llm = FakeLLM()
        bot = ChatAgent(conn=conn, llm=llm, tools=FakeTools())
        await bot.handle(GROUP, "一", speaker="A", speaker_id=USER)
        await bot.handle(GROUP, "二", speaker="A", speaker_id=USER)
        assert [role for role, _ in texts(llm, 1)] == ["user", "assistant", "user"]

    async def test_rows_carry_session_id(self, conn):
        bot = ChatAgent(conn=conn, llm=FakeLLM(), tools=FakeTools())
        await bot.handle(GROUP, "一", session_id="s1")
        assert {r.session_id for r in await get_history(conn, GROUP, session_id="s1")} == {"s1"}


class TestMention:
    def test_reply_to_bot_is_marked(self):
        got = classify_message(tg_msg(reply_from=BOT_ID), bot_id=BOT_ID, bot_username=BOT_NAME)
        assert got.trigger is Trigger.REPLY and got.reply_to_bot is True

    def test_mention_with_reply_is_still_marked_as_reply(self):
        got = classify_message(
            tg_msg(text=mention("嗨")[0], entities=mention("嗨")[1], reply_from=BOT_ID),
            bot_id=BOT_ID,
            bot_username=BOT_NAME,
        )
        assert got.trigger is Trigger.MENTION and got.reply_to_bot is True

    def test_plain_mention_is_not_reply(self):
        whole, entities = mention("嗨")
        got = classify_message(tg_msg(text=whole, entities=entities), bot_id=BOT_ID, bot_username=BOT_NAME)
        assert got.trigger is Trigger.MENTION and got.reply_to_bot is False

    def test_default_is_false(self):
        assert Decision(Trigger.PRIVATE, "x").reply_to_bot is False


class TestService:
    async def test_chat_passes_session_to_agent(self, conn, tmp_path):
        spy = SpyAgent()
        await service(conn, tmp_path, spy).chat(GROUP, USER, "嗨", session_id="s1")
        assert spy.sessions == ["s1"]

    async def test_open_session_returns_empty_for_private(self, conn, tmp_path):
        await bind(conn, GROUP, [900], "s1", USER)
        got = await service(conn, tmp_path).open_session(
            GROUP, USER, private=True, reply_to=900, key="k"
        )
        assert got == ""

    async def test_open_session_continues_same_user(self, conn, tmp_path):
        await bind(conn, GROUP, [900], "s1", USER)
        got = await service(conn, tmp_path).open_session(
            GROUP, USER, private=False, reply_to=900, key="k"
        )
        assert got == "s1"
        assert await get_history(conn, GROUP, session_id="k") == []

    async def test_open_session_opens_new_for_mention(self, conn, tmp_path):
        got = await service(conn, tmp_path).open_session(
            GROUP, USER, private=False, reply_to=None, key="-100:7"
        )
        assert got == "-100:7"
        assert await get_history(conn, GROUP, session_id=got) == []

    async def test_open_session_seeds_for_another_user(self, conn, tmp_path):
        await add_message(conn, GROUP, "assistant", "給A的答", payload={"name": "A"}, session_id="s1")
        await bind(conn, GROUP, [900], "s1", USER)
        got = await service(conn, tmp_path).open_session(
            GROUP, OTHER, private=False, reply_to=900, key="-100:9"
        )
        assert got == "-100:9"
        rows = await get_history(conn, GROUP, session_id=got)
        assert [(r.role, r.content) for r in rows] == [("user", "我回覆的是機器人這則訊息：「給A的答」")]

    async def test_open_session_without_binding_starts_clean(self, conn, tmp_path):
        got = await service(conn, tmp_path).open_session(
            GROUP, USER, private=False, reply_to=999, key="-100:8"
        )
        assert got == "-100:8"
        assert await get_history(conn, GROUP, session_id=got) == []

    async def test_anchor_binds_sent_messages(self, conn, tmp_path):
        row = await add_message(conn, GROUP, "assistant", "答", session_id="s1")
        await service(conn, tmp_path).anchor(GROUP, [900, 901], "s1", USER)
        got = await target_of(conn, GROUP, 901)
        assert (got.session_id, got.user_id, got.row_id) == ("s1", USER, row)

    async def test_anchor_skips_private_session(self, conn, tmp_path):
        await service(conn, tmp_path).anchor(GROUP, [900], "", USER)
        assert await target_of(conn, GROUP, 900) is None

    async def test_anchor_skips_anonymous_user(self, conn, tmp_path):
        await service(conn, tmp_path).anchor(GROUP, [900], "s1", None)
        assert await target_of(conn, GROUP, 900) is None

    async def test_anchor_swallows_errors(self, tmp_path):
        svc = BotService(
            settings=settings(tmp_path), conn=Boom(), agent=SpyAgent(), mcp=None, author=None, applier=None
        )
        await svc.anchor(GROUP, [900], "s1", USER)


class TestSend:
    async def test_reply_collects_sent_messages(self):
        parts, sent = await _reply(Loud(), "一二三")
        assert (parts, [m.message_id for m in sent]) == (1, [101])

    async def test_reply_still_counts_when_transport_returns_nothing(self):
        assert await _reply(Mute(), "一二三") == (1, [])


class TestAppFlow:
    async def test_each_mention_opens_its_own_session(self, conn, tmp_path):
        w = World(conn, tmp_path)
        whole, entities = mention("第一問")
        await w.say(whole, mid=1, entities=entities)
        whole, entities = mention("第二問")
        await w.say(whole, mid=2, entities=entities)
        assert w.seen(1) == [("user", "A：第二問")]

    async def test_same_user_reply_continues_the_session(self, conn, tmp_path):
        w = World(conn, tmp_path)
        whole, entities = mention("第一問")
        await w.say(whole, mid=1, entities=entities)
        await w.say("那再追問", mid=2, reply=w.out[0])
        assert w.seen(1) == [("user", "A：第一問"), ("assistant", "（回A）好"), ("user", "A：那再追問")]

    async def test_other_user_reply_quotes_only_that_reply(self, conn, tmp_path):
        w = World(conn, tmp_path)
        whole, entities = mention("第一問")
        await w.say(whole, mid=1, entities=entities)
        await w.say("我也想問", mid=2, uid=OTHER, name="B", reply=w.out[0])
        assert w.seen(1) == [("user", QUOTED), ("user", "B：我也想問")]
        first, second = [await target_of(conn, GROUP, i) for i in w.out]
        assert (first.session_id, second.session_id, second.user_id) == (
            f"{GROUP}:1",
            f"{GROUP}:2",
            OTHER,
        )

    async def test_reply_to_unbound_bot_message_starts_clean(self, conn, tmp_path):
        w = World(conn, tmp_path)
        await w.say("舊訊息呢", mid=1, reply=99999)
        assert w.seen(0) == [("user", "A：舊訊息呢")]

    async def test_private_chat_stays_continuous(self, conn, tmp_path):
        w = World(conn, tmp_path)
        await w.say("你好", mid=1, chat_type="private")
        await w.say("剛剛說什麼", mid=2, chat_type="private")
        assert w.seen(1) == [("user", "A：你好"), ("assistant", "（回A）好"), ("user", "A：剛剛說什麼")]
