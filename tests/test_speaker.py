"""說話者身分純函式測試（AC-23.1 ~ 23.6）。

1. TestStamp     : stamp() 組身分戳記、沒資料回 None
2. TestNameOf    : name_of() 取回顯示名、壞資料不爆
3. TestVoiced    : voiced() 只給 user 加前綴、assistant 原樣
4. TestRoundTrip : stamp → name_of → voiced 走一圈不失真
"""

from __future__ import annotations

from tgbot.core.speaker import name_of, stamp, voiced


class TestStamp:
    def test_keeps_name_and_id(self) -> None:
        assert stamp("小明", 101) == {"name": "小明", "user_id": 101}

    def test_name_only(self) -> None:
        assert stamp("小明", None) == {"name": "小明"}

    def test_id_only(self) -> None:
        assert stamp("", 101) == {"user_id": 101}

    def test_nothing_is_none(self) -> None:
        """沒名字也沒 id 就不要在 payload 寫垃圾。"""
        assert stamp("", None) is None

    def test_blank_name_is_not_a_name(self) -> None:
        assert stamp("   ", None) is None

    def test_name_is_trimmed(self) -> None:
        assert stamp("  小明  ", None) == {"name": "小明"}


class TestNameOf:
    def test_reads_name(self) -> None:
        assert name_of({"name": "小明", "user_id": 101}) == "小明"

    def test_missing_name_is_blank(self) -> None:
        assert name_of({"user_id": 101}) == ""

    def test_none_is_blank(self) -> None:
        assert name_of(None) == ""

    def test_non_dict_is_blank(self) -> None:
        """payload 欄位可能被寫進字串或列表，不能讓它炸掉整條歷史。"""
        assert name_of("小明") == ""
        assert name_of(["小明"]) == ""

    def test_non_string_name_is_blank(self) -> None:
        assert name_of({"name": 101}) == ""


class TestVoiced:
    def test_user_gets_prefix(self) -> None:
        assert voiced("user", "你好", {"name": "小明"}) == "小明：你好"

    def test_assistant_is_marked_with_its_target(self) -> None:
        """機器人的話標「回給誰」；用「名字：」會讓它以為那是對方說的（AC-28.2 / 28.4）。"""
        assert voiced("assistant", "你好", {"name": "小明"}) == "（回小明）你好"
        assert voiced("assistant", "你好", {"name": "小明"}) != "小明：你好"

    def test_no_payload_is_untouched(self) -> None:
        assert voiced("user", "你好", None) == "你好"

    def test_no_name_is_untouched(self) -> None:
        assert voiced("user", "你好", {"user_id": 101}) == "你好"

    def test_tool_role_is_untouched(self) -> None:
        assert voiced("tool", "{}", {"name": "小明"}) == "{}"


class TestRoundTrip:
    def test_two_people_stay_apart(self) -> None:
        """同一個群裡兩個人的話，走完一圈後必須看得出是誰說的。"""
        a = voiced("user", "我叫小明", stamp("小明", 1))
        b = voiced("user", "我是誰", stamp("小華", 2))
        assert a == "小明：我叫小明"
        assert b == "小華：我是誰"
        assert a != b

    def test_same_text_different_speaker(self) -> None:
        one = voiced("user", "在嗎", stamp("小明", 1))
        two = voiced("user", "在嗎", stamp("小華", 2))
        assert one != two
