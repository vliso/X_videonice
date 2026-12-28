from __future__ import annotations

import asyncio
import logging
import os
from contextlib import AsyncExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import aiohttp
import yt_dlp

from config import Config
from utils.validators import extract_tweet_id, is_x_video_url


logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    """视频信息"""
    url: str
    title: str
    duration: float
    width: int
    height: int


class LinkHandler:
    """解析 X 推文，供 HTTP API、Bot 和命令行共用。"""

    def __init__(self, config: Config | None = None):
        self.config = config or Config()

    @contextmanager
    def _youtube_dl(self, url: str, **options):
        """让解析和下载使用相同的代理配置与临时文件生命周期。"""
        options.update(quiet=True, no_warnings=True)
        proxy = self.config.resolve_proxy(url)
        if proxy:
            options["proxy"] = proxy
        cookie_file = self.config.get_twitter_cookie_file()
        try:
            if cookie_file:
                options["cookiefile"] = cookie_file
            with yt_dlp.YoutubeDL(options) as ydl:
                yield ydl
        finally:
            if cookie_file:
                try:
                    os.remove(cookie_file)
                except OSError:
                    pass

    async def _extract_info(self, url: str, *, flat: bool = False) -> dict | None:
        def extract():
            with self._youtube_dl(url, extract_flat=flat, ignoreerrors=True) as ydl:
                return ydl.extract_info(url, download=False)

        try:
            return await asyncio.to_thread(extract)
        except Exception:
            logger.warning("yt-dlp 解析 X 视频失败", exc_info=True)
            return None

    async def download_video(self, url: str, output: Path, *, index: int | None = None) -> Path | None:
        """下载到指定文件名，按实际容器后缀返回路径。index 从 0 开始。"""
        options = {
            "outtmpl": f"{output.with_suffix('')}.%(ext)s",
            "format": "best[ext=mp4]/bestvideo+bestaudio/best",
            "merge_output_format": "mp4",
            "concurrent_fragment_downloads": 8,
            "overwrites": True,
        }
        if index is not None:
            options["playlist_items"] = str(index + 1)
        ffmpeg = self.config.resolve_ffmpeg_location()
        if ffmpeg:
            options["ffmpeg_location"] = ffmpeg

        def download():
            with self._youtube_dl(url, **options) as ydl:
                return ydl.download([url])

        if await asyncio.to_thread(download):
            return None
        for ext in (".mp4", ".webm", ".mkv"):
            path = output.with_suffix(ext)
            if path.is_file():
                return path
        return None

    @staticmethod
    def select_best_video_format(formats: list[dict]) -> dict | None:
        """优先选择最高画质的直链渐进式 MP4，其次选择最高画质视频流"""
        if not formats:
            return None

        def _score(f: dict) -> tuple[int, float]:
            return (int(f.get("height") or 0), float(f.get("tbr") or 0))

        direct_mp4s = [
            f for f in formats
            if f.get("url")
            and f.get("protocol") in ("https", "http")
            and f.get("ext") == "mp4"
            and f.get("vcodec") != "none"
            and f.get("acodec") != "none"
        ]
        if direct_mp4s:
            return max(direct_mp4s, key=_score)

        video_formats = [
            f for f in formats
            if f.get("url")
            and f.get("vcodec") != "none"
            and ((f.get("height") or 0) > 0 or f.get("vcodec"))
        ]
        if video_formats:
            return max(video_formats, key=_score)

        return None

    async def parse_x_video(self, url: str) -> VideoInfo | None:
        """解析 X 视频链接，返回视频信息"""
        if not is_x_video_url(url):
            return None

        info = await self._extract_info(url, flat=True)
        return self._video_info(info) if info else None

    def _video_info(self, info: dict) -> VideoInfo | None:
        best = self.select_best_video_format(info.get("formats") or []) or {}
        video_url = best.get("url") or info.get("url")
        if not video_url:
            return None
        return VideoInfo(
            url=video_url,
            title=info.get("title") or "Unknown",
            duration=float(info.get("duration") or 0),
            width=int(best.get("width") or info.get("width") or 0),
            height=int(best.get("height") or info.get("height") or 0),
        )

    @staticmethod
    def _infer_photo_ext(photo_url: str) -> str:
        """根据 Twitter 图片 URL 推断真实格式（png/webp/jpg）"""
        parsed = urlparse(photo_url)
        fmt = (parse_qs(parsed.query).get("format") or [""])[0].lower()
        if fmt in ("png", "webp", "jpg", "jpeg"):
            return "jpg" if fmt == "jpeg" else fmt
        suffix = Path(parsed.path).suffix.lstrip(".").lower()
        if suffix in ("png", "webp", "jpg", "jpeg"):
            return "jpg" if suffix == "jpeg" else suffix
        return "jpg"

    async def extract_full_tweet(self, url: str, session: aiohttp.ClientSession | None = None) -> dict:
        """全量解析推文：原格式正文 + 作者信息 + 全部媒体（多视频/实况动图/高清原图）"""
        tweet_id = extract_tweet_id(url)
        if not tweet_id:
            return {"type": "unknown", "tweet": None, "media": []}

        fx_data = await self._fetch_via_fxtwitter(tweet_id, url, session=session)
        if fx_data and (fx_data["media"] or fx_data["tweet"].get("raw_text")):
            return fx_data

        vx_data = await self._fetch_via_vxtwitter(tweet_id, url, session)
        if vx_data and vx_data["media"]:
            return vx_data
        return await self._extract_via_ytdlp_multi(url)

    async def _fetch_via_vxtwitter(self, tweet_id, original_url, session):
        api = f"https://api.vxtwitter.com/i/status/{tweet_id}"
        try:
            async with AsyncExitStack() as stack:
                if session is None or session.closed:
                    session = await stack.enter_async_context(aiohttp.ClientSession())
                async with session.get(api, proxy=self.config.resolve_proxy(api),
                                       timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status != 200:
                        return None
                    data = await resp.json()
            if str(data.get("tweetID")) != tweet_id:
                return None
            items = []
            for item in data.get("media_extended") or []:
                url = item.get("url") or ""
                if not url.startswith(("https://video.twimg.com/", "https://pbs.twimg.com/")):
                    continue
                size = item.get("size") or {}
                kind = item.get("type")
                items.append({
                    "url": url, "type": "photo" if kind == "image" else kind,
                    "thumbnail_url": item.get("thumbnail_url"),
                    "width": size.get("width"), "height": size.get("height"),
                    "duration": float(item.get("duration_millis") or 0) / 1000,
                })
            return self._normalize_tweet(tweet_id, original_url, {
                "author": {"name": data.get("user_name"), "screen_name": data.get("user_screen_name"),
                           "avatar_url": data.get("user_profile_image_url")},
                "text": data.get("text"), "created_at": data.get("date"), "media": {"all": items},
            })
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, TypeError, AttributeError, OverflowError) as exc:
            logger.warning("VxTwitter 请求或解析失败: %s", type(exc).__name__)
            return None

    async def _fetch_via_fxtwitter(
        self,
        tweet_id: str,
        original_url: str,
        session: aiohttp.ClientSession | None = None,
    ) -> dict | None:
        api_url = f"https://api.fxtwitter.com/i/status/{tweet_id}"
        proxy = self.config.resolve_proxy(api_url)
        timeout = aiohttp.ClientTimeout(total=15)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Accept": "application/json",
        }

        try:
            async with AsyncExitStack() as stack:
                if session is None or session.closed:
                    session = await stack.enter_async_context(aiohttp.ClientSession())
                async with session.get(api_url, headers=headers, proxy=proxy, timeout=timeout) as resp:
                    if resp.status != 200:
                        logger.info("FxTwitter 返回 %s，推文 ID %s", resp.status, tweet_id)
                        return None
                    payload = await resp.json()
        except Exception as e:
            logger.warning(f"FxTwitter 请求失败，回退 yt-dlp: {e}")
            return None

        tweet = payload.get("tweet")
        if not tweet:
            return None

        return self._normalize_tweet(tweet_id, original_url, tweet)

    def _normalize_tweet(self, tweet_id: str, original_url: str, tweet: dict) -> dict:
        author = tweet.get("author") or {}
        raw_text_obj = tweet.get("raw_text")
        raw_text = (raw_text_obj.get("text") if isinstance(raw_text_obj, dict) else None) or tweet.get("text") or ""

        media_list = []
        media_obj = tweet.get("media") or {}
        raw_media = media_obj.get("all") or []
        if not raw_media:
            raw_media = list(media_obj.get("videos") or []) + list(media_obj.get("photos") or [])

        for m in raw_media:
            m_type = (m.get("type") or "").lower()
            if m_type in ("video", "gif"):
                variants = m.get("variants") or []
                mp4s = [
                    v for v in variants
                    if v.get("content_type") == "video/mp4" and v.get("url")
                ]
                best_url = (
                    max(mp4s, key=lambda v: int(v.get("bitrate") or 0))["url"]
                    if mp4s else (m.get("url") or "")
                )
                media_list.append({
                    "index": len(media_list),
                    "kind": m_type,
                    "url": best_url,
                    "thumbnail": m.get("thumbnail_url") or "",
                    "width": int(m.get("width") or 0),
                    "height": int(m.get("height") or 0),
                    "duration": float(m.get("duration") or 0),
                    "ext": "mp4",
                })
            elif m_type == "photo":
                photo_url = m.get("url") or ""
                if "pbs.twimg.com" in photo_url and "name=" not in photo_url:
                    sep = "&" if "?" in photo_url else "?"
                    photo_url = f"{photo_url}{sep}name=orig"
                media_list.append({
                    "index": len(media_list),
                    "kind": "photo",
                    "url": photo_url,
                    "thumbnail": m.get("url") or photo_url,
                    "width": int(m.get("width") or 0),
                    "height": int(m.get("height") or 0),
                    "duration": 0,
                    "ext": self._infer_photo_ext(photo_url),
                })

        kinds = {item["kind"] for item in media_list}
        if not media_list:
            content_type = "text"
        elif len(kinds) > 1:
            content_type = "mixed"
        elif "photo" in kinds:
            content_type = "photos"
        else:
            content_type = "video"

        return {
            "type": content_type,
            "tweet": {
                "id": tweet_id,
                "author_name": author.get("name") or "",
                "author_handle": author.get("screen_name") or "",
                "author_avatar": author.get("avatar_url") or "",
                "created_at": tweet.get("created_at") or "",
                "raw_text": raw_text,
                "original_url": original_url,
            },
            "media": media_list,
        }

    async def _extract_via_ytdlp_multi(self, url: str) -> dict:
        """展开 yt-dlp 返回的多视频条目。"""
        info = await self._extract_info(url)
        if not info:
            return {"type": "unknown", "tweet": None, "media": []}

        entries = info.get("entries") if isinstance(info.get("entries"), list) else [info]
        entries = [(index, item) for index, item in enumerate(entries) if isinstance(item, dict)]
        if not entries:
            return {"type": "unknown", "tweet": None, "media": []}

        first = entries[0][1]
        raw_text = first.get("description") or first.get("title") or ""
        author_name = first.get("uploader") or ""
        author_handle = first.get("uploader_id") or ""

        media_list = []
        for source_index, item in entries:
            video = self._video_info(item)
            if video:
                media_list.append({
                    "index": len(media_list),
                    "kind": "video",
                    "source_index": source_index,
                    "url": video.url,
                    "thumbnail": item.get("thumbnail") or "",
                    "width": video.width,
                    "height": video.height,
                    "duration": video.duration,
                    "ext": "mp4",
                })

        return {
            "type": "video" if media_list else "unknown",
            "tweet": {
                "id": extract_tweet_id(url) or "",
                "author_name": author_name,
                "author_handle": author_handle,
                "author_avatar": "",
                "created_at": "",
                "raw_text": raw_text,
                "original_url": url,
            },
            "media": media_list,
        }
