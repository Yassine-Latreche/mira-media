"""SQLite persistence for authorized users and download jobs."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import aiosqlite


@dataclass(slots=True)
class User:
    user_id: int
    username: str | None
    authorized_at: float


class Database:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    async def init(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._path) as conn:
            await conn.execute(
                """CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    authorized_at REAL NOT NULL
                )"""
            )
            await conn.execute(
                """CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    url TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    file_path TEXT,
                    file_size INTEGER,
                    error TEXT,
                    created_at REAL NOT NULL,
                    finished_at REAL
                )"""
            )
            await conn.commit()

    async def authorize(
        self, user_id: int, username: str | None = None
    ) -> User:
        now = time.time()
        async with aiosqlite.connect(self._path) as conn:
            await conn.execute(
                """INSERT INTO users (user_id, username, authorized_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE
                   SET username = excluded.username,
                       authorized_at = excluded.authorized_at""",
                (user_id, username, now),
            )
            await conn.commit()
        return User(user_id=user_id, username=username, authorized_at=now)

    async def is_authorized(self, user_id: int) -> bool:
        async with aiosqlite.connect(self._path) as conn:
            async with conn.execute(
                "SELECT 1 FROM users WHERE user_id = ?", (user_id,)
            ) as cursor:
                return await cursor.fetchone() is not None

    async def list_users(self) -> list[User]:
        async with aiosqlite.connect(self._path) as conn:
            conn.row_factory = aiosqlite.Row
            async with conn.execute(
                "SELECT user_id, username, authorized_at FROM users ORDER BY user_id"
            ) as cursor:
                rows = await cursor.fetchall()
        return [
            User(
                user_id=row["user_id"],
                username=row["username"],
                authorized_at=row["authorized_at"],
            )
            for row in rows
        ]

    async def revoke(self, user_id: int) -> bool:
        async with aiosqlite.connect(self._path) as conn:
            cursor = await conn.execute(
                "DELETE FROM users WHERE user_id = ?", (user_id,)
            )
            await conn.commit()
            return cursor.rowcount > 0

    async def add_job(
        self,
        job_id: str,
        user_id: int,
        url: str,
        kind: str,
        status: str = "pending",
        created_at: float | None = None,
    ) -> None:
        async with aiosqlite.connect(self._path) as conn:
            await conn.execute(
                """INSERT INTO jobs
                   (job_id, user_id, url, kind, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    job_id,
                    user_id,
                    url,
                    kind,
                    status,
                    created_at if created_at is not None else time.time(),
                ),
            )
            await conn.commit()

    async def get_job(self, job_id: str) -> dict | None:
        async with aiosqlite.connect(self._path) as conn:
            conn.row_factory = aiosqlite.Row
            async with conn.execute(
                "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return dict(row) if row is not None else None

    async def finish_job(
        self,
        job_id: str,
        *,
        status: str = "done",
        file_path: str | None = None,
        file_size: int | None = None,
        error: str | None = None,
    ) -> None:
        async with aiosqlite.connect(self._path) as conn:
            await conn.execute(
                """UPDATE jobs SET status = ?, file_path = ?,
                   file_size = ?, error = ?, finished_at = ?
                   WHERE job_id = ?""",
                (status, file_path, file_size, error, time.time(), job_id),
            )
            await conn.commit()

    async def jobs_older_than(self, cutoff: float) -> list[dict]:
        async with aiosqlite.connect(self._path) as conn:
            conn.row_factory = aiosqlite.Row
            async with conn.execute(
                "SELECT * FROM jobs WHERE created_at < ? ORDER BY created_at",
                (cutoff,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def all_job_ids(self) -> set[str]:
        async with aiosqlite.connect(self._path) as conn:
            async with conn.execute("SELECT job_id FROM jobs") as cursor:
                rows = await cursor.fetchall()
        return {row[0] for row in rows}

    async def delete_job(self, job_id: str) -> bool:
        async with aiosqlite.connect(self._path) as conn:
            cursor = await conn.execute(
                "DELETE FROM jobs WHERE job_id = ?", (job_id,)
            )
            await conn.commit()
            return cursor.rowcount > 0
