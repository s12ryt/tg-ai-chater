"""串流：SSE 組裝、上游 usage、首字延遲與生成階段 tokens/s（AC-19.7、D20）。"""

import json

import httpx
import pytest

from tgbot.bot.stats import stats_line
from tgbot.core import agent as agent_mod
from tgbot.core.agent import ChatAgent
from tgbot.core.usage import accumulate
from tgbot.llm.anthropic_client import AnthropicClient
from tgbot.llm.openai_client import OpenAIClient
from tgbot.llm.types import ChatMessage, LLMError, LLMReply

MESSAGES = [ChatMessage(role="user", content="你好")]


def sse(*objs) -> str:
    return "".join(f"data: {json.dumps(o, ensure_ascii=False)}\n\n" for o in objs) + "data: [DONE]\n\n"


def chunk(delta, finish=None) -> dict:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def client(cls, responder):
    seen = []

    def handle(request):
        seen.append(json.loads(request.content))
        return responder(len(seen))

    http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    built = cls(model="m", api_key="secret", base_url="https://llm.test/v1", timeout=5, http=http)
    return built, seen


OPENAI_TEXT_STREAM = sse(
    chunk({"role": "assistant", "content": "你"}),
    chunk({"content": "好呀"}),
    chunk({}, "stop"),
    {"choices": [], "usage": {"prompt_tokens": 80, "completion_tokens": 3}},
)
OPENAI_TOOL_STREAM = sse(
    chunk(
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "index": 0,
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "get_weather", "arguments": ""},
                }
            ],
        }
    ),
    chunk({"tool_calls": [{"index": 0, "function": {"arguments": '{"city":'}}]}),
    chunk({"tool_calls": [{"index": 0, "function": {"arguments": '"台北"}'}}]}),
    chunk({}, "tool_calls"),
    {"choices": [], "usage": {"prompt_tokens": 120, "completion_tokens": 14}},
)
ANTHROPIC_EVENTS = [
    {"type": "message_start", "message": {"usage": {"input_tokens": 50, "output_tokens": 1}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "你"}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "好"}},
    {"type": "content_block_stop", "index": 0},
    {
        "type": "content_block_start",
        "index": 1,
        "content_block": {"type": "tool_use", "id": "toolu_1", "name": "lookup", "input": {}},
    },
    {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"q":'}},
    {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '"魚"}'}},
    {"type": "content_block_stop", "index": 1},
    {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 12}},
    {"type": "message_stop"},
]
ANTHROPIC_STREAM = "".join(
    f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in ANTHROPIC_EVENTS
)


async def test_openai_stream_assembles_text_and_usage():
    llm, seen = client(OpenAIClient, lambda n: httpx.Response(200, text=OPENAI_TEXT_STREAM))
    reply = await llm.stream(MESSAGES, system="系統")
    assert seen[0]["stream"] is True
    assert seen[0]["stream_options"] == {"include_usage": True}
    assert seen[0]["messages"][0] == {"role": "system", "content": "系統"}
    assert (reply.text, reply.prompt_tokens, reply.completion_tokens) == ("你好呀", 80, 3)
    assert reply.usage_estimated is False
    assert reply.first_latency is not None and reply.first_latency <= reply.elapsed


async def test_openai_stream_assembles_tool_call_deltas():
    llm, _ = client(OpenAIClient, lambda n: httpx.Response(200, text=OPENAI_TOOL_STREAM))
    reply = await llm.stream(MESSAGES)
    assert reply.text == ""
    assert [(c.id, c.name, c.arguments) for c in reply.tool_calls] == [
        ("call_1", "get_weather", {"city": "台北"})
    ]
    assert reply.completion_tokens == 14


async def test_openai_stream_retries_without_stream_options_on_400():
    def respond(n):
        if n == 1:
            return httpx.Response(400, json={"error": {"message": "unknown field stream_options"}})
        body = "data: not json\n\n" + sse(chunk({"content": "嗨"}), {"choices": []})
        return httpx.Response(200, text=body)

    llm, seen = client(OpenAIClient, respond)
    reply = await llm.stream(MESSAGES)
    assert len(seen) == 2 and "stream_options" not in seen[1]
    assert (reply.text, reply.usage_estimated) == ("嗨", True)


async def test_openai_stream_does_not_retry_other_errors():
    llm, seen = client(OpenAIClient, lambda n: httpx.Response(500, text="boom"))
    with pytest.raises(LLMError):
        await llm.stream(MESSAGES)
    assert len(seen) == 1


async def test_anthropic_stream_assembles_text_tools_and_usage():
    llm, seen = client(AnthropicClient, lambda n: httpx.Response(200, text=ANTHROPIC_STREAM))
    reply = await llm.stream(MESSAGES, system="系統")
    assert seen[0]["stream"] is True and seen[0]["system"] == "系統"
    assert (reply.text, reply.prompt_tokens, reply.completion_tokens) == ("你好", 50, 12)
    assert [(c.id, c.name, c.arguments) for c in reply.tool_calls] == [("toolu_1", "lookup", {"q": "魚"})]
    assert reply.first_latency is not None


def test_usage_tracks_first_latency_and_generation_time():
    usage = None
    for reply in (
        LLMReply(prompt_tokens=10, completion_tokens=5, elapsed=1.0, first_latency=0.8),
        LLMReply(prompt_tokens=20, completion_tokens=15, elapsed=1.0, first_latency=0.5),
    ):
        usage = accumulate(usage, reply)
    assert usage.first_latency == pytest.approx(0.8)
    assert usage.generation == pytest.approx(0.7)
    line = stats_line(usage, None)
    assert "首字 0.8s" in line and "28.6 tokens/s" in line


@pytest.fixture
def no_db(monkeypatch):
    async def add(*args, **kwargs):
        return None

    async def get(*args, **kwargs):
        return []

    monkeypatch.setattr(agent_mod, "add_message", add)
    monkeypatch.setattr(agent_mod, "get_history", get)


class NoTools:
    def specs(self):
        return []

    async def call(self, name, arguments):
        return ""


async def test_agent_prefers_streaming(no_db):
    llm, _ = client(OpenAIClient, lambda n: httpx.Response(200, text=OPENAI_TEXT_STREAM))
    agent = ChatAgent(conn=None, llm=llm, tools=NoTools())
    assert await agent.handle(1, "你好") == "你好呀"
    assert agent.last_usage.first_latency is not None
    assert agent.last_usage.prompt_tokens == 80


async def test_stream_connection_error_becomes_llm_error():
    def boom(request):
        raise httpx.ConnectError("nope")

    http = httpx.AsyncClient(transport=httpx.MockTransport(boom))
    llm = OpenAIClient(model="m", api_key="secret", base_url="https://llm.test/v1", timeout=5, http=http)
    with pytest.raises(LLMError) as exc:
        await llm.stream(MESSAGES)
    assert exc.value.status is None
    assert "secret" not in str(exc.value)
