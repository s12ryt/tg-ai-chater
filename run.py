"""啟動入口：組裝設定、DB、LLM、MCP、Agent 與 Telegram polling。

功能實作位置：
- build_stack()  : 建立並接線所有元件（含 DB 既有 MCP 還原、群組印象記憶）
- main()         : 先載入 .env 再依 LOG_LEVEL 設定 log，印設定摘要後啟動 polling，結束時釋放資源
"""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from tgbot.bot.app import build_dispatcher
from tgbot.bot.probe import prepare
from tgbot.bot.service import BotService
from tgbot.config import load_settings
from tgbot.core.agent import ChatAgent
from tgbot.core.memory import MemoryKeeper
from tgbot.db.conn import open_db
from tgbot.db.servers import list_servers
from tgbot.llm import build_client
from tgbot.logsetup import setup, summary
from tgbot.mcp.hub import McpHub
from tgbot.patch.applier import PatchApplier, make_pytest_runner
from tgbot.patch.author import PatchAuthor
from tgbot.patch.vcs import GitRepo

log = logging.getLogger("tgbot")


async def build_stack():
    settings = load_settings()
    conn = await open_db(settings.db_path)
    llm = build_client(settings)
    hub = McpHub(timeout=settings.mcp_tool_timeout)

    failures = await hub.restore(await list_servers(conn))
    for item in failures:
        log.warning("MCP 還原失敗 %s", item)

    skills_box: list = []
    service = BotService(
        settings=settings,
        conn=conn,
        agent=ChatAgent(
            conn=conn,
            llm=llm,
            tools=hub.registry,
            skills=lambda: skills_box,
            max_history=settings.max_history,
            max_rounds=settings.max_tool_rounds,
            tz=settings.bot_tz,
        ),
        mcp=hub,
        memory=MemoryKeeper(conn=conn, llm=llm, budget=settings.skill_inject_budget // 4),
        author=PatchAuthor(settings.project_root, llm),
        applier=PatchApplier(
            GitRepo(settings.project_root),
            test_runner=make_pytest_runner(settings.project_root),
        ),
    )

    async def refresh():
        while True:
            skills_box[:] = await service.active_skills()
            await asyncio.sleep(5)

    return settings, conn, llm, hub, service, refresh


async def main() -> None:
    load_dotenv(Path(__file__).with_name(".env"))
    setup(os.environ.get("LOG_LEVEL"))
    settings, conn, llm, hub, service, refresh = await build_stack()

    from aiogram import Bot

    bot = Bot(settings.tg_token)
    dispatcher = build_dispatcher(service)
    task = asyncio.create_task(refresh())
    try:
        log.info(summary(settings, await service.context_limit()))
        log.info(await prepare(bot))
        await dispatcher.start_polling(bot)
    finally:
        task.cancel()
        await hub.aclose()
        await llm.close()
        await conn.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
