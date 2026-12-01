"""Retention cleanup for job files and rows.

Removes finished bookkeeping for jobs older than the retention window and
sweeps orphan directories that have no database row (e.g. after a crash).
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from app.db import Database


def _remove_tree(path: Path) -> bool:
    try:
        shutil.rmtree(path, ignore_errors=True)
    except OSError:
        return False
    return not path.exists()


async def cleanup_jobs(
    db: Database,
    data_dir: str | Path,
    retention_hours: int | float,
    now: float | None = None,
) -> int:
    now = time.time() if now is None else now
    cutoff = now - float(retention_hours) * 3600.0
    data_dir = Path(data_dir)
    removed = 0

    for job in await db.jobs_older_than(cutoff):
        _remove_tree(data_dir / "jobs" / job["job_id"])
        await db.delete_job(job["job_id"])
        removed += 1

    jobs_dir = data_dir / "jobs"
    if jobs_dir.is_dir():
        known = await db.all_job_ids()
        for child in jobs_dir.iterdir():
            if not child.is_dir() or child.name in known:
                continue
            try:
                mtime = child.stat().st_mtime
            except OSError:
                continue
            if mtime < cutoff and _remove_tree(child):
                removed += 1

    return removed
