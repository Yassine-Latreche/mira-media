"""Catalog helpers over a yt-dlp info dict.

Two jobs: collapse the raw format list into a short per-height video menu
(preferring iPhone-friendly H.264), and group audio-only formats into one
track per language so the user can pick a soundtrack.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class AudioTrack:
    language: str
    label: str
    format_id: str


@dataclass(frozen=True, slots=True)
class VideoOption:
    height: int
    format_id: str
    filesize: int | None
    tbr: float | None
    vcodec: str
    needs_audio: bool


def _is_audio_only(fmt: dict[str, Any]) -> bool:
    vcodec = fmt.get("vcodec")
    acodec = fmt.get("acodec")
    return (vcodec is None or vcodec == "none") and acodec not in (None, "none")


def _codec_rank(vcodec: str | None) -> int:
    """Prefer H.264 so the MP4 plays on iPhone/macOS without transcoding."""
    if not vcodec:
        return 0
    if vcodec.startswith("avc1"):
        return 3
    if vcodec.startswith("mp4v"):
        return 2
    return 1


def _quality(fmt: dict[str, Any]) -> float:
    filesize = fmt.get("filesize") or fmt.get("filesize_approx") or 0
    tbr = fmt.get("tbr") or 0
    return float(filesize) + float(tbr) * 1000.0


def video_options(info: dict[str, Any], max_height: int) -> list[VideoOption]:
    """Collapse raw formats to one option per height, tallest first."""
    best_by_height: dict[int, dict[str, Any]] = {}
    for fmt in info.get("formats", []):
        vcodec = fmt.get("vcodec")
        if vcodec is None or vcodec == "none":
            continue
        height = fmt.get("height")
        if not isinstance(height, int) or height <= 0 or height > max_height:
            continue
        current = best_by_height.get(height)
        candidate_key = (_codec_rank(vcodec), _quality(fmt))
        if current is None:
            best_by_height[height] = fmt
        else:
            existing_key = (
                _codec_rank(current.get("vcodec")),
                _quality(current),
            )
            if candidate_key > existing_key:
                best_by_height[height] = fmt

    options: list[VideoOption] = []
    for height in sorted(best_by_height, reverse=True):
        fmt = best_by_height[height]
        acodec = fmt.get("acodec")
        options.append(
            VideoOption(
                height=height,
                format_id=str(fmt.get("format_id")),
                filesize=fmt.get("filesize") or fmt.get("filesize_approx"),
                tbr=fmt.get("tbr"),
                vcodec=str(fmt.get("vcodec") or ""),
                needs_audio=acodec is None or acodec == "none",
            )
        )
    return options


def audio_tracks(info: dict[str, Any]) -> list[AudioTrack]:
    """Group audio-only formats by language, preferring m4a containers."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for fmt in info.get("formats", []):
        if not _is_audio_only(fmt):
            continue
        language = (fmt.get("language") or "und").strip().lower() or "und"
        groups.setdefault(language, []).append(fmt)

    tracks: list[AudioTrack] = []
    for language in sorted(groups):
        candidates = groups[language]
        chosen = max(
            candidates,
            key=lambda f: (
                1 if (f.get("ext") or "").lower() == "m4a" else 0,
                float(f.get("abr") or f.get("tbr") or 0),
            ),
        )
        label = (chosen.get("format_note") or "").strip()
        if not label:
            label = language if language != "und" else "Default"
        tracks.append(
            AudioTrack(
                language=language,
                label=label,
                format_id=str(chosen.get("format_id")),
            )
        )
    return tracks


def format_selector(option: VideoOption, audio_id: str | None) -> str:
    """Build the yt-dlp format string for a video option."""
    if option.needs_audio and audio_id:
        return f"{option.format_id}+{audio_id}"
    return option.format_id


def estimate_size(option: VideoOption, duration: float | int | None) -> int | None:
    """Estimate the download size in bytes, if any signal is available."""
    if option.filesize:
        return int(option.filesize)
    if option.tbr and duration:
        try:
            seconds = float(duration)
        except (TypeError, ValueError):
            return None
        if seconds <= 0:
            return None
        return int(float(option.tbr) * 1000.0 / 8.0 * seconds)
    return None


def estimate_audio_size(
    duration: float | int | None, kbps: int = 192
) -> int | None:
    """Estimate an MP3 size from duration and bitrate."""
    if not duration:
        return None
    try:
        seconds = float(duration)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return int(seconds * kbps * 1000.0 / 8.0)


def human_size(num_bytes: float | int | None) -> str:
    if num_bytes is None:
        return "unknown size"
    size = float(num_bytes)
    if size < 1024:
        return f"{int(size)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        size /= 1024.0
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
    return f"{size:.1f} TB"
