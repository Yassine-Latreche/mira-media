import os

import pytest

from app.cleanup import cleanup_jobs
from app.db import Database


@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "mira.db")
    await database.init()
    return database


def _job_dir(data_dir, job_id):
    path = data_dir / "jobs" / job_id
    path.mkdir(parents=True, exist_ok=True)
    (path / "file.mp4").write_bytes(b"x" * 16)
    return path


async def test_removes_old_jobs_and_keeps_fresh(db, tmp_path):
    data_dir = tmp_path / "data"
    _job_dir(data_dir, "old")
    _job_dir(data_dir, "fresh")
    await db.add_job("old", user_id=1, url="u", kind="video", created_at=1000.0)
    await db.add_job("fresh", user_id=1, url="u", kind="video", created_at=9000.0)

    removed = await cleanup_jobs(
        db, data_dir, retention_hours=1, now=1000.0 + 7200
    )

    assert removed == 1
    assert not (data_dir / "jobs" / "old").exists()
    assert (data_dir / "jobs" / "fresh").exists()
    assert await db.get_job("old") is None
    assert await db.get_job("fresh") is not None


async def test_removes_orphan_dirs_but_keeps_fresh_ones(db, tmp_path):
    data_dir = tmp_path / "data"
    orphan = _job_dir(data_dir, "orphan")
    fresh_orphan = _job_dir(data_dir, "fresh-orphan")

    old_mtime = 1000.0
    os.utime(orphan / "file.mp4", (old_mtime, old_mtime))
    os.utime(orphan, (old_mtime, old_mtime))

    removed = await cleanup_jobs(db, data_dir, retention_hours=1, now=10000.0)

    assert removed == 1
    assert not orphan.exists()
    assert fresh_orphan.exists()


async def test_tolerates_missing_job_directory(db, tmp_path):
    data_dir = tmp_path / "data"
    await db.add_job("ghost", user_id=1, url="u", kind="audio", created_at=1000.0)

    removed = await cleanup_jobs(db, data_dir, retention_hours=1, now=10000.0)

    assert removed == 1
    assert await db.get_job("ghost") is None
