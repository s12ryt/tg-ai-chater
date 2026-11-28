"""Skill 命中判定與 system prompt 組裝。

功能實作位置：
- BASE_PROMPT         : 預設系統指示
- _tokens()           : 文字切出英數詞與 CJK 片段
- score()             : 以 name/description 關鍵詞計算命中分數（AC-5.8）
- select_skills()     : 過濾 disabled、未命中（AC-5.9 / 5.10）
- build_system_prompt(): 依分數排序並以預算截斷（AC-5.11）
"""

from __future__ import annotations

import re

from .parser import ParsedSkill

BASE_PROMPT = (
    "你是一個 Telegram AI 助手。回答精簡、使用使用者的語言，"
    "需要時主動使用已掛載的工具。"
)
BUDGET = 6000
_WORD_RE = re.compile(r"[a-z0-9]+")
_CJK_RE = re.compile(r"[\u3400-\u9fff]+")
_MIN_WORD = 2


def _tokens(text: str) -> tuple[set[str], list[str]]:
    lower = text.lower()
    words = {w for w in _WORD_RE.findall(lower) if len(w) >= _MIN_WORD}
    return words, _CJK_RE.findall(lower)


def score(message: str, skill: ParsedSkill) -> int:
    msg_words, msg_cjk = _tokens(message)
    if not msg_words and not msg_cjk:
        return 0
    key_words, key_cjk = _tokens(f"{skill.name} {skill.description}")
    hits = len(msg_words & key_words)
    for chunk in key_cjk:
        for i in range(len(chunk) - 1):
            if any(chunk[i : i + 2] in m for m in msg_cjk):
                hits += 1
                break
    return hits


def select_skills(message: str, skills: list[ParsedSkill]) -> list[ParsedSkill]:
    ranked = [(score(message, s), i, s) for i, s in enumerate(skills) if s.enabled]
    ranked = [r for r in ranked if r[0] > 0]
    ranked.sort(key=lambda r: (-r[0], r[1]))
    return [s for _, _, s in ranked]


def build_system_prompt(
    message: str,
    skills: list[ParsedSkill],
    *,
    base: str = BASE_PROMPT,
    budget: int = BUDGET,
) -> str:
    parts: list[str] = []
    used = 0
    if budget <= 0:
        return base
    for skill in select_skills(message, skills):
        block = f"## Skill: {skill.name}\n{skill.description}\n\n{skill.body}".strip()
        room = budget - used
        if len(block) > room:
            if parts:
                continue
            block = block[:budget]
        used += len(block)
        parts.append(block)
    if not parts:
        return base
    return f"{base}\n\n# 已啟用技能\n\n" + "\n\n---\n\n".join(parts)
