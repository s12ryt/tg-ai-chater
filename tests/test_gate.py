"""拉群守門的純函式（AC-22.1 ~ 22.12）。

測試實作位置：
- TestJoined  : joined() 只認「被拉進群的那一刻」（AC-22.5 ~ 22.7、22.12）
- TestAllowed : allowed() fail-closed（AC-22.3、22.4）
- TestRefusal : refusal() 走三段式（AC-22.8）

對應使用者需求：只能由管理員拉群，否則自動退出。
"""

from __future__ import annotations

from tgbot.bot.gate import allowed, joined, refusal


class TestJoined:
    def test_left_to_member_in_group_is_join(self) -> None:
        assert joined("left", "member", "group") is True

    def test_kicked_to_member_in_supergroup_is_join(self) -> None:
        assert joined("kicked", "member", "supergroup") is True

    def test_left_to_administrator_is_join(self) -> None:
        assert joined("left", "administrator", "supergroup") is True

    def test_channel_counts_as_join(self) -> None:
        """AC-22.12 頻道比照群組。"""
        assert joined("left", "administrator", "channel") is True

    def test_private_chat_is_never_a_join(self) -> None:
        """AC-22.5 私聊被 block 再 unblock 也是 kicked→member，絕不能去 leaveChat。"""
        assert joined("kicked", "member", "private") is False

    def test_upgrade_inside_group_is_not_a_join(self) -> None:
        """AC-22.6 member→administrator 不是新加入。"""
        assert joined("member", "administrator", "supergroup") is False

    def test_leaving_is_not_a_join(self) -> None:
        """AC-22.7 被踢或自己離開不做事。"""
        assert joined("member", "left", "supergroup") is False
        assert joined("administrator", "kicked", "group") is False

    def test_unknown_status_is_not_a_join(self) -> None:
        assert joined("", "", "supergroup") is False


class TestAllowed:
    def test_admin_is_allowed(self) -> None:
        assert allowed(42, frozenset({42, 7})) is True

    def test_stranger_is_rejected(self) -> None:
        assert allowed(99, frozenset({42})) is False

    def test_empty_admin_ids_rejects_everyone(self) -> None:
        """AC-22.3 沒設白名單就誰都不算管理員。"""
        assert allowed(42, frozenset()) is False

    def test_unknown_user_is_rejected(self) -> None:
        """AC-22.4 讀不到身分一律退出。"""
        assert allowed(None, frozenset({42})) is False

    def test_unknown_user_with_empty_admins_is_rejected(self) -> None:
        assert allowed(None, frozenset()) is False


class TestRefusal:
    def test_has_three_sections(self) -> None:
        """AC-22.8 三段式。"""
        text = refusal()
        assert "問題：" in text
        assert "原因：" in text
        assert "怎麼修：" in text

    def test_points_at_the_admin(self) -> None:
        assert "管理員" in refusal()
