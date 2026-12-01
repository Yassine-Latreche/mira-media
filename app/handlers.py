"""Telegram handlers: auth gate, link flow, callbacks, admin commands."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass, field

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, FSInputFile, Message

from app import texts
from app.auth import PasswordGate
from app.cleanup import cleanup_jobs
from app.config import Settings
from app.db import Database
from app.downloader import (
    DownloadFailed,
    DownloadManager,
    FileTooLarge,
    Job,
    new_job,
)
from app.formats import (
    AudioTrack,
    VideoOption,
    audio_tracks,
    estimate_audio_size,
    estimate_size,
    format_selector,
    human_size,
    video_options,
)
from app.keyboards import (
    cancel_keyboard,
    delete_keyboard,
    media_keyboard,
    parse_callback,
    resolution_keyboard,
    track_keyboard,
)
from app.urls import extract_url, is_allowed_url

log = logging.getLogger("mira")


@dataclass(slots=True)
class PendingEntry:
    user_id: int
    url: str
    title: str
    duration: float | None
    options: list[VideoOption]
    tracks: list[AudioTrack]
    chat_id: int
    message_id: int


@dataclass(slots=True)
class Context:
    settings: Settings
    db: Database
    gate: PasswordGate
    manager: DownloadManager
    bot: Bot
    pending: dict[str, PendingEntry] = field(default_factory=dict)


async def _is_allowed(ctx: Context, user_id: int) -> bool:
    return ctx.settings.is_admin(user_id) or await ctx.db.is_authorized(user_id)


def _display_name(message: Message) -> str:
    user = message.from_user
    return user.first_name or user.username or "there"


def build_router(ctx: Context) -> Router:
    router = Router()
    router.message.filter(F.chat.type == "private")

    @router.message(CommandStart())
    async def start(message: Message) -> None:
        assert message.from_user is not None
        if await _is_allowed(ctx, message.from_user.id):
            text = texts.WELCOME.format(name=_display_name(message))
            if ctx.settings.is_admin(message.from_user.id):
                await message.answer(text + texts.ADMIN_HELP, parse_mode="Markdown")
            else:
                await message.answer(text)
        else:
            await message.answer(texts.NEED_PASSWORD)

    @router.message(Command("help"))
    async def help_cmd(message: Message) -> None:
        assert message.from_user is not None
        text = texts.HELP
        if ctx.settings.is_admin(message.from_user.id):
            text += texts.ADMIN_HELP
        await message.answer(text, parse_mode="Markdown")

    @router.message(Command("cancel"))
    async def cancel_cmd(message: Message) -> None:
        assert message.from_user is not None
        user_id = message.from_user.id
        dropped = False
        for pid, entry in list(ctx.pending.items()):
            if entry.user_id == user_id:
                ctx.pending.pop(pid, None)
                try:
                    await ctx.bot.edit_message_text(
                        texts.CANCELLED,
                        chat_id=entry.chat_id,
                        message_id=entry.message_id,
                    )
                except TelegramBadRequest:
                    pass
                dropped = True
        for job_id in ctx.manager.jobs_for(user_id):
            ctx.manager.cancel(job_id)
            dropped = True
        await message.answer(
            texts.CANCELLED if dropped else "Nothing to cancel. " + texts.SEND_LINK
        )

    @router.message(Command("users"))
    async def users_cmd(message: Message) -> None:
        assert message.from_user is not None
        if not ctx.settings.is_admin(message.from_user.id):
            return
        users = await ctx.db.list_users()
        if not users:
            await message.answer("No authorized users yet.")
            return
        lines = [
            f"`{u.user_id}` — @{u.username}" if u.username else f"`{u.user_id}`"
            for u in users
        ]
        await message.answer("\n".join(lines), parse_mode="Markdown")

    @router.message(Command("revoke"))
    async def revoke_cmd(message: Message) -> None:
        assert message.from_user is not None
        if not ctx.settings.is_admin(message.from_user.id):
            return
        parts = (message.text or "").split()
        if len(parts) != 2 or not parts[1].isdigit():
            await message.answer(texts.REVOKE_USAGE, parse_mode="Markdown")
            return
        target = int(parts[1])
        if await ctx.db.revoke(target):
            await message.answer(
                texts.REVOKED.format(user_id=target), parse_mode="Markdown"
            )
        else:
            await message.answer(
                texts.USER_NOT_FOUND.format(user_id=target), parse_mode="Markdown"
            )

    @router.message(Command("disk"))
    async def disk_cmd(message: Message) -> None:
        assert message.from_user is not None
        if not ctx.settings.is_admin(message.from_user.id):
            return
        total = 0
        files = 0
        jobs_dir = ctx.settings.data_dir / "jobs"
        if jobs_dir.is_dir():
            for path in jobs_dir.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    try:
                        total += path.stat().st_size
                        files += 1
                    except OSError:
                        pass
        records = len(await ctx.db.all_job_ids())
        await message.answer(
            f"💾 {human_size(total)} in {files} files · {records} jobs on record."
        )

    @router.message(Command("cleanup"))
    async def cleanup_cmd(message: Message) -> None:
        assert message.from_user is not None
        if not ctx.settings.is_admin(message.from_user.id):
            return
        removed = await cleanup_jobs(
            ctx.db, ctx.settings.data_dir, ctx.settings.retention_hours
        )
        await message.answer(f"🧹 Removed {removed} old job(s).")

    @router.message(F.text)
    async def on_text(message: Message) -> None:
        assert message.from_user is not None
        user = message.from_user

        if (
            ctx.settings.allowed_user_ids
            and user.id not in ctx.settings.allowed_user_ids
            and not ctx.settings.is_admin(user.id)
        ):
            await message.answer(texts.NOT_INVITED)
            return

        if not await _is_allowed(ctx, user.id):
            await _try_password(ctx, message, user.id)
            return

        url = extract_url(message.text or "")
        if url is None:
            await message.answer(texts.SEND_LINK)
            return
        if not is_allowed_url(url, ctx.settings.allow_any_site):
            await message.answer(texts.INVALID_LINK)
            return
        await _handle_link(ctx, message, user.id, url)

    @router.callback_query()
    async def on_callback(callback: CallbackQuery) -> None:
        assert callback.from_user is not None
        parsed = parse_callback(callback.data)
        if parsed is None or callback.message is None:
            await callback.answer()
            return
        action, pid, value = parsed
        user_id = callback.from_user.id
        admin = ctx.settings.is_admin(user_id)

        if action in ("media", "resolution", "track"):
            entry = ctx.pending.get(pid)
            if entry is None:
                await callback.answer(texts.EXPIRED, show_alert=True)
                return
            if entry.user_id != user_id and not admin:
                await callback.answer(texts.NOT_YOURS, show_alert=True)
                return
            await callback.answer()
            await _handle_choice(ctx, callback, pid, entry, action, value)
            return

        if action == "delete":
            job = await ctx.db.get_job(pid)
            if job is None:
                await callback.answer(texts.ALREADY_GONE, show_alert=True)
                return
            if job["user_id"] != user_id and not admin:
                await callback.answer(texts.NOT_YOURS, show_alert=True)
                return
            await ctx.manager.delete(pid)
            await callback.answer("Deleted")
            message = callback.message
            assert message is not None
            try:
                if message.caption is not None:
                    await message.edit_caption(caption=texts.DELETED_OK)
                else:
                    await message.edit_text(texts.DELETED_OK)
            except TelegramBadRequest:
                pass
            return

        if action == "cancel":
            ctx.manager.cancel(pid)
            entry = ctx.pending.pop(pid, None)
            if entry is not None:
                if entry.user_id != user_id and not admin:
                    ctx.pending[pid] = entry
                    await callback.answer(texts.NOT_YOURS, show_alert=True)
                    return
                await callback.answer("Cancelled")
                assert callback.message is not None
                try:
                    await callback.message.edit_text(texts.CANCELLED)
                except TelegramBadRequest:
                    pass
                return
            job = await ctx.db.get_job(pid)
            if job is not None and (job["user_id"] == user_id or admin):
                ctx.manager.cancel(pid)
                await callback.answer("Cancelling…")
                return
            await callback.answer(texts.EXPIRED, show_alert=True)

    return router


async def _try_password(ctx: Context, message: Message, user_id: int) -> None:
    assert message.from_user is not None
    candidate = (message.text or "").strip()
    if ctx.gate.is_locked(user_id):
        await message.answer(texts.LOCKED_OUT)
        return
    if ctx.gate.check(user_id, candidate):
        username = message.from_user.username
        await ctx.db.authorize(user_id, username=username)
        log.info("authorized user %s (@%s)", user_id, username)
        await message.answer(texts.WELCOME.format(name=_display_name(message)))
    else:
        await message.answer(texts.WRONG_PASSWORD)


async def _handle_link(
    ctx: Context, message: Message, user_id: int, url: str
) -> None:
    import uuid

    status = await message.answer(texts.FETCHING)
    try:
        info = await ctx.manager.probe(url)
    except DownloadFailed:
        await status.edit_text(texts.PROBE_FAILED)
        return
    except Exception:  # noqa: BLE001 - probe must never crash the handler
        log.exception("probe failed for %s", url)
        await status.edit_text(texts.PROBE_FAILED)
        return

    if info.get("_type") == "playlist":
        await status.edit_text(texts.PLAYLIST_NOT_SUPPORTED)
        return

    title = str(info.get("title") or "Media")
    duration = info.get("duration")
    options = video_options(info, ctx.settings.max_video_height)
    tracks = audio_tracks(info)
    if not options and not tracks:
        await status.edit_text(texts.PROBE_FAILED)
        return

    pid = uuid.uuid4().hex
    assert message.chat is not None
    ctx.pending[pid] = PendingEntry(
        user_id=user_id,
        url=url,
        title=title,
        duration=duration,
        options=options,
        tracks=tracks,
        chat_id=message.chat.id,
        message_id=status.message_id,
    )
    cap = ctx.settings.max_upload_mb * 1024 * 1024
    audio_size = estimate_audio_size(duration, 192)
    compact_audio = bool(audio_size and audio_size > cap * 0.95)
    await status.edit_text(
        texts.CHOOSE_FORMAT.format(
            title=title[:200], duration=texts.format_duration(duration)
        ),
        reply_markup=media_keyboard(pid, len(tracks), compact_audio=compact_audio),
    )


async def _handle_choice(
    ctx: Context,
    callback: CallbackQuery,
    pid: str,
    entry: PendingEntry,
    action: str,
    value: str,
) -> None:
    message = callback.message
    assert message is not None

    if action == "media" and value == "v":
        if not entry.options:
            await message.edit_text(texts.PROBE_FAILED)
            return
        await message.edit_text(
            f"“{entry.title[:200]}”\n{texts.CHOOSE_RESOLUTION}",
            reply_markup=resolution_keyboard(
                pid,
                entry.options,
                entry.duration,
                max_bytes=ctx.settings.max_upload_mb * 1024 * 1024,
            ),
        )
        return

    if action == "media" and value == "a":
        cap = ctx.settings.max_upload_mb * 1024 * 1024
        estimate = estimate_audio_size(entry.duration, 192)
        if estimate and estimate > cap:
            await callback.answer(
                f"Audio at 192 kbps is ~{human_size(estimate)}, over the "
                f"{ctx.settings.max_upload_mb} MB limit. Pick Audio (small) "
                "instead.",
                show_alert=True,
            )
            return
        if len(entry.tracks) > 1:
            await message.edit_text(
                texts.CHOOSE_TRACK,
                reply_markup=track_keyboard(pid, entry.tracks),
            )
            return
        audio_id = entry.tracks[0].format_id if entry.tracks else "bestaudio/best"
        await _launch(ctx, message, pid, entry, "audio", audio_id, "mp3")
        return

    if action == "media" and value == "as":
        cap = ctx.settings.max_upload_mb * 1024 * 1024
        estimate = estimate_audio_size(entry.duration, 64)
        if estimate and estimate > cap:
            await callback.answer(
                f"Even the compact audio is ~{human_size(estimate)}, over the "
                f"{ctx.settings.max_upload_mb} MB limit. This one needs the "
                "2 GB local Bot API mode.",
                show_alert=True,
            )
            return
        audio_id = entry.tracks[0].format_id if entry.tracks else "bestaudio/best"
        await _launch(
            ctx, message, pid, entry, "audio", audio_id, "mp3", audio_quality="64"
        )
        return

    if action == "resolution":
        try:
            height = int(value)
        except ValueError:
            await callback.answer(texts.EXPIRED, show_alert=True)
            return
        option = next((o for o in entry.options if o.height == height), None)
        if option is None:
            await callback.answer(texts.EXPIRED, show_alert=True)
            return
        cap = ctx.settings.max_upload_mb * 1024 * 1024
        video_size = estimate_size(option, entry.duration) or 0
        audio_size = estimate_audio_size(entry.duration, 128) or 0
        if video_size + audio_size > cap:
            await callback.answer(
                f"That resolution is ~{human_size(video_size + audio_size)}, "
                f"over the {ctx.settings.max_upload_mb} MB limit. Pick a lower "
                "resolution or Audio (small).",
                show_alert=True,
            )
            return
        audio_id = entry.tracks[0].format_id if entry.tracks else "bestaudio"
        await _launch(
            ctx, message, pid, entry, "video", format_selector(option, audio_id), "mp4"
        )
        return

    if action == "track":
        try:
            index = int(value)
            track = entry.tracks[index]
        except (ValueError, IndexError):
            await callback.answer(texts.EXPIRED, show_alert=True)
            return
        await _launch(ctx, message, pid, entry, "audio", track.format_id, "mp3")


async def _launch(
    ctx: Context,
    message: Message,
    pid: str,
    entry: PendingEntry,
    kind: str,
    format_id: str,
    ext: str,
    audio_quality: str = "192",
) -> None:
    job: Job = new_job(
        user_id=entry.user_id,
        url=entry.url,
        kind=kind,
        format_id=format_id,
        ext=ext,
        settings=ctx.settings,
        title=entry.title,
        audio_quality=audio_quality,
    )
    ctx.pending.pop(pid, None)
    try:
        await message.edit_text(
            texts.DOWNLOADING, reply_markup=cancel_keyboard(job.job_id)
        )
    except TelegramBadRequest:
        pass

    watcher = asyncio.create_task(_watch_progress(message, ctx.manager, job.job_id))
    try:
        path = await ctx.manager.start(job)
    except asyncio.CancelledError:
        await _safe_edit(message, texts.CANCELLED)
        return
    except FileTooLarge as exc:
        import uuid

        new_pid = uuid.uuid4().hex
        ctx.pending[new_pid] = entry
        await _safe_edit(
            message,
            texts.TOO_LARGE.format(
                size=human_size(exc.size), limit=exc.limit_mb
            ),
            reply_markup=media_keyboard(
                new_pid, len(entry.tracks), compact_audio=True
            ),
        )
        return
    except DownloadFailed:
        await _safe_edit(message, texts.DOWNLOAD_FAILED)
        return
    except Exception:  # noqa: BLE001 - a failed job must not kill polling
        log.exception("download failed for %s", entry.url)
        await _safe_edit(message, texts.DOWNLOAD_FAILED)
        return
    finally:
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher

    size = path.stat().st_size
    caption = f"{entry.title[:900]}\n{human_size(size)}"
    await _safe_edit(message, texts.UPLOADING)
    try:
        if kind == "audio":
            await message.answer_audio(
                audio=FSInputFile(path),
                title=entry.title[:64],
                caption=caption[:1024],
                reply_markup=delete_keyboard(job.job_id),
            )
        else:
            await message.answer_video(
                video=FSInputFile(path),
                caption=caption[:1024],
                supports_streaming=True,
                reply_markup=delete_keyboard(job.job_id),
            )
    except Exception:  # noqa: BLE001 - report, then clean up the temp file
        log.exception("upload failed for job %s", job.job_id)
        await message.answer(texts.UPLOAD_FAILED)
        await ctx.manager.delete(job.job_id)
        return

    try:
        await message.delete()
    except TelegramBadRequest:
        pass


async def _watch_progress(
    message: Message, manager: DownloadManager, job_id: str
) -> None:
    last = ""
    while manager.is_running(job_id):
        await asyncio.sleep(3)
        info = manager.progress.get(job_id)
        if not info:
            continue
        if info.get("phase") == "processing":
            text = texts.PROCESSING
        elif info.get("total_bytes"):
            done = info.get("downloaded_bytes") or 0
            total = info["total_bytes"]
            percent = f"{100 * done / total:.0f}%" if total else "…"
            text = texts.PROGRESS.format(
                percent=percent, done=human_size(done), total=human_size(total)
            )
        else:
            continue
        if text != last:
            last = text
            try:
                await message.edit_text(
                    text, reply_markup=cancel_keyboard(job_id)
                )
            except TelegramBadRequest:
                pass


async def _safe_edit(
    message: Message, text: str, reply_markup=None
) -> None:
    try:
        await message.edit_text(text, reply_markup=reply_markup)
    except TelegramBadRequest:
        pass
