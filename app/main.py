"""Mira entrypoint: long polling, hourly retention cleanup."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer

from app.auth import PasswordGate
from app.cleanup import cleanup_jobs
from app.config import Settings
from app.db import Database
from app.downloader import DownloadManager
from app.handlers import Context, build_router

log = logging.getLogger("mira")


def build_bot(settings: Settings) -> Bot:
    if settings.telegram_api_base_url:
        session = AiohttpSession(
            api=TelegramAPIServer.from_base(settings.telegram_api_base_url)
        )
        return Bot(token=settings.bot_token, session=session)
    return Bot(token=settings.bot_token)


async def _cleanup_loop(ctx: Context) -> None:
    while True:
        await asyncio.sleep(3600)
        try:
            removed = await cleanup_jobs(
                ctx.db, ctx.settings.data_dir, ctx.settings.retention_hours
            )
            if removed:
                log.info("retention cleanup removed %d job(s)", removed)
        except Exception:  # noqa: BLE001 - cleanup must never kill polling
            log.exception("retention cleanup failed")


async def _selftest(ctx: Context) -> None:
    """Probe one URL after startup so deployment egress can be verified in logs."""
    url = ctx.settings.selftest_url
    assert url
    await asyncio.sleep(5)
    try:
        info = await ctx.manager.probe(url)
        log.info(
            "selftest OK: %s (proxy=%s)",
            info.get("title"),
            ctx.settings.ytdlp_proxy or "direct",
        )
    except Exception as exc:  # noqa: BLE001 - diagnostics must not crash startup
        log.warning(
            "selftest FAILED (proxy=%s): %s",
            ctx.settings.ytdlp_proxy or "direct",
            exc,
        )


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    db = Database(settings.data_dir / "mira.db")
    await db.init()
    manager = DownloadManager(settings, db)
    bot = build_bot(settings)
    ctx = Context(
        settings=settings,
        db=db,
        gate=PasswordGate(settings.passwords),
        manager=manager,
        bot=bot,
    )
    me = await bot.get_me()
    log.info(
        "starting as @%s (local_api=%s, max_upload=%sMB)",
        me.username,
        bool(settings.telegram_api_base_url),
        settings.max_upload_mb,
    )

    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(ctx))
    if settings.selftest_url:
        asyncio.create_task(_selftest(ctx))
    cleanup_task = asyncio.create_task(_cleanup_loop(ctx))
    try:
        await dispatcher.start_polling(bot)
    finally:
        cleanup_task.cancel()


def run() -> None:
    if "--check" in sys.argv:
        settings = Settings.from_env()
        print(
            "config ok: "
            f"data_dir={settings.data_dir} "
            f"max_upload={settings.max_upload_mb}MB "
            f"local_api={bool(settings.telegram_api_base_url)}"
        )
        return
    asyncio.run(main())


if __name__ == "__main__":
    run()
