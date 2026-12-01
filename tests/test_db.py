import pytest

from app.db import Database


@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "mira.db")
    await database.init()
    return database


async def test_authorize_and_check(db):
    assert await db.is_authorized(1) is False

    await db.authorize(1, username="alice")

    assert await db.is_authorized(1) is True
    assert await db.is_authorized(2) is False


async def test_authorize_is_idempotent_and_updates_name(db):
    await db.authorize(1, username="alice")
    await db.authorize(1, username="alice2")

    users = await db.list_users()

    assert [u.user_id for u in users] == [1]
    assert users[0].username == "alice2"


async def test_list_and_revoke_users(db):
    await db.authorize(1, username="alice")
    await db.authorize(2, username=None)

    users = await db.list_users()
    assert sorted(u.user_id for u in users) == [1, 2]

    assert await db.revoke(1) is True
    assert await db.revoke(1) is False
    assert await db.is_authorized(1) is False
    assert await db.is_authorized(2) is True


async def test_job_lifecycle(db):
    assert await db.get_job("nope") is None

    await db.add_job("j1", user_id=9, url="https://youtu.be/x", kind="video")
    job = await db.get_job("j1")

    assert job is not None
    assert job["status"] == "pending"
    assert job["url"] == "https://youtu.be/x"

    await db.finish_job("j1", status="done", file_size=123)
    job = await db.get_job("j1")

    assert job["status"] == "done"
    assert job["file_size"] == 123
    assert job["finished_at"] is not None


async def test_jobs_older_than(db):
    await db.add_job("old", user_id=1, url="u", kind="audio", created_at=1000.0)
    await db.add_job("new", user_id=1, url="u", kind="audio", created_at=5000.0)

    old = await db.jobs_older_than(2000.0)

    assert [j["job_id"] for j in old] == ["old"]

    assert await db.delete_job("old") is True
    assert await db.delete_job("old") is False
    assert await db.get_job("old") is None
