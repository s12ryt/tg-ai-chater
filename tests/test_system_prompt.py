"""client 必須接受 system= 關鍵字：agent、側寫、補丁都以這種方式呼叫（正式路徑回歸）。"""

import json

import httpx
import pytest

from tgbot.core import agent as agent_mod
from tgbot.core.agent import ChatAgent
from tgbot.llm.anthropic_client import AnthropicClient
from tgbot.llm.openai_client import OpenAIClient
from tgbot.llm.tokens import estimate_request
from tgbot.llm.types import ChatMessage

MESSAGES = [ChatMessage(role="user", content="你好")]
OPENAI_BODY = {"choices": [{"message": {"content": "嗨"}}]}
ANTHROPIC_BODY = {"content": [{"type": "text", "text": "嗨"}]}


def client(cls, body):
    seen = []

    def handle(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=body)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    built = cls(model="m", api_key="secret", base_url="https://llm.test/v1", timeout=5, http=http)
    return built, seen


async def test_openai_sends_system_message_and_counts_it():
    llm, seen = client(OpenAIClient, OPENAI_BODY)
    reply = await llm.complete(MESSAGES, system="系統")
    assert seen[0]["messages"][0] == {"role": "system", "content": "系統"}
    assert reply.prompt_tokens == estimate_request("系統", MESSAGES)


async def test_anthropic_sends_system_field():
    llm, seen = client(AnthropicClient, ANTHROPIC_BODY)
    reply = await llm.complete(MESSAGES, system="系統")
    assert seen[0]["system"] == "系統"
    assert all(m["role"] != "system" for m in seen[0]["messages"])
    assert reply.prompt_tokens == estimate_request("系統", MESSAGES)


async def test_without_system_is_unchanged():
    openai, seen = client(OpenAIClient, OPENAI_BODY)
    await openai.complete(MESSAGES)
    assert "system" not in seen[0] and seen[0]["messages"][0]["role"] == "user"
    claude, seen2 = client(AnthropicClient, ANTHROPIC_BODY)
    await claude.complete(MESSAGES)
    assert "system" not in seen2[0]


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


STREAM = 'data: {"choices":[{"index":0,"delta":{"content":"嗨"},"finish_reason":null}]}\n\ndata: [DONE]\n\n'


async def test_agent_works_with_real_client(no_db):
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, text=STREAM)))
    llm = OpenAIClient(model="m", api_key="secret", base_url="https://llm.test/v1", timeout=5, http=http)
    agent = ChatAgent(conn=None, llm=llm, tools=NoTools())
    assert await agent.handle(1, "你好") == "嗨"
    assert agent.last_usage is not None
