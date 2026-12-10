# handlers/link_handler.py
import asyncio
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from urllib.request import getproxies

import aiohttp
import yt_dlp

from utils.validators import is_x_video_url, extract_tweet_id


logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    """视频信息"""
    url: str
    title: str
    duration: int
    width: int
    height: int


@dataclass
class PhotoInfo:
    """图片信息"""
    url: str
    width: int
    height: int


class LinkHandler:
    """链接处理器"""

    def __init__(self, config=None):
        self.config = config

    @staticmethod
    def _get_system_proxy(target_url: str) -> str | None:
        """获取环境变量或 Windows 系统代理"""
        proxies = getproxies()
        if not proxies:
            return None
        scheme = "https" if target_url.startswith("https://") else "http"
        proxy = proxies.get(scheme) or proxies.get("http") or proxies.get("all")
        if proxy and "://" not in proxy:
            proxy = f"http://{proxy}"
        return proxy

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
            and ((f.get("height") or 0) > 0 or (f.get("vcodec") and f.get("vcodec") != "none"))
        ]
        if video_formats:
            return max(video_formats, key=_score)

        return None

    async def parse_x_video(self, url: str) -> VideoInfo | None:
        """解析 X 视频链接，返回视频信息"""
        if not is_x_video_url(url):
            return None

        video_data = await self._extract_video_info(url)
        if not video_data:
            return None

        return VideoInfo(
            url=video_data["url"],
            title=video_data.get("title", "Unknown"),
            duration=video_data.get("duration", 0),
            width=video_data.get("width", 0),
            height=video_data.get("height", 0),
        )

    async def _extract_video_info(self, url: str) -> dict | None:
        """使用 yt-dlp 提取视频信息"""
        ydl_opts_flat = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "ignoreerrors": True,
        }

        cookie_file = None
        if self.config:
            cookie_file = self.config.get_twitter_cookie_file()
            if cookie_file:
                ydl_opts_flat["cookiefile"] = cookie_file

        try:
            loop = asyncio.get_running_loop()
            with yt_dlp.YoutubeDL(ydl_opts_flat) as ydl:
                info = await loop.run_in_executor(None, ydl.extract_info, url, False)
                if not info:
                    return None

                best_format = self.select_best_video_format(info.get("formats", []))
                video_url = best_format.get("url") if best_format else info.get("url")
                if not video_url:
                    return None

                return {
                    "url": video_url,
                    "title": info.get("title", "Unknown"),
                    "duration": info.get("duration", 0),
                    "width": (best_format.get("width") if best_format else None) or info.get("width", 0),
                    "height": (best_format.get("height") if best_format else None) or info.get("height", 0),
                }
        except Exception as e:
            logger.error(f"Error extracting video info from {url}: {e}", exc_info=True)
            return None
        finally:
            if cookie_file:
                try:
                    os.remove(cookie_file)
                except OSError:
                    pass

    async def extract_x_content(self, url: str) -> dict:
        """兼容旧版 Bot/接口的推文内容提取"""
        if not is_x_video_url(url):
            return {"type": "unknown", "items": []}

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "ignoreerrors": True,
        }

        cookie_file = None
        if self.config:
            cookie_file = self.config.get_twitter_cookie_file()
            if cookie_file:
                ydl_opts["cookiefile"] = cookie_file

        info = None
        try:
            loop = asyncio.get_running_loop()
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = await loop.run_in_executor(None, ydl.extract_info, url, False)
        except Exception as e:
            logger.debug(f"Error extracting content from {url}: {e}")
        finally:
            if cookie_file:
                try:
                    os.remove(cookie_file)
                except OSError:
                    pass

        if not info:
            return {"type": "unknown", "items": []}

        formats = info.get("formats", [])
        has_video = any(f.get("vcodec") != "none" for f in formats if f.get("vcodec"))
        if has_video or info.get("duration"):
            return {"type": "video", "items": [info]}

        thumbnails = info.get("thumbnails")
        if thumbnails:
            photos = []
            seen_urls = set()
            for thumb in thumbnails:
                img_url = thumb.get("url")
                if img_url and "?format=" not in img_url and img_url not in seen_urls:
                    if "orig" in img_url or "large" in img_url or "medium" in img_url:
                        seen_urls.add(img_url)
                        photos.append(PhotoInfo(
                            url=img_url,
                            width=thumb.get("width", 0),
                            height=thumb.get("height", 0),
                        ))
                    if len(photos) >= 4:
                        break
            if photos:
                return {"type": "photos", "items": photos}

        return {"type": "unknown", "items": []}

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
        if not is_x_video_url(url):
            return {"type": "unknown", "tweet": None, "media": []}

        tweet_id = extract_tweet_id(url)
        if tweet_id:
            fx_data = await self._fetch_via_fxtwitter(tweet_id, url, session=session)
            if fx_data and (fx_data["media"] or (fx_data["tweet"] and fx_data["tweet"].get("raw_text"))):
                return fx_data

        return await self._extract_via_ytdlp_multi(url)

    async def _fetch_via_fxtwitter(
        self,
        tweet_id: str,
        original_url: str,
        session: aiohttp.ClientSession | None = None,
    ) -> dict | None:
        api_url = f"https://api.fxtwitter.com/i/status/{tweet_id}"
        proxy = self._get_system_proxy(api_url)
        timeout = aiohttp.ClientTimeout(total=15)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Accept": "application/json",
        }

        try:
            if session is not None and not session.closed:
                async with session.get(api_url, headers=headers, proxy=proxy, timeout=timeout) as resp:
                    if resp.status != 200:
                        logger.info(f"FxTwitter returned status {resp.status} for {tweet_id}")
                        return None
                    payload = await resp.json()
            else:
                async with aiohttp.ClientSession(timeout=timeout) as temp_session:
                    async with temp_session.get(api_url, headers=headers, proxy=proxy) as resp:
                        if resp.status != 200:
                            logger.info(f"FxTwitter returned status {resp.status} for {tweet_id}")
                            return None
                        payload = await resp.json()
        except Exception as e:
            logger.warning(f"FxTwitter 请求失败，回退 yt-dlp: {e}")
            return None

        tweet = payload.get("tweet")
        if not tweet:
            return None

        author = tweet.get("author") or {}
        raw_text_obj = tweet.get("raw_text")
        raw_text = (raw_text_obj.get("text") if isinstance(raw_text_obj, dict) else None) or tweet.get("text") or ""

        media_list = []
        media_obj = tweet.get("media") or {}
        raw_media = media_obj.get("all") or []
        if not raw_media:
            raw_media = list(media_obj.get("videos") or []) + list(media_obj.get("photos") or [])

        for idx, m in enumerate(raw_media):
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
                    "index": idx,
                    "kind": "gif" if m_type == "gif" else "video",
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
                    "index": idx,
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
        """yt-dlp 兜底解析（支持多视频 entries 展开及 18+ Cookie）"""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "ignoreerrors": True,
        }
        cookie_file = None
        if self.config:
            cookie_file = self.config.get_twitter_cookie_file()
            if cookie_file:
                ydl_opts["cookiefile"] = cookie_file

        info = None
        try:
            loop = asyncio.get_running_loop()
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = await loop.run_in_executor(None, ydl.extract_info, url, False)
        except Exception as e:
            logger.debug(f"yt-dlp fallback failed for {url}: {e}")
        finally:
            if cookie_file:
                try:
                    os.remove(cookie_file)
                except OSError:
                    pass

        if not info:
            return {"type": "unknown", "tweet": None, "media": []}

        entries = info.get("entries") if isinstance(info.get("entries"), list) else [info]
        entries = [e for e in entries if isinstance(e, dict)]
        if not entries:
            return {"type": "unknown", "tweet": None, "media": []}

        first = entries[0]
        raw_text = first.get("description") or first.get("title") or ""
        author_name = first.get("uploader") or ""
        author_handle = first.get("uploader_id") or ""

        media_list = []
        for idx, item in enumerate(entries):
            best_fmt = self.select_best_video_format(item.get("formats", []))
            video_url = (best_fmt.get("url") if best_fmt else None) or item.get("url")
            if video_url:
                media_list.append({
                    "index": idx,
                    "kind": "video",
                    "url": video_url,
                    "thumbnail": item.get("thumbnail") or "",
                    "width": int((best_fmt.get("width") if best_fmt else None) or item.get("width") or 0),
                    "height": int((best_fmt.get("height") if best_fmt else None) or item.get("height") or 0),
                    "duration": float(item.get("duration") or 0),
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
