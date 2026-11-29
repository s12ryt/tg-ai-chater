"""AC-25.15、25.18：追蹤碼與內容裁切的純函式。

- TestTag     L16  tag() 產生短追蹤碼
- TestSnip    L30  snip() 裁切訊息內容到前 30 字
- TestTraced  L57  traced() 綁定追蹤碼、離開自動還原
- TestPrefix  L82  prefix() 組出行首的 [碼]
"""

import re

import pytest

from tgbot.core.trace import SNIP, current, prefix, snip, tag, traced


class TestTag:
    def test_tag_is_short(self):
        assert 1 <= len(tag()) <= 8

    def test_tag_is_url_safe(self):
        assert re.fullmatch(r"[0-9a-z]+", tag())

    def test_tags_differ(self):
        assert len({tag() for _ in range(50)}) > 40

    def test_tag_is_a_string(self):
        assert isinstance(tag(), str)


class TestSnip:
    def test_short_text_is_untouched(self):
        assert snip("今天天氣真好") == "今天天氣真好"

    def test_long_text_is_cut(self):
        assert len(snip("a" * 100)) <= SNIP + 1

    def test_cut_text_is_marked(self):
        assert snip("a" * 100).endswith("…")

    def test_exactly_at_limit_is_untouched(self):
        text = "a" * SNIP
        assert snip(text) == text

    def test_newlines_become_spaces(self):
        assert "\n" not in snip("第一行\n第二行")

    def test_empty_text_stays_empty(self):
        assert snip("") == ""

    def test_default_limit_is_thirty(self):
        assert SNIP == 30

    def test_limit_is_adjustable(self):
        assert len(snip("a" * 100, limit=10)) <= 11


class TestTraced:
    def test_binds_a_code_inside(self):
        with traced() as code:
            assert current() == code
            assert re.fullmatch(r"[0-9a-f]{6}", code)

    def test_restores_empty_after_leaving(self):
        with traced():
            pass
        assert current() == ""

    def test_nested_restores_outer_code(self):
        with traced() as outer:
            with traced() as inner:
                assert inner != outer
                assert current() == inner
            assert current() == outer

    def test_restores_even_when_body_raises(self):
        with pytest.raises(RuntimeError):
            with traced():
                raise RuntimeError("boom")
        assert current() == ""


class TestPrefix:
    def test_explicit_code(self):
        assert prefix("abc") == "[abc] "

    def test_falls_back_to_current(self):
        with traced() as code:
            assert prefix() == f"[{code}] "

    def test_empty_outside(self):
        assert prefix() == ""
