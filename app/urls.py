"""URL extraction and allow-listing.

The bot must never fetch a user-supplied private/LAN address, even in
``ALLOW_ANY_SITE`` mode. YouTube matching is suffix-based so lookalikes such
as ``youtube.com.evil.com`` are rejected.
"""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

YOUTUBE_BASES = ("youtube.com", "youtu.be", "youtube-nocookie.com")

_URL_RE = re.compile(r"https?://[^\s<>\"]+")
_TRAILING_PUNCTUATION = ".,!?:;)'\"\\]"


def extract_url(text: str | None) -> str | None:
    """Return the first http(s) URL in free text, or None."""
    if not text:
        return None
    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(_TRAILING_PUNCTUATION)
        # An opening parenthesis is never part of the URL with this regex,
        # but a balanced trailing ")" may survive when stripped input ends
        # with e.g. "?t=2)": rstrip above already handles it.
        if url:
            return url
    return None


def _is_public_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host in ("localhost",):
        return False
    if host.endswith((".localhost", ".invalid", ".test", ".example")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True  # DNS name: only literal IPs can be LAN/private here.
    return ip.is_global


def is_allowed_url(url: str, allow_any: bool = False) -> bool:
    """Check scheme, credentials, host safety, and the YouTube allow-list."""
    if not url or not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    if parts.scheme not in ("http", "https"):
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return False
    if parts.username or parts.password or "@" in (parts.netloc or ""):
        return False
    if not _is_public_host(host):
        return False
    if allow_any:
        return True
    return any(host == base or host.endswith("." + base) for base in YOUTUBE_BASES)
