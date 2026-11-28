"""啟動自檢探針：向 Telegram 取事實，交給 doctor 判讀。

功能位置：
- collect_facts(bot)  第 25 行：查 getMe 與 getWebhookInfo，攤平成 BotFacts
- prepare(bot)        第 40 行：清掉殘留 webhook 並回傳中文自檢報告

設計約束：
- 這層只負責 I/O 與降級，判讀規則一律交給 bot/doctor.py（純邏輯）
- 任何 Telegram 呼叫失敗都不得中斷啟動，改以報告文字告知
"""

from __future__ import annotations

import logging

from .doctor import BotFacts, report

log = logging.getLogger("tgbot")

_PROBE_FAIL = "啟動自檢無法完成，機器人仍會嘗試運作；請確認 TG_BOT_TOKEN 與網路連線。"


async def collect_facts(bot) -> BotFacts:
    """查 Telegram 取得自檢所需事實。"""
    me = await bot.get_me()
    hook = await bot.get_webhook_info()
    return BotFacts(
        username=me.username or "",
        reads_all_group_messages=bool(getattr(me, "can_read_all_group_messages", False)),
        webhook_url=hook.url or "",
        pending_updates=hook.pending_update_count or 0,
    )


async def prepare(bot) -> str:
    """啟動前置：清殘留 webhook，回傳中文自檢報告（永不拋例外）。"""
    try:
        facts = await collect_facts(bot)
    except Exception as exc:
        log.warning("啟動自檢失敗 %s", exc)
        return _PROBE_FAIL
    if facts.webhook_url:
        try:
            await bot.delete_webhook(drop_pending_updates=True)
        except Exception as exc:
            log.warning("清除 webhook 失敗 %s", exc)
    return report(facts)
