"""設定載入與權限集合解析（AC-1.1 ~ AC-1.3）。

功能實作位置：
1. ConfigError            L24   設定錯誤型別
2. parse_ids              L28   逗號分隔 Telegram id -> frozenset[int]
3. Settings               L45   不可變設定載體，敏感欄位不入 repr
4. load_settings          L108  從 Mapping/os.environ 載入並驗證
5. _positive_int/_float   L71   數值欄位驗證輔助
6. _optional              L97   未設用預設、明確空字串代表停用（PRIVACY_PREFIX）
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from .core.privacy import PREFIX

PROVIDERS = frozenset({"openai", "anthropic"})
_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    """設定缺失或格式錯誤。"""


def parse_ids(raw: str | None) -> frozenset[int]:
    """解析逗號分隔的 Telegram id；容忍空白與多餘逗號，拒絕非數字。"""
    if not raw:
        return frozenset()
    ids: set[int] = set()
    for chunk in raw.split(","):
        token = chunk.strip()
        if not token:
            continue
        try:
            ids.add(int(token))
        except ValueError:
            raise ConfigError(f"ID 清單含非數字項目: {token!r}") from None
    return frozenset(ids)


@dataclass(frozen=True, slots=True)
class Settings:
    tg_token: str = field(repr=False)
    admin_ids: frozenset[int]
    patch_approver_ids: frozenset[int]
    llm_provider: str
    llm_model: str
    llm_api_key: str = field(repr=False)
    llm_base_url: str
    llm_timeout: float
    db_path: Path
    skills_dir: Path
    project_root: Path
    max_history: int
    max_tool_rounds: int
    mcp_tool_timeout: float
    skill_inject_budget: int
    bot_tz: str = "UTC"
    privacy_prefix: str = PREFIX

    def is_admin(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self.admin_ids

    def can_approve_patch(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self.patch_approver_ids


def _positive_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        raise ConfigError(f"{key} 必須為整數，收到 {raw!r}") from None
    if value <= 0:
        raise ConfigError(f"{key} 必須大於 0，收到 {value}")
    return value


def _positive_float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        raise ConfigError(f"{key} 必須為數字，收到 {raw!r}") from None
    if value <= 0:
        raise ConfigError(f"{key} 必須大於 0，收到 {value}")
    return value


def _optional(env: Mapping[str, str], key: str, default: str) -> str:
    """未設定時用預設值；明確設成空字串代表停用該功能。"""
    raw = env.get(key)
    return default if raw is None else raw.strip()


def _resolve(root: Path, raw: str) -> Path:
    path = Path(raw.strip()).expanduser()
    return path if path.is_absolute() else root / path


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """建立 Settings；缺少必填或格式錯誤時拋出 ConfigError。"""
    env = os.environ if env is None else env

    token = (env.get("TG_BOT_TOKEN") or "").strip()
    if not token:
        raise ConfigError("缺少必填設定 TG_BOT_TOKEN")

    provider = (env.get("LLM_PROVIDER") or "openai").strip().lower()
    if provider not in PROVIDERS:
        raise ConfigError(f"LLM_PROVIDER 不支援 {provider!r}，可用：{sorted(PROVIDERS)}")

    root = _resolve(_ROOT, env.get("PROJECT_ROOT") or str(_ROOT))
    return Settings(
        tg_token=token,
        admin_ids=parse_ids(env.get("ADMIN_IDS")),
        patch_approver_ids=parse_ids(env.get("PATCH_APPROVER_IDS")),
        llm_provider=provider,
        llm_model=(env.get("LLM_MODEL") or "gpt-4o-mini").strip(),
        llm_api_key=(env.get("LLM_API_KEY") or "").strip(),
        llm_base_url=(env.get("LLM_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/"),
        llm_timeout=_positive_float(env, "LLM_TIMEOUT", 120.0),
        db_path=_resolve(root, env.get("DB_PATH") or "data/bot.db"),
        skills_dir=_resolve(root, env.get("SKILLS_DIR") or "skills_store"),
        project_root=root,
        max_history=_positive_int(env, "MAX_HISTORY", 40),
        max_tool_rounds=_positive_int(env, "MAX_TOOL_ROUNDS", 8),
        mcp_tool_timeout=_positive_float(env, "MCP_TOOL_TIMEOUT", 60.0),
        skill_inject_budget=_positive_int(env, "SKILL_INJECT_BUDGET", 6000),
        bot_tz=(env.get("BOT_TZ") or "").strip() or "UTC",
        privacy_prefix=_optional(env, "PRIVACY_PREFIX", PREFIX),
    )
