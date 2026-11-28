"""LLM 客戶端工廠（AC-3.6）。

功能實作位置：
1. build_client   L14  依 settings.llm_provider 建構對應客戶端
"""

from __future__ import annotations

from ..config import Settings
from .anthropic_client import AnthropicClient
from .base import BaseClient
from .openai_client import OpenAIClient
from .types import LLMError

_CLIENTS: dict[str, type[BaseClient]] = {"openai": OpenAIClient, "anthropic": AnthropicClient}


def build_client(settings: Settings) -> BaseClient:
    cls = _CLIENTS.get(settings.llm_provider)
    if cls is None:
        raise LLMError(f"不支援的 LLM provider: {settings.llm_provider!r}")
    return cls(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=settings.llm_timeout,
    )
