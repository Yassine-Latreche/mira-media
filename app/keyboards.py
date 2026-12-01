"""Inline keyboards and callback data helpers.

Callback payloads stay well under Telegram's 64-byte limit by referencing
server-side pending entries instead of embedding metadata.
"""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.formats import AudioTrack, VideoOption, estimate_size, human_size

_JOB_ID_LENGTH = 32

_ACTIONS_3 = {"m": "media", "r": "resolution", "t": "track"}
_ACTIONS_2 = {"d": "delete", "x": "cancel"}


def _valid_job(job_id: str) -> bool:
    return len(job_id) == _JOB_ID_LENGTH and all(
        c in "0123456789abcdef" for c in job_id.lower()
    )


def parse_callback(data: str | None) -> tuple[str, str, str] | None:
    """Parse callback data into (action, job_id, value). None if invalid."""
    if not data or not isinstance(data, str):
        return None
    parts = data.split(":")
    if len(parts) == 3:
        code, job_id, value = parts
        if code in _ACTIONS_3 and _valid_job(job_id) and value:
            return (_ACTIONS_3[code], job_id, value)
    elif len(parts) == 2:
        code, job_id = parts
        if code in _ACTIONS_2 and _valid_job(job_id):
            return (_ACTIONS_2[code], job_id, "")
    return None


def media_keyboard(
    job_id: str, track_count: int, compact_audio: bool = False
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🎵 Audio", callback_data=f"m:{job_id}:a")
    builder.button(text="🎬 Video", callback_data=f"m:{job_id}:v")
    if track_count > 1:
        builder.adjust(1, 1)
    else:
        builder.adjust(2)
    if compact_audio:
        builder.row(
            InlineKeyboardButton(
                text="🎵 Audio (small · ~64 kbps)",
                callback_data=f"m:{job_id}:as",
            )
        )
    builder.row(_cancel_button(job_id))
    return builder.as_markup()


def resolution_keyboard(
    job_id: str,
    options: list[VideoOption],
    duration: float | int | None,
    max_bytes: int | None = None,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for option in options:
        size = estimate_size(option, duration)
        label = f"{option.height}p · {human_size(size)}"
        if max_bytes and size and size > max_bytes:
            label += " ⚠️"
        builder.button(
            text=label,
            callback_data=f"r:{job_id}:{option.height}",
        )
    builder.adjust(1)
    builder.row(_cancel_button(job_id))
    return builder.as_markup()


def track_keyboard(job_id: str, tracks: list[AudioTrack]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    seen: set[str] = set()
    for index, track in enumerate(tracks):
        label = track.label
        if label in seen:
            label = f"{label} ({track.language})"
        seen.add(label)
        builder.button(text=f"🎧 {label}", callback_data=f"t:{job_id}:{index}")
    builder.adjust(1)
    builder.row(_cancel_button(job_id))
    return builder.as_markup()


def delete_keyboard(job_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🗑 Delete from server", callback_data=f"d:{job_id}")
    return builder.as_markup()


def cancel_keyboard(job_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_cancel_button(job_id))
    return builder.as_markup()


def _cancel_button(job_id: str):
    from aiogram.types import InlineKeyboardButton

    return InlineKeyboardButton(text="Cancel", callback_data=f"x:{job_id}")
