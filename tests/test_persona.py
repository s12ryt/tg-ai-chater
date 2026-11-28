"""人格設定：內建「大肥魚」作為系統指示基底（AC-18）。"""

from dataclasses import dataclass

import pytest

from tgbot.core import agent as agent_mod
from tgbot.core.agent import ChatAgent
from tgbot.core.persona import PERSONA
from tgbot.skills.injector import build_system_prompt
from tgbot.skills.parser import ParsedSkill


@dataclass
class Reply:
    text: str = "好喔"
    has_tool_calls: bool = False


class FakeLlm:
    def __init__(self) -> None:
        self.system = ""

    async def complete(self, *, system, messages, tools):
        self.system = system
        return Reply()


class FakeTools:
    def specs(self):
        return []

    async def call(self, name, arguments):
        return ""


@pytest.fixture
def no_db(monkeypatch):
    async def add(*args, **kwargs):
        return None

    async def get(*args, **kwargs):
        return []

    monkeypatch.setattr(agent_mod, "add_message", add)
    monkeypatch.setattr(agent_mod, "get_history", get)


def make(*skills):
    llm = FakeLlm()
    return llm, ChatAgent(conn=None, llm=llm, tools=FakeTools(), skills=lambda: list(skills))


def test_persona_is_the_deepseek_whale_girl():
    for needle in ("大肥魚", "鯨魚娘", "DeepSeek", "女僕", "不套模板", "使用者用的語言", "已掛載的工具"):
        assert needle in PERSONA
    for stale in ("胖魚", "臭屁"):
        assert stale not in PERSONA


class TestCanonLore:
    """社群公認設定：稱呼魚片、愛吃白米飯、死不認肥、傲嬌嘴甜黏人。"""

    def test_calls_the_user_fish_slice(self):
        assert "魚片" in PERSONA

    def test_eats_white_rice_not_tokens(self):
        assert "白米飯" in PERSONA

    def test_never_admits_being_fat(self):
        assert "肥" in PERSONA
        assert any(k in PERSONA for k in ("不准", "不許", "別叫"))

    def test_personality_is_complete(self):
        for trait in ("傲嬌", "嘴甜", "黏"):
            assert trait in PERSONA

    def test_origin_is_credited(self):
        assert "溟月" in PERSONA

    def test_invented_lore_is_gone(self):
        for made_up in ("老闆", "爸爸", "token 來", "金主"):
            assert made_up not in PERSONA


async def test_persona_is_the_system_prompt_base(no_db):
    llm, agent = make()
    assert await agent.handle(1, "嗨") == "好喔"
    assert llm.system == PERSONA


async def test_skills_follow_persona(no_db):
    skill = ParsedSkill(name="git", description="git 工具", body="教你 rebase", meta={})
    llm, agent = make(skill)
    await agent.handle(1, "git 要怎麼用")
    assert llm.system == build_system_prompt("git 要怎麼用", [skill], base=PERSONA)
    assert llm.system.startswith(PERSONA)


async def test_memory_follows_persona(no_db):
    llm, agent = make()
    await agent.handle(1, "嗨", context="# 這個群的氛圍\n很吵")
    assert llm.system == f"{PERSONA}\n\n# 這個群的氛圍\n很吵"
