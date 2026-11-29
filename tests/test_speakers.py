"""AC-25.5：歷史裡有幾個不同說話者，要從身分戳記去重數出來。

- TestSpeakers  L13  只數 user、同 id 算同一人、無 id 按名字、都沒有算一群未知
"""

from tgbot.core.speaker import speakers
from tgbot.db.models import MessageRow

CHAT = 100


def row(role: str, payload: dict | None = None) -> MessageRow:
    return MessageRow(1, CHAT, role, "嗨", payload, 0)


class TestSpeakers:
    def test_counts_distinct_user_ids(self) -> None:
        rows = [
            row("user", {"name": "小明", "user_id": 1}),
            row("user", {"name": "小美", "user_id": 2}),
            row("user", {"name": "小明", "user_id": 1}),
        ]
        assert speakers(rows) == 2

    def test_assistant_rows_are_not_people(self) -> None:
        rows = [row("user", {"name": "小明", "user_id": 1}), row("assistant"), row("assistant")]
        assert speakers(rows) == 1

    def test_same_name_with_different_id_is_two_people(self) -> None:
        rows = [row("user", {"name": "小明", "user_id": 1}), row("user", {"name": "小明", "user_id": 2})]
        assert speakers(rows) == 2

    def test_without_id_the_name_decides(self) -> None:
        rows = [row("user", {"name": "小明"}), row("user", {"name": "小美"}), row("user", {"name": "小明"})]
        assert speakers(rows) == 2

    def test_legacy_rows_without_identity_are_one_unknown(self) -> None:
        rows = [row("user"), row("user"), row("user", None)]
        assert speakers(rows) == 1

    def test_empty_history_has_no_speaker(self) -> None:
        assert speakers([]) == 0
