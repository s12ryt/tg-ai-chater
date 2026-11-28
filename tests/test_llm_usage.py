"""LLM client 回填上游 usage 與計時（AC-19.1、D17）。"""

import httpx

from tgbot.llm.anthropic_client import AnthropicClient
from tgbot.llm.openai_client import OpenAIClient
from tgbot.llm.tokens import estimate_request, estimate_text
from tgbot.llm.types import ChatMessage, ToolSpec

MESSAGES = [ChatMessage(role="system", content="系統"), ChatMessage(role="user", content="你好")]
TOOL = ToolSpec(name="get_weather", description="查天氣", parameters={"type": "object", "properties": {}})
PLAIN = {"choices": [{"message": {"content": "嗨"}}]}


def client(cls, body):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    http = httpx.AsyncClient(transport=transport)
    return cls(model="m", api_key="secret", base_url="https://llm.test/v1", timeout=5, http=http)


async def test_openai_takes_usage_from_upstream():
    body = {"choices": [{"message": {"content": "嗨"}}], "usage": {"prompt_tokens": 120, "completion_tokens": 7}}
    reply = await client(OpenAIClient, body).complete(MESSAGES)
    assert (reply.text, reply.prompt_tokens, reply.completion_tokens) == ("嗨", 120, 7)
    assert reply.usage_estimated is False
    assert reply.elapsed >= 0.0


async def test_openai_without_usage_estimates_including_tools():
    bare = await client(OpenAIClient, PLAIN).complete(MESSAGES)
    with_tools = await client(OpenAIClient, PLAIN).complete(MESSAGES, tools=[TOOL])
    assert bare.usage_estimated is True
    assert bare.prompt_tokens == estimate_request("", MESSAGES)
    assert bare.completion_tokens == estimate_text("嗨")
    assert with_tools.prompt_tokens > bare.prompt_tokens


async def test_anthropic_takes_usage_from_upstream():
    body = {"content": [{"type": "text", "text": "嗨"}], "usage": {"input_tokens": 50, "output_tokens": 3}}
    reply = await client(AnthropicClient, body).complete(MESSAGES)
    assert (reply.prompt_tokens, reply.completion_tokens, reply.usage_estimated) == (50, 3, False)


async def test_anthropic_without_usage_estimates():
    reply = await client(AnthropicClient, {"content": [{"type": "text", "text": "嗨"}]}).complete(MESSAGES)
    assert (reply.usage_estimated, reply.prompt_tokens) == (True, estimate_request("", MESSAGES))


def test_partial_or_malformed_usage_is_treated_as_missing():
    reply = OpenAIClient.parse_reply({"choices": [{"message": {"content": "嗨"}}], "usage": {"prompt_tokens": 9}})
    assert (reply.prompt_tokens, reply.completion_tokens) == (None, None)
    bad = {"choices": [{"message": {"content": "嗨"}}], "usage": {"prompt_tokens": "x", "completion_tokens": -1}}
    assert OpenAIClient.parse_reply(bad).prompt_tokens is None
