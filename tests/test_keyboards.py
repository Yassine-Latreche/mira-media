from app.formats import AudioTrack, VideoOption
from app.keyboards import (
    cancel_keyboard,
    delete_keyboard,
    media_keyboard,
    parse_callback,
    resolution_keyboard,
    track_keyboard,
)

JOB = "a" * 32

OPTIONS = [
    VideoOption(
        height=1080,
        format_id="299",
        filesize=120_000_000,
        tbr=4500.0,
        vcodec="avc1.64002a",
        needs_audio=True,
    ),
    VideoOption(
        height=720,
        format_id="136",
        filesize=50_000_000,
        tbr=2000.0,
        vcodec="avc1.4d401f",
        needs_audio=True,
    ),
]

TRACKS = [
    AudioTrack(language="en", label="English", format_id="140-0"),
    AudioTrack(language="fr", label="French", format_id="140-1"),
]


def _buttons(markup):
    return [b for row in markup.inline_keyboard for b in row]


def test_all_callback_data_fits_telegram_limit():
    markups = [
        media_keyboard(JOB, track_count=2, compact_audio=True),
        resolution_keyboard(JOB, OPTIONS, duration=240),
        track_keyboard(JOB, TRACKS),
        delete_keyboard(JOB),
        cancel_keyboard(JOB),
    ]
    for markup in markups:
        for button in _buttons(markup):
            assert button.callback_data is not None
            assert len(button.callback_data.encode("utf-8")) <= 64


def test_compact_audio_button_appears_only_when_needed():
    with_compact = media_keyboard(JOB, track_count=1, compact_audio=True)
    without = media_keyboard(JOB, track_count=1, compact_audio=False)

    assert any("small" in b.text for b in _buttons(with_compact))
    assert not any("small" in b.text for b in _buttons(without))


def test_over_cap_resolution_is_marked():
    markup = resolution_keyboard(JOB, OPTIONS, duration=240, max_bytes=90_000_000)
    labels = {b.text for b in _buttons(markup)}

    assert any(label.startswith("1080p") and "⚠️" in label for label in labels)
    assert any(label.startswith("720p") and "⚠️" not in label for label in labels)


def test_labels_are_unique_within_each_keyboard():
    markups = [
        media_keyboard(JOB, track_count=2),
        resolution_keyboard(JOB, OPTIONS, duration=240),
        track_keyboard(JOB, TRACKS),
        delete_keyboard(JOB),
    ]
    for markup in markups:
        labels = [b.text for b in _buttons(markup)]
        assert len(labels) == len(set(labels)), labels


def test_duplicate_track_labels_are_deduped():
    dupes = [
        AudioTrack(language="en", label="Same", format_id="1"),
        AudioTrack(language="fr", label="Same", format_id="2"),
    ]
    labels = [b.text for b in _buttons(track_keyboard(JOB, dupes)) if b.text != "Cancel"]

    assert len(labels) == len(set(labels))
    assert any("(fr)" in label for label in labels)


def test_parse_callback_round_trip():
    assert parse_callback(f"m:{JOB}:a") == ("media", JOB, "a")
    assert parse_callback(f"r:{JOB}:1080") == ("resolution", JOB, "1080")
    assert parse_callback(f"t:{JOB}:1") == ("track", JOB, "1")
    assert parse_callback(f"d:{JOB}") == ("delete", JOB, "")
    assert parse_callback(f"x:{JOB}") == ("cancel", JOB, "")


def test_parse_callback_rejects_garbage():
    assert parse_callback("hello") is None
    assert parse_callback("m:short:a") is None
    assert parse_callback("z:" + JOB + ":a") is None
    assert parse_callback("") is None
    assert parse_callback(None) is None
