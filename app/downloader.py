"""yt-dlp download engine.

Pure option-building and file discovery are unit-tested; the threaded
download path is exercised with a stubbed YoutubeDL in tests.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

import yt_dlp

from app.config import Settings, resolve_cookies_file
from app.db import Database


class DownloadFailed(Exception):
    """yt-dlp failed to fetch the media."""


class FileTooLarge(Exception):
    """The finished file exceeds the configured upload cap."""

    def __init__(self, size: int, limit_mb: int) -> None:
        self.size = size
        self.limit_mb = limit_mb
        super().__init__(f"{size} bytes exceeds the {limit_mb} MB limit")


class _Aborted(Exception):
    """Internal: cancellation requested via the progress hook."""


@dataclass(slots=True)
class Job:
    job_id: str
    user_id: int
    url: str
    kind: str  # "audio" or "video"
    format_id: str  # yt-dlp format selector
    ext: str  # preferred output extension: "mp3" or "mp4"
    title: str | None
    dir: Path
    audio_quality: str = "192"


def new_job(
    *,
    user_id: int,
    url: str,
    kind: str,
    format_id: str,
    ext: str,
    settings: Settings,
    title: str | None = None,
    audio_quality: str = "192",
) -> Job:
    job_id = uuid.uuid4().hex
    return Job(
        job_id=job_id,
        user_id=user_id,
        url=url,
        kind=kind,
        format_id=format_id,
        ext=ext,
        title=title,
        dir=settings.data_dir / "jobs" / job_id,
        audio_quality=audio_quality,
    )


def _safe_title(title: str | None, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 _-]+", "", title or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)[:60].strip()
    return cleaned or fallback


def _parse_extractor_args(raw: str) -> dict:
    """Parse 'k=v,k2=v2' or 'name:k=v' into yt-dlp extractor_args."""
    result: dict[str, dict[str, list[str]]] = {}
    for chunk in raw.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        name = "youtube"
        argstr = chunk
        match = re.match(r"^([A-Za-z0-9_-]+):(.*)$", chunk)
        if match and "=" in match.group(2):
            name, argstr = match.group(1), match.group(2)
        parsed: dict[str, list[str]] = {}
        for pair in argstr.split(","):
            key, sep, value = pair.partition("=")
            key, value = key.strip(), value.strip()
            if sep and key and value:
                parsed[key] = [value]
        if parsed:
            result.setdefault(name, {}).update(parsed)
    return result


def extractor_args_for(settings: Settings) -> dict:
    """User extractor args plus the PO token provider, if configured."""
    args = _parse_extractor_args(settings.extractor_args) if settings.extractor_args else {}
    if settings.pot_base_url:
        args.setdefault("youtubepot-bgutilhttp", {})["base_url"] = [
            settings.pot_base_url
        ]
    return args


def build_ydl_opts(
    job: Job, settings: Settings, cookies_file: str | Path | None = None
) -> dict:
    filename = f"{_safe_title(job.title, job.job_id)}.%(ext)s"
    cookies = cookies_file if cookies_file is not None else settings.cookies_file
    opts: dict = {
        "format": job.format_id,
        "outtmpl": str(job.dir / filename),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
        "retries": 3,
    }
    if job.kind == "audio":
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": job.audio_quality,
            },
            {"key": "FFmpegMetadata", "add_metadata": True},
            {"key": "EmbedThumbnail", "already_have_thumbnail": False},
        ]
    else:
        opts["merge_output_format"] = "mp4"
    if cookies:
        opts["cookiefile"] = str(cookies)
    extractor_args = extractor_args_for(settings)
    if extractor_args:
        opts["extractor_args"] = extractor_args
    if settings.ytdlp_proxy:
        opts["proxy"] = settings.ytdlp_proxy
    return opts


_IGNORED_SUFFIXES = {".part", ".ytdl", ".temp", ".tmp"}


def find_output_file(job_dir: str | Path, preferred_ext: str) -> Path | None:
    job_dir = Path(job_dir)
    if not job_dir.is_dir():
        return None
    try:
        files = [
            p
            for p in job_dir.iterdir()
            if p.is_file()
            and p.suffix.lower() not in _IGNORED_SUFFIXES
            and not p.name.startswith(".")
        ]
    except OSError:
        return None
    if not files:
        return None
    wanted = f".{preferred_ext.lower()}"
    pool = [p for p in files if p.suffix.lower() == wanted] or files
    return max(pool, key=lambda p: (p.stat().st_size, p.name))


class DownloadManager:
    def __init__(self, settings: Settings, db: Database) -> None:
        self._settings = settings
        self._db = db
        self._cookies = resolve_cookies_file(settings)
        self._sem = asyncio.Semaphore(settings.max_concurrent_downloads)
        self.progress: dict[str, dict] = {}
        self._cancelled: set[str] = set()
        self._jobs: dict[str, Job] = {}

    def cancel(self, job_id: str) -> bool:
        """Request cancellation. True if the job is currently tracked."""
        known = job_id in self._jobs
        self._cancelled.add(job_id)
        return known

    def is_running(self, job_id: str) -> bool:
        return job_id in self._jobs

    def jobs_for(self, user_id: int) -> list[str]:
        return [jid for jid, job in self._jobs.items() if job.user_id == user_id]

    def _make_hook(self, job_id: str):
        def hook(status: dict) -> None:
            if job_id in self._cancelled:
                raise _Aborted(f"job {job_id} cancelled")
            self.progress[job_id] = {
                "status": status.get("status"),
                "phase": "processing"
                if status.get("status") == "finished"
                else "downloading",
                "downloaded_bytes": status.get("downloaded_bytes"),
                "total_bytes": status.get("total_bytes")
                or status.get("total_bytes_estimate"),
            }

        return hook

    def _run_download(self, opts: dict, url: str) -> None:
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
        except yt_dlp.utils.DownloadError as exc:
            raise DownloadFailed(str(exc)) from exc

    def _probe_sync(self, url: str) -> dict:
        opts: dict = {
            "skip_download": True,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 30,
        }
        if self._cookies:
            opts["cookiefile"] = str(self._cookies)
        extractor_args = extractor_args_for(self._settings)
        if extractor_args:
            opts["extractor_args"] = extractor_args
        if self._settings.ytdlp_proxy:
            opts["proxy"] = self._settings.ytdlp_proxy
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False) or {}
        except yt_dlp.utils.DownloadError as exc:
            raise DownloadFailed(str(exc)) from exc

    async def probe(self, url: str) -> dict:
        return await asyncio.to_thread(self._probe_sync, url)

    async def start(self, job: Job) -> Path:
        self._jobs[job.job_id] = job
        try:
            if job.job_id in self._cancelled:
                raise asyncio.CancelledError(f"job {job.job_id} cancelled")
            job.dir.mkdir(parents=True, exist_ok=True)
            await self._db.add_job(job.job_id, job.user_id, job.url, job.kind)
            opts = build_ydl_opts(job, self._settings, self._cookies)
            opts["progress_hooks"] = [self._make_hook(job.job_id)]
            async with self._sem:
                if job.job_id in self._cancelled:
                    raise asyncio.CancelledError(f"job {job.job_id} cancelled")
                try:
                    await asyncio.to_thread(self._run_download, opts, job.url)
                except _Aborted as exc:
                    await self._db.finish_job(
                        job.job_id, status="error", error="cancelled"
                    )
                    raise asyncio.CancelledError(str(exc)) from exc
            path = find_output_file(job.dir, job.ext)
            if path is None:
                await self._db.finish_job(
                    job.job_id, status="error", error="no_file"
                )
                raise DownloadFailed("download produced no file")
            size = path.stat().st_size
            limit = self._settings.max_upload_mb * 1024 * 1024
            if size > limit:
                path.unlink(missing_ok=True)
                await self._db.finish_job(
                    job.job_id, status="error", error="too_large"
                )
                raise FileTooLarge(size, self._settings.max_upload_mb)
            await self._db.finish_job(
                job.job_id,
                status="done",
                file_path=str(path),
                file_size=size,
            )
            return path
        finally:
            self._jobs.pop(job.job_id, None)
            self.progress.pop(job.job_id, None)
            self._cancelled.discard(job.job_id)

    async def delete(self, job_id: str) -> bool:
        """Cancel if running, remove files and the row. True if found."""
        self._cancelled.add(job_id)
        path = self._settings.data_dir / "jobs" / job_id
        existed = path.exists()
        shutil.rmtree(path, ignore_errors=True)
        row = await self._db.delete_job(job_id)
        self._cancelled.discard(job_id)
        return existed or row
