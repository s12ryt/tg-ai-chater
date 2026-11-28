"""用真實 aiogram 型別重現「群組 @ 機器人沒反應」（RED）。

功能實作位置：
1. build_message      L30  以 aiogram.types 組出真實群組訊息（含真實 MessageEntity）
2. TestRealMention    L60  @ 開頭 / @ 夾在中間 / emoji 前綴錯位 / 私聊
3. TestRealRouting    L95  真實 Message 走 build_router 的 on_text
"""

from __future__ import annotations

from datetime import datetime, timezone

from aiogram.types import Chat, Message, MessageEntity, User

from tgbot.core.mention import Trigger, classify_message

BOT_ID = 777
BOT_NAME = "cute_ai_bot"
GROUP = -1001234567890
USER = 42


def build_message(text: str, *, chat_type: str = "supergroup", reply_from: int | None = None) -> Message:
    """照 Telegram 真實行為標註 mention entity：offset/length 以 UTF-16 code unit 計。"""
    entities = []
    token = f"@{BOT_NAME}"
    at = text.find(token)
    if at >= 0:
        prefix_utf16 = len(text[:at].encode("utf-16-le")) // 2
        entities.append(
            MessageEntity(
                type="mention",
                offset=prefix_utf16,
                length=len(token.encode("utf-16-le")) // 2,
            )
        )
    reply = None
    if reply_from is not None:
        reply = Message(
            message_id=1,
            date=datetime.now(timezone.utc),
            chat=Chat(id=GROUP, type=chat_type),
            from_user=User(id=reply_from, is_bot=reply_from == BOT_ID, first_name="B"),
            text="先前訊息",
        )
    return Message(
        message_id=2,
        date=datetime.now(timezone.utc),
        chat=Chat(id=GROUP, type=chat_type),
        from_user=User(id=USER, is_bot=False, first_name="愛麗絲"),
        text=text,
        entities=entities or None,
        reply_to_message=reply,
    )


class TestRealMention:
    def test_mention_at_start(self):
        msg = build_message(f"@{BOT_NAME} 你好")
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=BOT_NAME)
        assert decision.trigger is Trigger.MENTION
        assert decision.text == "你好"

    def test_mention_in_middle(self):
        msg = build_message(f"幫我問 @{BOT_NAME} 這題")
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=BOT_NAME)
        assert decision.trigger is Trigger.MENTION
        assert decision.text == "幫我問 這題"

    def test_mention_after_emoji_utf16_offset(self):
        """emoji 使 UTF-16 offset 與 Python 索引錯位，仍須判定為 MENTION。"""
        msg = build_message(f"🎉🎉 @{BOT_NAME} 你好")
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=BOT_NAME)
        assert decision.trigger is Trigger.MENTION
        assert BOT_NAME not in decision.text
        assert decision.text.endswith("你好")

    def test_reply_to_bot(self):
        msg = build_message("再說一點", reply_from=BOT_ID)
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=BOT_NAME)
        assert decision.trigger is Trigger.REPLY

    def test_plain_group_text_is_ambient(self):
        msg = build_message("今天好熱")
        decision = classify_message(msg, bot_id=BOT_ID, bot_username=BOT_NAME)
        assert decision.trigger is Trigger.AMBIENT
