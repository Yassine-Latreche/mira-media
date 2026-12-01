from app.formats import (
    audio_tracks,
    estimate_size,
    format_selector,
    human_size,
    video_options,
)


INFO = {
    "id": "abc123",
    "title": "Test video",
    "duration": 240,
    "formats": [
        {
            "format_id": "140-0",
            "acodec": "mp4a.40.2",
            "vcodec": "none",
            "language": "en",
            "format_note": "English",
            "ext": "m4a",
            "abr": 129,
            "filesize": 4_000_000,
        },
        {
            "format_id": "140-1",
            "acodec": "mp4a.40.2",
            "vcodec": "none",
            "language": "fr",
            "format_note": "French",
            "ext": "m4a",
            "abr": 129,
            "filesize": 4_100_000,
        },
        {
            "format_id": "251",
            "acodec": "opus",
            "vcodec": "none",
            "language": "en",
            "ext": "webm",
            "abr": 160,
            "filesize": 5_000_000,
        },
        {
            "format_id": "137",
            "vcodec": "avc1.640028",
            "acodec": "none",
            "height": 1080,
            "ext": "mp4",
            "filesize": 100_000_000,
            "tbr": 3000,
        },
        {
            "format_id": "248",
            "vcodec": "vp9",
            "acodec": "none",
            "height": 1080,
            "ext": "webm",
            "filesize": 90_000_000,
            "tbr": 2800,
        },
        {
            "format_id": "299",
            "vcodec": "avc1.64002a",
            "acodec": "none",
            "height": 1080,
            "ext": "mp4",
            "filesize": 120_000_000,
            "tbr": 4500,
        },
        {
            "format_id": "136",
            "vcodec": "avc1.4d401f",
            "acodec": "none",
            "height": 720,
            "ext": "mp4",
            "filesize": 50_000_000,
        },
        {
            "format_id": "18",
            "vcodec": "avc1.42001E",
            "acodec": "mp4a.40.2",
            "height": 360,
            "ext": "mp4",
            "filesize": 10_000_000,
        },
    ],
}


def test_video_options_collapse_heights_and_prefer_h264():
    options = video_options(INFO, max_height=1080)

    assert [option.height for option in options] == [1080, 720, 360]
    best_1080 = options[0]
    assert best_1080.format_id == "299"
    assert best_1080.vcodec.startswith("avc1")
    assert best_1080.needs_audio is True


def test_video_options_respect_max_height():
    options = video_options(INFO, max_height=720)

    assert [option.height for option in options] == [720, 360]


def test_progressive_format_does_not_need_separate_audio():
    option = next(o for o in video_options(INFO, 1080) if o.height == 360)

    assert option.needs_audio is False
    assert format_selector(option, "140-0") == "18"


def test_format_selector_muxes_video_and_chosen_audio():
    option = next(o for o in video_options(INFO, 1080) if o.height == 1080)

    assert format_selector(option, "140-1") == "299+140-1"


def test_audio_tracks_are_grouped_by_language_and_prefer_m4a():
    tracks = audio_tracks(INFO)

    assert [track.language for track in tracks] == ["en", "fr"]
    assert [track.label for track in tracks] == ["English", "French"]
    assert [track.format_id for track in tracks] == ["140-0", "140-1"]


def test_single_language_audio_is_one_track():
    info = {
        "formats": [
            {"format_id": "140", "acodec": "mp4a", "vcodec": "none", "ext": "m4a"},
            {"format_id": "251", "acodec": "opus", "vcodec": "none", "ext": "webm"},
        ]
    }

    tracks = audio_tracks(info)

    assert len(tracks) == 1
    assert tracks[0].format_id == "140"
    assert tracks[0].label == "Default"


def test_progressive_only_has_no_audio_track_list():
    info = {
        "formats": [
            {"format_id": "18", "acodec": "mp4a", "vcodec": "avc1", "height": 360}
        ]
    }

    assert audio_tracks(info) == []


def test_estimate_size_uses_filesize_then_bitrate():
    option = next(o for o in video_options(INFO, 1080) if o.height == 720)
    assert estimate_size(option, 240) == 50_000_000

    option_no_size = type(option)(
        height=720, format_id="136", filesize=None, tbr=3000, vcodec="avc1",
        needs_audio=False,
    )
    assert estimate_size(option_no_size, 240) == 90_000_000
    assert estimate_size(option_no_size, 0) is None


def test_human_size():
    assert human_size(999) == "999 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(1_048_576) == "1.0 MB"
    assert human_size(1_610_612_736) == "1.5 GB"


def test_estimate_audio_size():
    from app.formats import estimate_audio_size

    assert estimate_audio_size(6180, 192) == 148_320_000
    assert estimate_audio_size(6180, 64) == 49_440_000
    assert estimate_audio_size(None) is None
    assert estimate_audio_size(0) is None
