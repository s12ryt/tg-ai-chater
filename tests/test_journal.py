"""AC-25.1 ~ 25.5：log 文字組裝。事實進去，一行看得懂的字串出來。

- TestHeard     L34   收到訊息摘要：誰在哪個群說了什麼
- TestRecalled  L95   記憶載入明細：載到哪幾塊、幾字、有沒有裁切
- TestNothing   L126  完全沒記憶時要明說，不能只是不印
- TestAnswered  L141  回覆送出：總耗時、分幾段
- TestModeled   L152  模型這一趟：耗時、token、工具輪數
- TestContext   L168  沒明傳追蹤碼時，取目前綁定的碼
- TestHistory   L189  歷史組成：幾則、幾個不同說話者
- TestFormat   L208  共通格式：每行都帶追蹤碼、不換行
"""

import pytest

from tgbot.bot.journal import answered, heard, history, modeled, recalled
from tgbot.core.trace import SNIP, traced

TRACE = "a1b2c3"
GROUP = -1001234
USER = 1001


def every() -> tuple[str, ...]:
    """五個組裝函式各給一組典型輸出，用來驗共通格式。"""
    return (
        heard(TRACE, chat_id=GROUP, chat_type="supergroup", user_id=USER, name="小明", trigger="mention", text="嗨"),
        recalled(TRACE, user_id=USER, blocks=("氛圍",), chars=10, clipped=False),
        modeled(TRACE, ms=1500, tokens=120, rounds=2),
        answered(TRACE, ms=1600, parts=1),
        history(TRACE, rows=5, speakers=2),
    )


class TestHeard:
    def test_carries_chat_and_user_ids(self):
        line = heard(
            TRACE, chat_id=GROUP, chat_type="supergroup", user_id=USER,
            name="小明", trigger="mention", text="嗨，在嗎",
        )
        assert str(GROUP) in line
        assert str(USER) in line

    def test_carries_chat_type(self):
        line = heard(
            TRACE, chat_id=GROUP, chat_type="supergroup", user_id=USER,
            name="小明", trigger="mention", text="嗨",
        )
        assert "supergroup" in line

    def test_carries_display_name(self):
        line = heard(
            TRACE, chat_id=GROUP, chat_type="supergroup", user_id=USER,
            name="小明", trigger="mention", text="嗨",
        )
        assert "小明" in line

    def test_carries_trigger_reason(self):
        line = heard(
            TRACE, chat_id=GROUP, chat_type="supergroup", user_id=USER,
            name="小明", trigger="reply", text="嗨",
        )
        assert "reply" in line

    def test_carries_text_length(self):
        line = heard(
            TRACE, chat_id=GROUP, chat_type="private", user_id=USER,
            name="小明", trigger="private", text="一二三四五",
        )
        assert "5" in line

    def test_shows_the_opening_of_the_text(self):
        line = heard(
            TRACE, chat_id=GROUP, chat_type="private", user_id=USER,
            name="小明", trigger="private", text="今天天氣真好",
        )
        assert "今天天氣真好" in line

    def test_long_text_is_cut(self):
        long = "字" * (SNIP + 50)
        line = heard(
            TRACE, chat_id=GROUP, chat_type="private", user_id=USER,
            name="小明", trigger="private", text=long,
        )
        assert long not in line
        assert "…" in line

    def test_missing_name_still_works(self):
        line = heard(
            TRACE, chat_id=GROUP, chat_type="private", user_id=None,
            name="", trigger="private", text="嗨",
        )
        assert TRACE in line


class TestRecalled:
    def test_lists_the_loaded_blocks(self):
        line = recalled(
            TRACE, user_id=USER, blocks=("氛圍", "本群側寫"), chars=345, clipped=False
        )
        assert "氛圍" in line
        assert "本群側寫" in line

    def test_carries_total_chars(self):
        line = recalled(TRACE, user_id=USER, blocks=("氛圍",), chars=345, clipped=False)
        assert "345" in line

    def test_carries_user_id(self):
        line = recalled(TRACE, user_id=USER, blocks=("氛圍",), chars=10, clipped=False)
        assert str(USER) in line

    def test_says_when_clipped(self):
        line = recalled(TRACE, user_id=USER, blocks=("氛圍",), chars=1200, clipped=True)
        assert "裁切" in line

    def test_quiet_when_not_clipped(self):
        line = recalled(TRACE, user_id=USER, blocks=("氛圍",), chars=10, clipped=False)
        assert "裁切" not in line

    def test_all_four_blocks_fit_on_one_line(self):
        blocks = ("氛圍", "本群側寫", "跨群側寫", "最近發言")
        line = recalled(TRACE, user_id=USER, blocks=blocks, chars=900, clipped=False)
        for block in blocks:
            assert block in line


class TestNothing:
    def test_no_memory_is_said_out_loud(self):
        line = recalled(TRACE, user_id=USER, blocks=(), chars=0, clipped=False)
        assert "沒有" in line

    def test_no_memory_still_names_the_user(self):
        line = recalled(TRACE, user_id=USER, blocks=(), chars=0, clipped=False)
        assert str(USER) in line

    def test_no_memory_does_not_claim_blocks(self):
        line = recalled(TRACE, user_id=USER, blocks=(), chars=0, clipped=False)
        assert "氛圍" not in line
        assert "側寫" not in line


class TestAnswered:
    def test_carries_elapsed_ms(self):
        assert "1234" in answered(TRACE, ms=1234, parts=3)

    def test_carries_part_count(self):
        assert "3" in answered(TRACE, ms=5, parts=3)

    def test_nothing_sent_is_zero_parts(self):
        assert "0" in answered(TRACE, ms=5, parts=0)


class TestModeled:
    def test_carries_elapsed_ms(self):
        assert "1500" in modeled(TRACE, ms=1500, tokens=120, rounds=2)

    def test_carries_token_usage(self):
        assert "120" in modeled(TRACE, ms=1500, tokens=120, rounds=2)

    def test_carries_tool_rounds(self):
        assert "2" in modeled(TRACE, ms=1500, tokens=120, rounds=2)

    def test_unknown_token_usage_is_not_a_lie(self):
        line = modeled(TRACE, ms=100, tokens=None, rounds=0)
        assert "100" in line
        assert "None" not in line


class TestContext:
    def test_blank_trace_takes_the_bound_code(self):
        with traced() as code:
            line = heard(
                "", chat_id=GROUP, chat_type="private", user_id=USER, name="", trigger="private", text="嗨"
            )
            assert line.startswith(f"[{code}] 收到")

    def test_other_builders_follow_the_same_rule(self):
        with traced() as code:
            head = f"[{code}] "
            blank = dict(user_id=USER, blocks=("氛圍",), chars=1, clipped=False)
            assert recalled("", **blank).startswith(head)
            assert history("", rows=1, speakers=1).startswith(head)
            assert modeled("", ms=1, tokens=None, rounds=0).startswith(head)
            assert answered("", ms=1, parts=1).startswith(head)

    def test_no_bound_code_means_no_prefix(self):
        assert history("", rows=1, speakers=1).startswith("歷史")


class TestHistory:
    def test_carries_row_count(self):
        line = history(TRACE, rows=12, speakers=3)
        assert "12" in line

    def test_carries_speaker_count(self):
        line = history(TRACE, rows=12, speakers=3)
        assert "3" in line

    def test_single_speaker_is_fine(self):
        line = history(TRACE, rows=4, speakers=1)
        assert "4" in line
        assert "1" in line

    def test_empty_history_is_fine(self):
        line = history(TRACE, rows=0, speakers=0)
        assert TRACE in line


class TestFormat:
    @pytest.mark.parametrize("line", every())
    def test_every_line_carries_the_trace(self, line):
        assert TRACE in line

    @pytest.mark.parametrize("line", every())
    def test_no_line_breaks(self, line):
        assert "\n" not in line

    @pytest.mark.parametrize("line", every())
    def test_nothing_is_blank(self, line):
        assert line.strip()
