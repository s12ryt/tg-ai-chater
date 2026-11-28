"""core/auth 權限判定測試（AC-1.4 ~ AC-1.7）。"""

import pytest

from tgbot.config import Settings
from tgbot.core.auth import (
    Action,
    PermissionDenied,
    can,
    describe_denial,
    require,
)


def make_settings(*, admins=(), approvers=()):
    return Settings(
        tg_token="t",
        admin_ids=frozenset(admins),
        patch_approver_ids=frozenset(approvers),
        llm_provider="openai",
        llm_model="m",
        llm_api_key="k",
        llm_base_url="https://x",
        llm_timeout=1.0,
        db_path="db",
        skills_dir="s",
        project_root="r",
        max_history=10,
        max_tool_rounds=2,
        mcp_tool_timeout=1.0,
        skill_inject_budget=100,
    )


class TestChatIsPublic:
    def test_any_user_can_chat(self):
        s = make_settings(admins=(1,), approvers=(1,))
        assert can(s, 999, Action.CHAT) is True

    def test_chat_allowed_even_with_empty_admin_list(self):
        s = make_settings()
        assert can(s, 42, Action.CHAT) is True

    def test_chat_denied_for_unknown_user_id(self):
        s = make_settings()
        assert can(s, None, Action.CHAT) is False


class TestManageLocked:
    def test_admin_can_manage(self):
        s = make_settings(admins=(7,))
        assert can(s, 7, Action.MANAGE) is True

    def test_non_admin_cannot_manage(self):
        s = make_settings(admins=(7,))
        assert can(s, 8, Action.MANAGE) is False

    def test_empty_admin_list_denies_everyone(self):
        s = make_settings()
        assert can(s, 7, Action.MANAGE) is False

    def test_approver_is_not_implicitly_admin(self):
        s = make_settings(admins=(1,), approvers=(2,))
        assert can(s, 2, Action.MANAGE) is False

    def test_none_user_cannot_manage(self):
        s = make_settings(admins=(7,))
        assert can(s, None, Action.MANAGE) is False


class TestApprovePatch:
    def test_approver_can_approve(self):
        s = make_settings(approvers=(5,))
        assert can(s, 5, Action.APPROVE_PATCH) is True

    def test_admin_not_in_approver_list_cannot_approve(self):
        s = make_settings(admins=(9,), approvers=(5,))
        assert can(s, 9, Action.APPROVE_PATCH) is False

    def test_empty_approver_list_blocks_all(self):
        s = make_settings(admins=(9,))
        assert can(s, 9, Action.APPROVE_PATCH) is False

    def test_none_user_cannot_approve(self):
        s = make_settings(approvers=(5,))
        assert can(s, None, Action.APPROVE_PATCH) is False


class TestRequire:
    def test_require_returns_none_when_allowed(self):
        s = make_settings(admins=(1,))
        assert require(s, 1, Action.MANAGE) is None

    def test_require_raises_permission_denied(self):
        s = make_settings(admins=(1,))
        with pytest.raises(PermissionDenied):
            require(s, 2, Action.MANAGE)

    def test_denied_error_carries_action(self):
        s = make_settings(admins=(1,))
        with pytest.raises(PermissionDenied) as exc:
            require(s, 2, Action.APPROVE_PATCH)
        assert exc.value.action is Action.APPROVE_PATCH

    def test_denied_error_message_does_not_leak_id_list(self):
        s = make_settings(admins=(123456,), approvers=(987654,))
        with pytest.raises(PermissionDenied) as exc:
            require(s, 2, Action.MANAGE)
        msg = str(exc.value)
        assert "123456" not in msg
        assert "987654" not in msg


class TestDescribeDenial:
    def test_manage_denial_message_is_readable(self):
        text = describe_denial(Action.MANAGE)
        assert "管理" in text

    def test_approve_denial_message_mentions_approval(self):
        text = describe_denial(Action.APPROVE_PATCH)
        assert "核准" in text

    def test_chat_denial_message_exists(self):
        assert describe_denial(Action.CHAT)

    def test_messages_never_contain_token(self):
        for action in Action:
            assert "tg_token" not in describe_denial(action)
