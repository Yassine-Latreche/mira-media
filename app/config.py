"""Environment-backed settings.

Everything the bot needs is read once at startup. Missing or malformed values
fail loudly instead of producing a half-configured bot.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


def _required(env: Mapping[str, str], key: str) -> str:
    value = env.get(key, "").strip()
    if not value:
        raise ValueError(f"{key} is required")
    return value


def _int(env: Mapping[str, str], key: str, default: int | None = None) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        if default is None:
            raise ValueError(f"{key} is required")
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be an integer, got {raw!r}") from exc
    if value <= 0:
        raise ValueError(f"{key} must be positive")
    return value


def _bool(env: Mapping[str, str], key: str, default: bool = False) -> bool:
    raw = env.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _csv(env: Mapping[str, str], key: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in env.get(key, "").split(",") if part.strip())


def _ids(env: Mapping[str, str], key: str) -> frozenset[int]:
    ids: set[int] = set()
    for raw in _csv(env, key):
        try:
            ids.add(int(raw))
        except ValueError as exc:
            raise ValueError(f"{key} must contain numeric Telegram user IDs") from exc
    return frozenset(ids)


def _api_base(env: Mapping[str, str]) -> str | None:
    raw = env.get("TELEGRAM_API_BASE_URL", "").strip()
    if not raw:
        return None
    raw = raw.rstrip("/")
    if raw.endswith("/bot"):
        raw = raw[: -len("/bot")]
    return raw


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    passwords: tuple[str, ...]
    admin_ids: frozenset[int]
    allowed_user_ids: frozenset[int]
    data_dir: Path
    max_upload_mb: int
    max_video_height: int
    retention_hours: int
    max_concurrent_downloads: int
    allow_any_site: bool
    cookies_file: Path | None
    cookies_b64: str | None
    pot_base_url: str | None
    telegram_api_base_url: str | None
    extractor_args: str | None
    ytdlp_proxy: str | None
    selftest_url: str | None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        passwords = _csv(env, "ACCESS_PASSWORDS")
        if not passwords:
            raise ValueError("ACCESS_PASSWORDS must contain at least one password")

        api_base = _api_base(env)
        default_upload = 2000 if api_base else 50

        cookies_raw = env.get("COOKIES_FILE", "").strip()

        return cls(
            bot_token=_required(env, "BOT_TOKEN"),
            passwords=passwords,
            admin_ids=_ids(env, "ADMIN_IDS"),
            allowed_user_ids=_ids(env, "ALLOWED_USER_IDS"),
            data_dir=Path(env.get("DATA_DIR", "/data").strip() or "/data"),
            max_upload_mb=_int(env, "MAX_UPLOAD_MB", default_upload),
            max_video_height=_int(env, "MAX_VIDEO_HEIGHT", 1080),
            retention_hours=_int(env, "RETENTION_HOURS", 24),
            max_concurrent_downloads=_int(env, "MAX_CONCURRENT_DOWNLOADS", 2),
            allow_any_site=_bool(env, "ALLOW_ANY_SITE"),
            cookies_file=Path(cookies_raw) if cookies_raw else None,
            cookies_b64=env.get("YOUTUBE_COOKIES_B64", "").strip() or None,
            telegram_api_base_url=api_base,
            extractor_args=env.get("YTDLP_EXTRACTOR_ARGS", "").strip() or None,
            pot_base_url=env.get("POT_BASE_URL", "").strip().rstrip("/") or None,
            ytdlp_proxy=env.get("YTDLP_PROXY", "").strip() or None,
            selftest_url=env.get("SELFTEST_URL", "").strip() or None,
        )

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids


def resolve_cookies_file(settings: Settings) -> Path | None:
    """Materialize base64 cookies (Coolify env) into a 0600 file.

    Returns the cookies file to use, or None when no cookies are configured.
    """
    import base64
    import binascii
    import os

    if not settings.cookies_b64:
        return settings.cookies_file
    try:
        raw = base64.b64decode(settings.cookies_b64.strip())
    except (ValueError, binascii.Error) as exc:
        raise ValueError("YOUTUBE_COOKIES_B64 is not valid base64") from exc
    path = settings.data_dir / "cookies.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    os.chmod(path, 0o600)
    return path
