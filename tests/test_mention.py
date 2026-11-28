"""AC-14：群組觸發判定（@提及 / 回覆機器人 / 私聊 / 旁觀）。"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from tgbot.core.mention import Decision, Trigger, classify, classify_message

BOT = "MyChatBot"
BOT_ID = 777


@dataclass
class Ent:
    type: str
    offset: int
    length: int
    user: object = None


@dataclass
class User:
    id: int


def mention(text: str, token: str) -> Ent:
    return Ent(type="mention", offset=text.index(token), length=len(token))


def group(text: str, *, entities=(), reply=False, username=BOT, bot_id=BOT_ID) -> Decision:
    return classify(
        chat_type="supergroup",
        text=text,
        entities=entities,
        reply_to_bot=reply,
        bot_username=username,
        bot_id=bot_id,
    )


class TestPrivate:
    def test_private_always_replies(self):
        d = classify(chat_type="private", text="你好", bot_username=BOT, bot_id=BOT_ID)
        assert d.trigger is Trigger.PRIVATE
        assert d.should_reply is True
        assert d.is_ambient is False
        assert d.text == "你好"

    def test_private_strips_mention_too(self):
        text = f"@{BOT} 你好"
        d = classify(
            chat_type="private",
            text=text,
            entities=(mention(text, f"@{BOT}"),),
            bot_username=BOT,
            bot_id=BOT_ID,
        )
        assert d.trigger is Trigger.PRIVATE
        assert d.text == "你好"


class TestGroupMention:
    def test_leading_mention_triggers(self):
        text = f"@{BOT} 幫我查天氣"
        d = group(text, entities=(mention(text, f"@{BOT}"),))
        assert d.trigger is Trigger.MENTION
        assert d.should_reply is True
        assert d.text == "幫我查天氣"

    def test_inline_mention_collapses_spaces(self):
        text = f"請 @{BOT} 看一下"
        d = group(text, entities=(mention(text, f"@{BOT}"),))
        assert d.trigger is Trigger.MENTION
        assert d.text == "請 看一下"

    def test_username_match_is_case_insensitive(self):
        text = "@mychatbot 在嗎"
        d = group(text, entities=(mention(text, "@mychatbot"),))
        assert d.trigger is Trigger.MENTION
        assert d.text == "在嗎"

    def test_at_prefix_in_setting_is_tolerated(self):
        text = f"@{BOT} hi"
        d = group(text, entities=(mention(text, f"@{BOT}"),), username=f"@{BOT}")
        assert d.trigger is Trigger.MENTION

    def test_mention_of_someone_else_is_ambient(self):
        text = "@alice 看這個"
        d = group(text, entities=(mention(text, "@alice"),))
        assert d.trigger is Trigger.AMBIENT
        assert d.should_reply is False
        assert d.text == text

    def test_text_mention_matching_bot_id_triggers(self):
        text = "小助手 幫忙"
        ent = Ent(type="text_mention", offset=0, length=3, user=User(BOT_ID))
        d = group(text, entities=(ent,))
        assert d.trigger is Trigger.MENTION
        assert d.text == "幫忙"

    def test_text_mention_of_other_user_is_ambient(self):
        text = "小明 幫忙"
        ent = Ent(type="text_mention", offset=0, length=2, user=User(99))
        d = group(text, entities=(ent,))
        assert d.trigger is Trigger.AMBIENT

    def test_text_mention_without_user_is_ambient(self):
        ent = Ent(type="text_mention", offset=0, length=2, user=None)
        assert group("哈哈 幫忙", entities=(ent,)).trigger is Trigger.AMBIENT

    def test_other_entity_types_ignored(self):
        text = "看 https://x.com 這個"
        ent = Ent(type="url", offset=2, length=13)
        assert group(text, entities=(ent,)).trigger is Trigger.AMBIENT


class TestGroupReply:
    def test_reply_to_bot_triggers_without_mention(self):
        d = group("那再多說一點", reply=True)
        assert d.trigger is Trigger.REPLY
        assert d.should_reply is True
        assert d.text == "那再多說一點"

    def test_mention_wins_over_reply(self):
        text = f"@{BOT} 再說"
        d = group(text, entities=(mention(text, f"@{BOT}"),), reply=True)
        assert d.trigger is Trigger.MENTION
        assert d.text == "再說"

    def test_reply_to_other_user_is_ambient(self):
        assert group("我也覺得", reply=False).trigger is Trigger.AMBIENT


class TestAmbient:
    @pytest.mark.parametrize("kind", ["group", "supergroup", "channel"])
    def test_plain_group_text_is_ambient(self, kind):
        d = classify(chat_type=kind, text="今天好熱", bot_username=BOT, bot_id=BOT_ID)
        assert d.trigger is Trigger.AMBIENT
        assert d.should_reply is False
        assert d.is_ambient is True

    def test_ambient_keeps_original_text(self):
        assert group("原文保留 @alice").text == "原文保留 @alice"

    def test_empty_group_text_is_ambient(self):
        assert group("").trigger is Trigger.AMBIENT


class TestStrip:
    def test_mention_only_still_triggers_with_empty_text(self):
        text = f"@{BOT}"
        d = group(text, entities=(mention(text, f"@{BOT}"),))
        assert d.trigger is Trigger.MENTION
        assert d.should_reply is True
        assert d.text == ""

    def test_multiple_mentions_all_removed(self):
        text = f"@{BOT} 嗨 @{BOT} 再問"
        ents = (
            Ent("mention", 0, len(BOT) + 1),
            Ent("mention", text.index(f"@{BOT}", 1), len(BOT) + 1),
        )
        d = group(text, entities=ents)
        assert BOT not in d.text
        assert d.text == "嗨 再問"

    def test_newlines_are_preserved(self):
        text = f"@{BOT} 第一行\n第二行"
        d = group(text, entities=(mention(text, f"@{BOT}"),))
        assert d.text == "第一行\n第二行"

    def test_wrong_offset_falls_back_to_text_search(self):
        text = f"🙂 @{BOT} 你好"
        d = group(text, entities=(Ent("mention", 999, 5),))
        assert d.trigger is Trigger.MENTION
        assert BOT not in d.text
        assert "你好" in d.text


class TestNoIdentity:
    def test_without_identity_mention_cannot_trigger(self):
        text = f"@{BOT} hi"
        d = group(
            text, entities=(mention(text, f"@{BOT}"),), username="", bot_id=None
        )
        assert d.trigger is Trigger.AMBIENT

    def test_without_identity_reply_still_triggers(self):
        d = group("hi", reply=True, username="", bot_id=None)
        assert d.trigger is Trigger.REPLY


class TestPurity:
    def test_same_input_same_output(self):
        text = f"@{BOT} 一樣"
        ents = (mention(text, f"@{BOT}"),)
        assert group(text, entities=ents) == group(text, entities=ents)

    def test_decision_is_immutable(self):
        d = group("x")
        with pytest.raises(Exception):
            d.text = "y"  # type: ignore[misc]


@dataclass
class FakeChat:
    id: int = 1
    type: str = "private"


@dataclass
class FakeFrom:
    id: int = 5


@dataclass
class FakeMsg:
    chat: FakeChat
    text: str | None = ""
    entities: object = None
    reply_to_message: object = None
    from_user: object = None


class TestClassifyMessage:
    def test_private_message(self):
        d = classify_message(FakeMsg(FakeChat(type="private"), "嗨"), bot_id=BOT_ID, bot_username=BOT)
        assert d.trigger is Trigger.PRIVATE

    def test_group_mention_message(self):
        text = f"@{BOT} 嗨"
        msg = FakeMsg(FakeChat(type="supergroup"), text, [mention(text, f"@{BOT}")])
        d = classify_message(msg, bot_id=BOT_ID, bot_username=BOT)
        assert d.trigger is Trigger.MENTION
        assert d.text == "嗨"

    def test_group_reply_to_bot_message(self):
        reply = FakeMsg(FakeChat(type="supergroup"), "前文", from_user=FakeFrom(BOT_ID))
        msg = FakeMsg(FakeChat(type="supergroup"), "再說", reply_to_message=reply)
        assert classify_message(msg, bot_id=BOT_ID, bot_username=BOT).trigger is Trigger.REPLY

    def test_group_reply_to_other_is_ambient(self):
        reply = FakeMsg(FakeChat(type="supergroup"), "前文", from_user=FakeFrom(9))
        msg = FakeMsg(FakeChat(type="supergroup"), "我也覺得", reply_to_message=reply)
        assert classify_message(msg, bot_id=BOT_ID, bot_username=BOT).trigger is Trigger.AMBIENT

    def test_reply_without_from_user_is_ambient(self):
        reply = FakeMsg(FakeChat(type="supergroup"), "前文", from_user=None)
        msg = FakeMsg(FakeChat(type="supergroup"), "hi", reply_to_message=reply)
        assert classify_message(msg, bot_id=BOT_ID, bot_username=BOT).trigger is Trigger.AMBIENT

    def test_none_text_and_entities_do_not_crash(self):
        msg = FakeMsg(FakeChat(type="supergroup"), None, None)
        d = classify_message(msg, bot_id=BOT_ID, bot_username=BOT)
        assert d.trigger is Trigger.AMBIENT
        assert d.text == ""
