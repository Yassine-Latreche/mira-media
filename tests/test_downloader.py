import asyncio
from pathlib import Path

import pytest
import yt_dlp

from app.config import Settings
from app.db import Database
from app.downloader import (
    DownloadManager,
    FileTooLarge,
    build_ydl_opts,
    find_output_file,
    new_job,
)

BASE_ENV = {"BOT_TOKEN": "1:x", "ACCESS_PASSWORDS": "pw"}


def _settings(tmp_path, **overrides):
    env = {**BASE_ENV, "DATA_DIR": str(tmp_path / "data"), **overrides}
    return Settings.from_env(env)


def _job(tmp_path, **overrides):
    kwargs = {
        "user_id": 5,
        "url": "https://youtu.be/x",
        "kind": "video",
        "format_id": "299+140-0",
        "ext": "mp4",
        "title": "My Video: test?",
        "audio_quality": "192",
    }
    kwargs.update(overrides)
    return new_job(settings=_settings(tmp_path), **kwargs)


class FakeYDL:
    instances: list = []
    write_size: int = 1024

    def __init__(self, params):
        self.params = params
        FakeYDL.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def download(self, urls):
        outtmpl = self.params["outtmpl"]
        pps = self.params.get("postprocessors", [])
        ext = (
            "mp3"
            if any(pp.get("key") == "FFmpegExtractAudio" for pp in pps)
            else "mp4"
        )
        path = Path(outtmpl.replace("%(ext)s", ext))
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as handle:
            handle.truncate(FakeYDL.write_size)
        for hook in self.params.get("progress_hooks", []):
            hook({"status": "finished", "filename": str(path)})


@pytest.fixture
def fake_ydl(monkeypatch):
    FakeYDL.instances = []
    FakeYDL.write_size = 1024
    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    return FakeYDL


@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "mira.db")
    await database.init()
    return database


def test_outtmpl_is_safe_and_concrete(tmp_path):
    job = _job(tmp_path)
    opts = build_ydl_opts(job, _settings(tmp_path))

    outtmpl = opts["outtmpl"]
    assert "%(title)s" not in outtmpl
    assert outtmpl.endswith(".%(ext)s")
    name = Path(outtmpl).name
    assert ":" not in name and "?" not in name
    assert "My Video test" in name


def test_audio_opts_extract_mp3(tmp_path):
    job = _job(tmp_path, kind="audio", format_id="140-0", ext="mp3")
    opts = build_ydl_opts(job, _settings(tmp_path))

    assert opts["format"] == "140-0"
    keys = [pp["key"] for pp in opts["postprocessors"]]
    assert "FFmpegExtractAudio" in keys
    extract = next(
        pp for pp in opts["postprocessors"] if pp["key"] == "FFmpegExtractAudio"
    )
    assert extract["preferredcodec"] == "mp3"
    assert extract["preferredquality"] == "192"
    assert "FFmpegMetadata" in keys
    assert "merge_output_format" not in opts


def test_compact_audio_uses_64kbps(tmp_path):
    job = _job(
        tmp_path, kind="audio", format_id="140-0", ext="mp3", audio_quality="64"
    )
    opts = build_ydl_opts(job, _settings(tmp_path))

    extract = next(
        pp for pp in opts["postprocessors"] if pp["key"] == "FFmpegExtractAudio"
    )
    assert extract["preferredquality"] == "64"


def test_video_opts_merge_mp4(tmp_path):
    job = _job(tmp_path)
    opts = build_ydl_opts(job, _settings(tmp_path))

    assert opts["format"] == "299+140-0"
    assert opts["merge_output_format"] == "mp4"


def test_network_opts(tmp_path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    settings = _settings(
        tmp_path,
        COOKIES_FILE=str(cookies),
        YTDLP_EXTRACTOR_ARGS="player_client=android",
    )
    opts = build_ydl_opts(_job(tmp_path), settings)

    assert opts["cookiefile"] == str(cookies)
    assert opts["extractor_args"] == {"youtube": {"player_client": ["android"]}}

    settings2 = _settings(
        tmp_path, YTDLP_EXTRACTOR_ARGS="youtube:player_client=android"
    )
    assert build_ydl_opts(_job(tmp_path), settings2)["extractor_args"] == {
        "youtube": {"player_client": ["android"]}
    }


def test_extractor_args_support_hyphenated_namespaces(tmp_path):
    settings = _settings(
        tmp_path,
        YTDLP_EXTRACTOR_ARGS="youtubepot-bgutilhttp:base_url=http://pot:4416",
    )

    assert build_ydl_opts(_job(tmp_path), settings)["extractor_args"] == {
        "youtubepot-bgutilhttp": {"base_url": ["http://pot:4416"]}
    }


def test_pot_base_url_is_merged_with_player_args(tmp_path):
    settings = _settings(
        tmp_path,
        POT_BASE_URL="http://pot:4416/",
        YTDLP_EXTRACTOR_ARGS="player_client=android",
    )

    assert build_ydl_opts(_job(tmp_path), settings)["extractor_args"] == {
        "youtube": {"player_client": ["android"]},
        "youtubepot-bgutilhttp": {"base_url": ["http://pot:4416"]},
    }


def test_proxy_is_passed_to_ytdlp(tmp_path):
    settings = _settings(tmp_path, YTDLP_PROXY="socks5h://warp:1081")

    assert build_ydl_opts(_job(tmp_path), settings)["proxy"] == (
        "socks5h://warp:1081"
    )

    settings2 = _settings(tmp_path)
    assert "proxy" not in build_ydl_opts(_job(tmp_path), settings2)


def test_common_opts(tmp_path):
    opts = build_ydl_opts(_job(tmp_path), _settings(tmp_path))

    assert opts["noplaylist"] is True
    assert opts["socket_timeout"] == 30
    assert "cookiefile" not in opts
    assert "extractor_args" not in opts


def test_explicit_cookies_override_wins(tmp_path):
    override = tmp_path / "override.txt"
    override.write_text("# cookies\n")
    settings = _settings(tmp_path, COOKIES_FILE=str(tmp_path / "other.txt"))

    opts = build_ydl_opts(_job(tmp_path), settings, override)

    assert opts["cookiefile"] == str(override)


def test_find_output_file_prefers_ext(tmp_path):
    target = tmp_path / "job"
    target.mkdir()
    (target / "a.part").write_bytes(b"x" * 10)
    (target / "b.webm").write_bytes(b"x" * 10)
    (target / "c.mp4").write_bytes(b"x" * 20)

    assert find_output_file(target, "mp4").name == "c.mp4"
    assert find_output_file(target, "webm").name == "b.webm"


def test_find_output_file_returns_none(tmp_path):
    target = tmp_path / "empty"
    target.mkdir()
    (target / "a.part").write_bytes(b"x")

    assert find_output_file(target, "mp4") is None
    assert find_output_file(tmp_path / "missing", "mp4") is None


async def test_cancel_unknown_job(tmp_path, db):
    manager = DownloadManager(_settings(tmp_path), db)

    assert manager.cancel("nope") is False


async def test_precancelled_start_raises_without_downloading(
    tmp_path, db, fake_ydl
):
    manager = DownloadManager(_settings(tmp_path), db)
    job = _job(tmp_path)

    assert manager.cancel(job.job_id) is False
    with pytest.raises(asyncio.CancelledError):
        await manager.start(job)

    assert fake_ydl.instances == []
    assert await db.get_job(job.job_id) is None


async def test_successful_download(tmp_path, db, fake_ydl):
    manager = DownloadManager(_settings(tmp_path), db)
    job = _job(tmp_path)

    path = await manager.start(job)

    assert path.exists() and path.suffix == ".mp4"
    row = await db.get_job(job.job_id)
    assert row["status"] == "done"
    assert row["file_size"] == 1024
    assert job.job_id not in manager.progress


async def test_audio_download_produces_mp3(tmp_path, db, fake_ydl):
    manager = DownloadManager(_settings(tmp_path), db)
    job = _job(tmp_path, kind="audio", format_id="140-0", ext="mp3")

    path = await manager.start(job)

    assert path.suffix == ".mp3"


async def test_oversized_file_is_removed(tmp_path, db, fake_ydl):
    fake_ydl.write_size = 2 * 1024 * 1024
    manager = DownloadManager(_settings(tmp_path, MAX_UPLOAD_MB="1"), db)
    job = _job(tmp_path)

    with pytest.raises(FileTooLarge) as excinfo:
        await manager.start(job)

    assert excinfo.value.size == 2 * 1024 * 1024
    assert excinfo.value.limit_mb == 1
    assert list(job.dir.iterdir()) == []
    row = await db.get_job(job.job_id)
    assert row["status"] == "error"
    assert row["error"] == "too_large"


async def test_jobs_for_and_is_running(tmp_path, db, fake_ydl, monkeypatch):
    import threading

    started = threading.Event()
    proceed = threading.Event()

    class SlowYDL(FakeYDL):
        def download(self, urls):
            started.set()
            assert proceed.wait(10)
            super().download(urls)

    monkeypatch.setattr(yt_dlp, "YoutubeDL", SlowYDL)
    manager = DownloadManager(_settings(tmp_path), db)
    job = _job(tmp_path)

    task = asyncio.create_task(manager.start(job))
    assert await asyncio.to_thread(started.wait, 5)

    assert manager.is_running(job.job_id) is True
    assert manager.jobs_for(5) == [job.job_id]
    assert manager.jobs_for(6) == []

    proceed.set()
    await task
    assert manager.is_running(job.job_id) is False


async def test_delete_job(tmp_path, db):
    manager = DownloadManager(_settings(tmp_path), db)
    job = _job(tmp_path)
    job.dir.mkdir(parents=True)
    (job.dir / "f.mp4").write_bytes(b"x")
    await db.add_job(job.job_id, job.user_id, job.url, job.kind)

    assert await manager.delete(job.job_id) is True
    assert not job.dir.exists()
    assert await db.get_job(job.job_id) is None
    assert await manager.delete(job.job_id) is False
