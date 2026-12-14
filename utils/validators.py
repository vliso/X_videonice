from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse


ALLOWED_DOMAINS = {
    "x.com",
    "www.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
}

YOUTUBE_DOMAINS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_tweet_id(url: str) -> str | None:
    """从 X/Twitter 链接的路径中提取数字推文 ID。"""
    if not url:
        return None
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https") or parsed.hostname not in ALLOWED_DOMAINS:
            return None
        match = re.search(r"/status/([0-9]+)(?:/|$)", parsed.path)
        return match.group(1) if match else None
    except ValueError:
        return None


def is_x_video_url(url: str) -> bool:
    return extract_tweet_id(url) is not None


def extract_youtube_id(url: str) -> str | None:
    """从 YouTube 链接（watch / youtu.be / shorts / live / embed）中提取 11 位视频 ID"""
    if not url:
        return None

    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ("http", "https"):
            return None
        host = (parsed.hostname or "").lower()
        if host not in YOUTUBE_DOMAINS:
            return None

        parts = [part for part in parsed.path.split("/") if part]
        first = parts[0].lower() if parts else ""
        if host in ("youtu.be", "www.youtu.be"):
            candidate = parts[0] if parts else ""
        elif first in ("", "watch"):
            candidate = parse_qs(parsed.query).get("v", [""])[0]
        elif first in ("shorts", "live", "embed", "v") and len(parts) >= 2:
            candidate = parts[1]
        else:
            return None
        return candidate if _YOUTUBE_ID_RE.fullmatch(candidate) else None
    except ValueError:
        return None


def is_youtube_url(url: str) -> bool:
    """验证是否为有效的单条 YouTube 视频/Shorts/直播链接"""
    return extract_youtube_id(url) is not None


def detect_platform(url: str) -> str | None:
    """识别链接所属平台：'x' | 'youtube' | None"""
    if is_x_video_url(url):
        return "x"
    if is_youtube_url(url):
        return "youtube"
    return None
