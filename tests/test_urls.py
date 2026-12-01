import pytest

from app.urls import extract_url, is_allowed_url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abc123",
        "https://youtube.com/watch?v=abc123",
        "https://m.youtube.com/watch?v=abc123",
        "https://music.youtube.com/watch?v=abc123",
        "https://youtu.be/abc123?t=30",
        "https://www.youtube.com/shorts/abc123",
        "https://youtube-nocookie.com/embed/abc123",
        "http://youtube.com/watch?v=abc123",
    ],
)
def test_youtube_urls_are_allowed(url):
    assert is_allowed_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://youtube.com.evil.com/watch?v=x",
        "https://evil-youtube.com/watch?v=x",
        "https://localhost/watch?v=x",
        "http://127.0.0.1/watch?v=x",
        "http://169.254.169.254/latest/meta-data/",
        "https://user:pass@youtube.com/watch?v=x",
        "not a url",
    ],
)
def test_dangerous_or_lookalike_urls_are_rejected(url):
    assert is_allowed_url(url) is False


def test_allow_any_site_still_blocks_private_targets():
    assert is_allowed_url("https://vimeo.com/123", allow_any=True) is True
    assert is_allowed_url("http://10.0.0.5/", allow_any=True) is False
    assert is_allowed_url("http://192.168.1.2/", allow_any=True) is False
    assert is_allowed_url("http://localhost:8080/", allow_any=True) is False


def test_extract_url_strips_punctuation_and_takes_first():
    text = "watch this (https://youtu.be/abc123?t=2). thanks"
    assert extract_url(text) == "https://youtu.be/abc123?t=2"

    assert extract_url("one https://youtu.be/one two https://youtu.be/two") == (
        "https://youtu.be/one"
    )


def test_extract_url_returns_none_without_url():
    assert extract_url("hello there") is None
    assert extract_url("") is None
