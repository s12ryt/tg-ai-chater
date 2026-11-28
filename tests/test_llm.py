"""AC-3 LLM 抽象層測試：型別序列化、兩家回覆解析、錯誤處理、factory。"""

from __future__ import annotations

import json

import httpx
import pytest

from tgbot.config import ConfigError, load_settings
from tgbot.llm import (
    AnthropicClient,
    ChatMessage,
    LLMError,
    LLMReply,
    OpenAIClient,
    ToolCall,
    ToolSpec,
    build_client,
)

SCHEMA = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}


def _tool() -> ToolSpec:
    return ToolSpec(name="search", description="搜尋網路", parameters=SCHEMA)


def _client(handler, *, cls=OpenAIClient, **kw):
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return cls(model="m1", api_key="sk-secret", base_url="https://x.test/v1", timeout=5.0, http=http, **kw)


# ---------- AC-3.1 ToolSpec 序列化 ----------


def test_toolspec_to_openai_format():
    assert _tool().to_openai() == {
        "type": "function",
        "function": {"name": "search", "description": "搜尋網路", "parameters": SCHEMA},
    }


def test_toolspec_to_anthropic_format():
    assert _tool().to_anthropic() == {
        "name": "search",
        "description": "搜尋網路",
        "input_schema": SCHEMA,
    }


def test_toolspec_without_parameters_defaults_to_empty_object_schema():
    spec = ToolSpec(name="ping", description="ping")
    assert spec.to_openai()["function"]["parameters"] == {"type": "object", "properties": {}}
    assert spec.to_anthropic()["input_schema"] == {"type": "object", "properties": {}}


# ---------- AC-3.2 統一回覆型別 ----------


def test_llmreply_defaults_have_no_tool_calls():
    reply = LLMReply(text="hi")
    assert reply.tool_calls == ()
    assert reply.has_tool_calls is False


def test_llmreply_with_tool_calls_flags_true():
    reply = LLMReply(text="", tool_calls=(ToolCall(id="c1", name="search", arguments={"q": "x"}),))
    assert reply.has_tool_calls is True


def test_chatmessage_is_immutable():
    msg = ChatMessage(role="user", content="hi")
    with pytest.raises(Exception):
        msg.content = "changed"  # type: ignore[misc]


# ---------- AC-3.3 / 3.8 OpenAI 回覆解析 ----------


def test_openai_parses_plain_text_reply():
    body = {"choices": [{"message": {"role": "assistant", "content": "你好"}}]}
    reply = OpenAIClient.parse_reply(body)
    assert reply.text == "你好"
    assert reply.tool_calls == ()


def test_openai_parses_tool_calls_with_json_arguments():
    body = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "search", "arguments": '{"q": "台北"}'},
                        }
                    ],
                }
            }
        ]
    }
    reply = OpenAIClient.parse_reply(body)
    assert reply.text == ""
    assert reply.tool_calls == (ToolCall(id="call_1", name="search", arguments={"q": "台北"}),)


def test_openai_malformed_tool_arguments_degrade_to_empty_dict():
    body = {
        "choices": [
            {"message": {"tool_calls": [{"id": "c", "function": {"name": "search", "arguments": "{oops"}}]}}
        ]
    }
    reply = OpenAIClient.parse_reply(body)
    assert reply.tool_calls[0].arguments == {}


def test_openai_non_object_tool_arguments_degrade_to_empty_dict():
    body = {
        "choices": [
            {"message": {"tool_calls": [{"id": "c", "function": {"name": "s", "arguments": "[1,2]"}}]}}
        ]
    }
    assert OpenAIClient.parse_reply(body).tool_calls[0].arguments == {}


def test_openai_empty_choices_returns_empty_reply():
    assert OpenAIClient.parse_reply({"choices": []}) == LLMReply(text="")


# ---------- AC-3.4 Anthropic 回覆解析 ----------


def test_anthropic_parses_text_blocks():
    body = {"content": [{"type": "text", "text": "甲"}, {"type": "text", "text": "乙"}]}
    assert AnthropicClient.parse_reply(body).text == "甲\n乙"


def test_anthropic_parses_tool_use_blocks():
    body = {
        "content": [
            {"type": "text", "text": "查一下"},
            {"type": "tool_use", "id": "tu_1", "name": "search", "input": {"q": "台北"}},
        ]
    }
    reply = AnthropicClient.parse_reply(body)
    assert reply.text == "查一下"
    assert reply.tool_calls == (ToolCall(id="tu_1", name="search", arguments={"q": "台北"}),)


def test_anthropic_non_dict_tool_input_degrades_to_empty_dict():
    body = {"content": [{"type": "tool_use", "id": "t", "name": "s", "input": "oops"}]}
    assert AnthropicClient.parse_reply(body).tool_calls[0].arguments == {}


def test_anthropic_empty_content_returns_empty_reply():
    assert AnthropicClient.parse_reply({"content": []}) == LLMReply(text="")


# ---------- AC-3.5 訊息編碼（含 tool_result 回填） ----------


def test_openai_encodes_assistant_tool_calls_and_tool_result():
    messages = [
        ChatMessage(role="system", content="你是助手"),
        ChatMessage(role="user", content="查天氣"),
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=(ToolCall(id="c1", name="search", arguments={"q": "天氣"}),),
        ),
        ChatMessage(role="tool", content="晴", tool_call_id="c1"),
    ]
    encoded = OpenAIClient.encode_messages(messages)
    assert encoded[0] == {"role": "system", "content": "你是助手"}
    assert encoded[2]["role"] == "assistant"
    assert encoded[2]["tool_calls"][0]["id"] == "c1"
    assert json.loads(encoded[2]["tool_calls"][0]["function"]["arguments"]) == {"q": "天氣"}
    assert encoded[3] == {"role": "tool", "tool_call_id": "c1", "content": "晴"}


def test_anthropic_splits_system_prompt_from_messages():
    system, messages = AnthropicClient.encode_messages(
        [
            ChatMessage(role="system", content="規則一"),
            ChatMessage(role="system", content="規則二"),
            ChatMessage(role="user", content="嗨"),
        ]
    )
    assert system == "規則一\n\n規則二"
    assert messages == [{"role": "user", "content": "嗨"}]


def test_anthropic_encodes_tool_use_and_tool_result_blocks():
    _, messages = AnthropicClient.encode_messages(
        [
            ChatMessage(
                role="assistant",
                content="查一下",
                tool_calls=(ToolCall(id="tu_1", name="search", arguments={"q": "天氣"}),),
            ),
            ChatMessage(role="tool", content="晴", tool_call_id="tu_1"),
        ]
    )
    assert messages[0]["role"] == "assistant"
    assert messages[0]["content"] == [
        {"type": "text", "text": "查一下"},
        {"type": "tool_use", "id": "tu_1", "name": "search", "input": {"q": "天氣"}},
    ]
    assert messages[1] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "晴"}],
    }


def test_anthropic_merges_adjacent_tool_results_into_one_user_turn():
    _, messages = AnthropicClient.encode_messages(
        [
            ChatMessage(role="tool", content="a", tool_call_id="t1"),
            ChatMessage(role="tool", content="b", tool_call_id="t2"),
        ]
    )
    assert len(messages) == 1
    assert [block["tool_use_id"] for block in messages[0]["content"]] == ["t1", "t2"]


# ---------- 請求組裝 ----------


async def test_openai_complete_posts_expected_payload_and_returns_reply():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = _client(handler)
    reply = await client.complete([ChatMessage(role="user", content="hi")], tools=[_tool()])

    assert reply.text == "ok"
    assert seen["url"] == "https://x.test/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-secret"
    assert seen["body"]["model"] == "m1"
    assert seen["body"]["tools"][0]["function"]["name"] == "search"


async def test_openai_complete_omits_tools_key_when_no_tools():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    await _client(handler).complete([ChatMessage(role="user", content="hi")])
    assert "tools" not in seen["body"]


async def test_anthropic_complete_posts_expected_payload_and_returns_reply():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-api-key")
        seen["version"] = request.headers.get("anthropic-version")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "ok"}]})

    client = _client(handler, cls=AnthropicClient)
    reply = await client.complete(
        [ChatMessage(role="system", content="S"), ChatMessage(role="user", content="hi")],
        tools=[_tool()],
    )

    assert reply.text == "ok"
    assert seen["url"] == "https://x.test/v1/messages"
    assert seen["key"] == "sk-secret"
    assert seen["version"]
    assert seen["body"]["system"] == "S"
    assert seen["body"]["max_tokens"] > 0
    assert seen["body"]["tools"][0]["name"] == "search"


# ---------- AC-3.7 錯誤處理 ----------


@pytest.mark.parametrize("status", [400, 401, 429, 500, 503])
async def test_http_error_status_raises_llmerror_with_original_message(status):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="upstream boom")

    with pytest.raises(LLMError) as err:
        await _client(handler).complete([ChatMessage(role="user", content="hi")])
    assert str(status) in str(err.value)
    assert "upstream boom" in str(err.value)


async def test_llmerror_never_leaks_api_key():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="invalid key sk-secret")

    with pytest.raises(LLMError) as err:
        await _client(handler).complete([ChatMessage(role="user", content="hi")])
    assert "sk-secret" not in str(err.value)


async def test_transport_failure_raises_llmerror():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    with pytest.raises(LLMError) as err:
        await _client(handler).complete([ChatMessage(role="user", content="hi")])
    assert "no route" in str(err.value)


async def test_invalid_json_body_raises_llmerror():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json")

    with pytest.raises(LLMError):
        await _client(handler).complete([ChatMessage(role="user", content="hi")])


async def test_anthropic_error_also_raises_llmerror():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="anthropic down")

    with pytest.raises(LLMError) as err:
        await _client(handler, cls=AnthropicClient).complete([ChatMessage(role="user", content="hi")])
    assert "anthropic down" in str(err.value)


async def test_client_close_is_idempotent():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    client = _client(handler)
    await client.close()
    await client.close()


# ---------- AC-3.6 factory ----------


def _settings(**over):
    env = {"TG_BOT_TOKEN": "t", "LLM_API_KEY": "k", **over}
    return load_settings(env)


def test_build_client_returns_openai_for_openai_provider():
    client = build_client(_settings(LLM_PROVIDER="openai"))
    assert isinstance(client, OpenAIClient)


def test_build_client_returns_anthropic_for_anthropic_provider():
    client = build_client(_settings(LLM_PROVIDER="anthropic"))
    assert isinstance(client, AnthropicClient)


def test_build_client_carries_settings_values():
    client = build_client(_settings(LLM_MODEL="gpt-x", LLM_BASE_URL="https://proxy.test/v1/"))
    assert client.model == "gpt-x"
    assert client.base_url == "https://proxy.test/v1"


def test_unknown_provider_rejected_at_settings_level():
    with pytest.raises(ConfigError):
        _settings(LLM_PROVIDER="llama")


def test_build_client_rejects_unknown_provider_defensively():
    settings = _settings()
    object.__setattr__(settings, "llm_provider", "llama")
    with pytest.raises(LLMError):
        build_client(settings)
