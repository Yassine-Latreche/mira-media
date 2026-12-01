from pathlib import Path

import pytest

from app.config import Settings, resolve_cookies_file


BASE = {
    "BOT_TOKEN": "123:abc",
    "ACCESS_PASSWORDS": "alpha, beta",
    "ADMIN_IDS": "10, 20",
}


def test_parses_required_values():
    settings = Settings.from_env(BASE)

    assert settings.bot_token == "123:abc"
    assert settings.passwords == ("alpha", "beta")
    assert settings.admin_ids == frozenset({10, 20})
    assert settings.data_dir == Path("/data")
    assert settings.max_upload_mb == 50
    assert settings.max_video_height == 1080
    assert settings.retention_hours == 24
    assert settings.max_concurrent_downloads == 2
    assert settings.allow_any_site is False


def test_local_bot_api_raises_default_upload_cap():
    settings = Settings.from_env(
        {**BASE, "TELEGRAM_API_BASE_URL": "http://telegram-bot-api:8081/bot"}
    )

    assert settings.max_upload_mb == 2000
    assert settings.telegram_api_base_url == "http://telegram-bot-api:8081"


def test_explicit_upload_cap_wins():
    settings = Settings.from_env(
        {
            **BASE,
            "TELEGRAM_API_BASE_URL": "http://local/bot",
            "MAX_UPLOAD_MB": "1500",
        }
    )

    assert settings.max_upload_mb == 1500


def test_missing_password_fails_closed():
    with pytest.raises(ValueError, match="ACCESS_PASSWORDS"):
        Settings.from_env({"BOT_TOKEN": "1:x", "ACCESS_PASSWORDS": " , "})


def test_missing_token_fails():
    with pytest.raises(ValueError, match="BOT_TOKEN"):
        Settings.from_env({"ACCESS_PASSWORDS": "alpha"})


def test_bad_admin_id_fails():
    with pytest.raises(ValueError, match="ADMIN_IDS"):
        Settings.from_env({**BASE, "ADMIN_IDS": "10,nope"})


def test_bad_number_fails():
    with pytest.raises(ValueError, match="MAX_UPLOAD_MB"):
        Settings.from_env({**BASE, "MAX_UPLOAD_MB": "lots"})


def test_no_cookies_by_default(tmp_path):
    settings = Settings.from_env({**BASE, "DATA_DIR": str(tmp_path)})

    assert settings.cookies_b64 is None
    assert resolve_cookies_file(settings) is None


def test_cookies_file_passthrough(tmp_path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    settings = Settings.from_env(
        {**BASE, "DATA_DIR": str(tmp_path), "COOKIES_FILE": str(cookies)}
    )

    assert resolve_cookies_file(settings) == cookies


def test_cookies_b64_is_materialized(tmp_path):
    import base64
    import os
    import stat

    content = b"# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tabc\n"
    settings = Settings.from_env(
        {
            **BASE,
            "DATA_DIR": str(tmp_path / "data"),
            "YOUTUBE_COOKIES_B64": base64.b64encode(content).decode(),
        }
    )

    path = resolve_cookies_file(settings)

    assert path == tmp_path / "data" / "cookies.txt"
    assert path.read_bytes() == content
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_bad_cookies_b64_fails(tmp_path):
    settings = Settings.from_env(
        {**BASE, "DATA_DIR": str(tmp_path), "YOUTUBE_COOKIES_B64": "!!!not-base64!!!"}
    )

    with pytest.raises(ValueError, match="base64"):
        resolve_cookies_file(settings)


def test_paths_and_flags_are_parsed(tmp_path):
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    settings = Settings.from_env(
        {
            **BASE,
            "DATA_DIR": str(tmp_path / "data"),
            "COOKIES_FILE": str(cookies),
            "ALLOW_ANY_SITE": "1",
            "RETENTION_HOURS": "6",
            "MAX_CONCURRENT_DOWNLOADS": "1",
            "MAX_VIDEO_HEIGHT": "720",
        }
    )

    assert settings.data_dir == tmp_path / "data"
    assert settings.cookies_file == cookies
    assert settings.allow_any_site is True
    assert settings.retention_hours == 6
    assert settings.max_concurrent_downloads == 1
    assert settings.max_video_height == 720
