"""回覆統計列（AC-19.5）。

功能實作位置：
1. stats_line() : 組出「上下文 已用 / 總量｜本輪輸出｜tokens/s｜首字」一行；估算值標「估」、總量未設定標「未設定」
"""

from __future__ import annotations

from ..core.usage import Usage


def stats_line(usage: Usage, limit: int | None) -> str:
    used = f"{usage.prompt_tokens:,}" + ("（估）" if usage.estimated else "")
    context = f"上下文 {used} / {limit:,} tokens" if limit else f"上下文 {used} / 未設定 tokens"
    if limit and usage.prompt_tokens:
        context += f"（{min(100, usage.prompt_tokens * 100 // limit)}%）"
    parts = [context, f"本輪輸出 {usage.completion_tokens:,} tokens"]
    if usage.completion_tokens and usage.generation > 0:
        parts.append(f"{usage.completion_tokens / usage.generation:.1f} tokens/s")
    elif usage.completion_tokens and usage.elapsed > 0:
        parts.append(f"{usage.completion_tokens / usage.elapsed:.1f} tokens/s")
    if usage.first_latency is not None:
        parts.append(f"首字 {usage.first_latency:.1f}s")
    return "【用量】" + "｜".join(parts)
