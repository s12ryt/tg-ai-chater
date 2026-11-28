"""llm/tokens.py 無依賴 token 估算器（AC-19.2）。"""

from tgbot.llm.tokens import estimate_json, estimate_request, estimate_text
from tgbot.llm.types import ChatMessage, ToolCall, ToolSpec

TOOL = ToolSpec(
    name="get_weather",
    description="查詢指定城市的天氣",
    parameters={"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
)
BIG = ToolSpec(
    name="run",
    description="x" * 500,
    parameters={
        "type": "object",
        "properties": {f"f{i}": {"type": "string", "description": "d" * 50} for i in range(20)},
    },
)


def test_empty_text_is_zero():
    assert estimate_text("") == 0


def test_cjk_counts_per_char_and_ascii_per_word():
    assert estimate_text("你好") == 2
    assert estimate_text("hello world") == 2


def test_longer_text_costs_more():
    assert estimate_text("你好" * 10) > estimate_text("你好")


def test_json_counts_keys_and_values():
    assert estimate_json({"a": 1}) >= 3
    assert estimate_json({"a": 1, "b": [1, 2, 3]}) > estimate_json({"a": 1})


def test_tools_are_counted_alone():
    assert estimate_request("", [], []) == 0
    assert estimate_request("", [], [BIG]) > estimate_request("", [], [TOOL])


def test_request_includes_tools():
    messages = [ChatMessage(role="user", content="嗨")]
    bare = estimate_request("系統", messages)
    assert bare > estimate_text("系統")
    assert estimate_request("系統", messages, [TOOL]) == bare + estimate_request("", [], [TOOL])


def test_request_counts_tool_calls_and_results():
    call = ToolCall(id="c1", name="get_weather", arguments={"city": "台北"})
    with_tools = estimate_request(
        "",
        [
            ChatMessage(role="assistant", tool_calls=(call,)),
            ChatMessage(role="tool", content="晴", tool_call_id="c1"),
        ],
    )
    plain = estimate_request(
        "", [ChatMessage(role="assistant", content=""), ChatMessage(role="user", content="晴")]
    )
    assert with_tools > plain
