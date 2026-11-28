"""SKILL.md frontmatter 解析。

功能實作位置：
- SkillParseError  : 解析錯誤（AC-5.2 / 5.3）
- ParsedSkill      : 不可變技能物件（name / description / body / meta / enabled）
- slugify()        : 名稱正規化為安全 slug（AC-5.1）
- parse_skill()    : 切出 frontmatter 與本文，驗證必填欄位（AC-5.1 / 5.4）
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping

import yaml

from ..core.errors import detail

_FENCE = "---"
_SLUG_RE = re.compile(r"[^a-z0-9]+")
TEMPLATE = "---\nname: git\ndescription: 什麼時候該用這個技能\n---\n\n技能內容"


class SkillParseError(Exception):
    """SKILL.md 格式不正確。"""


@dataclass(frozen=True, slots=True)
class ParsedSkill:
    name: str
    description: str
    body: str
    meta: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True


def slugify(raw: str) -> str:
    return _SLUG_RE.sub("-", raw.strip().lower()).strip("-")


def _split(text: str) -> tuple[str, str]:
    lines = text.split("\n")
    start = next((i for i, line in enumerate(lines) if line.strip()), None)
    if start is None or lines[start].strip() != _FENCE:
        raise SkillParseError(
            detail(
                "缺少 YAML frontmatter",
                cause="檔案第一行不是 ---",
                fix=f"最小可用的 SKILL.md：\n{TEMPLATE}",
            )
        )
    for i in range(start + 1, len(lines)):
        if lines[i].strip() == _FENCE:
            return "\n".join(lines[start + 1 : i]), "\n".join(lines[i + 1 :]).strip()
    raise SkillParseError(
        detail(
            "frontmatter 沒有結尾",
            cause="只找到開頭的 ---，缺少第二個 ---",
            fix=f"在 name / description 之後補一行 ---：\n{TEMPLATE}",
        )
    )


def parse_skill(text: str) -> ParsedSkill:
    if not text or not text.strip():
        raise SkillParseError(
            detail(
                "技能內容為空",
                cause="沒有收到任何文字",
                fix=f"貼上 SKILL.md 內容：\n{TEMPLATE}",
            )
        )
    head, body = _split(text.replace("\r\n", "\n").replace("\r", "\n"))
    try:
        meta = yaml.safe_load(head) or {}
    except yaml.YAMLError as exc:
        raise SkillParseError(
            detail(
                "frontmatter 的 YAML 無法解析",
                cause=str(exc).replace("\n", " "),
                fix=f"每行用「欄位: 值」格式：\n{TEMPLATE}",
            )
        ) from exc
    if not isinstance(meta, Mapping):
        raise SkillParseError(
            detail(
                "frontmatter 必須是 key/value 對應",
                cause="解析結果不是物件（可能寫成了清單）",
                fix=f"改成欄位形式：\n{TEMPLATE}",
            )
        )

    meta = dict(meta)
    name = slugify(str(meta.pop("name", "") or ""))
    description = str(meta.pop("description", "") or "").strip()
    if not name:
        raise SkillParseError(
            detail(
                "frontmatter 缺少 name",
                cause="name 未填寫或不含英數字元",
                fix=f"補上 name（會轉成小寫 slug）：\n{TEMPLATE}",
            )
        )
    if not description:
        raise SkillParseError(
            detail(
                "frontmatter 缺少 description",
                cause="description 未填寫，技能無法判斷何時該注入",
                fix=f"補上 description，寫清楚使用時機：\n{TEMPLATE}",
            )
        )
    if not body.strip():
        raise SkillParseError(
            detail(
                "技能本文為空",
                cause="frontmatter 之後沒有任何內容",
                fix=f"在第二個 --- 之後寫入技能內容：\n{TEMPLATE}",
            )
        )
    return ParsedSkill(name=name, description=description, body=body, meta=meta)
