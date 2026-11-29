"""無痕前綴判定的測試（AC-27.1 / AC-27.2 / AC-27.9）。

- 預設前綴           : test_default_prefix
- 開頭帶前綴才算     : test_front_prefix_is_hidden / test_elsewhere_is_not_hidden
- 大小寫區分         : test_case_matters
- 空輸入             : test_blank_is_not_hidden
- 自訂前綴與停用     : test_custom_prefix / test_blank_prefix_disables
"""

from __future__ import annotations

import pytest

from tgbot.core.privacy import PREFIX, hidden


def test_default_prefix():
    assert PREFIX == "$$dfu"


@pytest.mark.parametrize(
    "text",
    [
        "$$dfu 這句不要記",
        "$$dfu",
        "$$dfu密碼貼在這",
        "  $$dfu 前面有空白",
        "\n$$dfu 前面有換行",
        "$$dfu\n第二行也不要記",
    ],
)
def test_front_prefix_is_hidden(text):
    assert hidden(text) is True


@pytest.mark.parametrize(
    "text",
    ["你好 $$dfu", "請在開頭加 $$dfu 就不會記", "$dfu 少一個錢號", "$$df 不完整", "$ $dfu 中間有空白"],
)
def test_elsewhere_is_not_hidden(text):
    assert hidden(text) is False


@pytest.mark.parametrize("text", ["$$DFU 大寫", "$$Dfu 首字大寫", "$$dFu 混雜"])
def test_case_matters(text):
    assert hidden(text) is False


@pytest.mark.parametrize("text", [None, "", "   ", "\n"])
def test_blank_is_not_hidden(text):
    assert hidden(text) is False


def test_custom_prefix():
    assert hidden("!!secret 這句不要記", prefix="!!secret") is True
    assert hidden("$$dfu 這句要記", prefix="!!secret") is False


@pytest.mark.parametrize("prefix", ["", "   "])
def test_blank_prefix_disables(prefix):
    assert hidden("$$dfu 這句要記", prefix=prefix) is False
    assert hidden("任何話", prefix=prefix) is False
