"""YouTube 画质聚合、下载进度与临时文件管理。部分逻辑源自 thsrite/ytb-dl。"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yt_dlp

from config import Config
from utils.validators import extract_youtube_id, is_youtube_url

logger = logging.getLogger(__name__)


class DownloadCancelledError(RuntimeError):
    """用户主动取消下载任务"""


class DownloadLimitExceededError(RuntimeError):
    """视频时长或文件体积超出服务端保护上限"""

_SAFE_FORMAT_RE = re.compile(r"^[A-Za-z0-9_+./<=\[\]-]{1,140}$")

_TIER_NAMES = {
    2160: "2160p 4K",
    1440: "1440p 2K",
    1080: "1080p HD",
    720: "720p HD",
    480: "480p",
    360: "360p",
    240: "240p",
}


def format_bytes(size: int | float | None) -> str:
    """将字节数格式化为人类可读体积字符串"""
    if not size or size <= 0:
        return ""
    val = float(size)
    if val >= 1024 * 1024 * 1024:
        return f"{val / (1024 ** 3):.2f} GB"
    if val >= 1024 * 1024:
        return f"{val / (1024 ** 2):.1f} MB"
    if val >= 1024:
        return f"{val / 1024:.0f} KB"
    return f"{int(val)} B"


def format_speed(speed: int | float | None) -> str:
    """格式化实时下载速率"""
    if not speed or speed <= 0:
        return ""
    return f"{format_bytes(speed)}/s"


def _estimate_stream_size(fmt: dict[str, Any], duration: float) -> int:
    """估算单条轨道体积（优先精确 filesize，其次 filesize_approx，最后按码率×时长推算）"""
    exact = fmt.get("filesize") or fmt.get("filesize_approx")
    if isinstance(exact, (int, float)) and exact > 0:
        return int(exact)
    bitrate_kbps = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr") or 0
    if bitrate_kbps and duration > 0:
        return int((float(bitrate_kbps) * 1000.0 / 8.0) * float(duration))
    return 0


def _resolve_tier(width: int, height: int) -> int:
    """同时兼容横屏 16:9 与竖屏 Shorts 9:16 的清晰度分档"""
    if width > 0 and height > 0:
        short_edge = min(width, height)
    else:
        short_edge = height or width or 0
    if short_edge <= 0:
        return 0
    for tier in _TIER_NAMES:
        if abs(short_edge - tier) <= max(28, int(tier * 0.08)):
            return tier
    for tier in _TIER_NAMES:
        if short_edge >= tier:
            return tier
    return short_edge


class YouTubeHandler:
    """YouTube 视频与音频解析及本地代理下载管理器"""

    TASK_TTL_SECONDS = 600  # 创建任务或查询状态时清理超过该时长的终态任务
    EXTRACT_TIMEOUT_SECONDS = 35

    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self.executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="ytb_dl")
        self.extract_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ytb_extract")
        self.tasks: dict[str, dict[str, Any]] = {}

    def _build_base_ydl_opts(self, url: str) -> tuple[dict[str, Any], str | None, bool]:
        """构建带本地代理、FFmpeg 与 Cookie 支持的 yt-dlp 基础参数"""
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "no_color": True,
            "noplaylist": True,
            "noprogress": True,
            "continuedl": True,
            "js_runtimes": {"deno": {}, "node": {}},
            "socket_timeout": 30,
            "skip_unavailable_fragments": False,
            "retries": 3,
            "fragment_retries": 5,
            "extractor_retries": 3,
            # 让 yt-dlp 随版本选择可用的播放器和分块策略。
            "concurrent_fragment_downloads": 4,
        }

        proxy = self.config.resolve_proxy(url)
        if proxy:
            opts["proxy"] = proxy

        ffmpeg_loc = self.config.resolve_ffmpeg_location()
        if ffmpeg_loc:
            opts["ffmpeg_location"] = ffmpeg_loc

        cookie_file, is_temp_cookie = self.config.get_youtube_cookie_file()
        if cookie_file:
            opts["cookiefile"] = cookie_file
        elif self.config.youtube_cookies_from_browser.strip():
            opts["cookiesfrombrowser"] = (self.config.youtube_cookies_from_browser.strip().lower(),)

        return opts, cookie_file, is_temp_cookie

    @staticmethod
    def aggregate_formats(
        raw_formats: list[dict[str, Any]],
        duration: float = 0,
        has_ffmpeg: bool = True,
    ) -> list[dict[str, Any]]:
        """将 yt-dlp 原始轨道聚合为清爽的画质与纯音频选项（MP4+M4A 与 H.264 优先）"""
        # 过滤掉纯 storyboard 预览帧
        usable = [
            f
            for f in raw_formats
            if f.get("format_id")
            and f.get("ext") != "mhtml"
            and not str(f.get("format_note") or "").lower().startswith("storyboard")
        ]

        audio_only = [
            f
            for f in usable
            if f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none")
        ]
        video_streams = [
            f
            for f in usable
            if f.get("vcodec") not in (None, "none")
            and (has_ffmpeg or f.get("acodec") not in (None, "none"))
        ]

        # 挑选最佳音频轨（优先 M4A，其次高码率）
        best_audio: dict[str, Any] | None = None
        if audio_only:
            m4a_audios = [a for a in audio_only if a.get("ext") == "m4a"]
            pool = m4a_audios or audio_only
            best_audio = max(
                pool,
                key=lambda a: (
                    float(a.get("abr") or a.get("tbr") or 0),
                    not str(a.get("format_id")).endswith("-drc"),
                    _estimate_stream_size(a, duration),
                ),
            )
        best_audio_size = _estimate_stream_size(best_audio, duration) if best_audio else 0

        def _video_rank(cand: dict[str, Any], tier: int) -> tuple[int, int, int, int, float, int]:
            vcodec = str(cand.get("vcodec") or "").lower()
            is_mp4 = 1 if cand.get("ext") == "mp4" else 0
            # 1080p 及以下优先 H.264 (avc1) 保障全平台原生硬解，2K/4K 允许 VP9/AV1
            is_h264 = 1 if ("avc1" in vcodec or "h264" in vcodec) else 0
            fps_score = int(cand.get("fps") or 0)
            tbr_score = float(cand.get("vbr") or cand.get("tbr") or 0)
            size_score = _estimate_stream_size(cand, duration)
            # HLS 码率为估算值，在相同质量下优先使用有明确长度的直连轨道。
            direct = int(cand.get("protocol") in ("https", "http"))
            return (is_h264 if tier <= 1080 else 0, is_mp4, fps_score, direct, tbr_score, size_score)

        # 按清晰度分桶挑选每个档位最优视频流
        tier_best: dict[int, dict[str, Any]] = {}
        for f in video_streams:
            w = int(f.get("width") or 0)
            h = int(f.get("height") or 0)
            tier = _resolve_tier(w, h)
            if tier < 240:
                continue

            prev = tier_best.get(tier)
            if prev is None or _video_rank(f, tier) > _video_rank(prev, tier):
                tier_best[tier] = f

        curated: list[dict[str, Any]] = []
        sorted_tiers = sorted(tier_best, reverse=True)

        # 1. 顶部「最佳画质 (自动)」选项
        if sorted_tiers:
            top_tier = sorted_tiers[0]
            top_fmt = tier_best[top_tier]
            top_has_audio = top_fmt.get("acodec") not in (None, "none")
            top_size = _estimate_stream_size(top_fmt, duration) + (0 if top_has_audio else best_audio_size)
            top_name = _TIER_NAMES.get(top_tier, f"{top_tier}p")
            size_hint = f" (~{format_bytes(top_size)})" if top_size > 0 else ""
            curated.append(
                {
                    "id": "best",
                    "format_selector": (
                        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best"
                        if has_ffmpeg
                        else "best[ext=mp4]/best"
                    ),
                    "label": f"最佳画质 · {top_name}{size_hint}",
                    "short_label": f"最佳 ({top_name})",
                    "kind": "video",
                    "ext": "mp4",
                    "width": int(top_fmt.get("width") or 0),
                    "height": int(top_fmt.get("height") or 0),
                    "fps": int(top_fmt.get("fps") or 0),
                    "filesize": top_size,
                }
            )
        else:
            curated.append(
                {
                    "id": "best",
                    "format_selector": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
                    if not raw_formats and has_ffmpeg else "best[ext=mp4]/best",
                    "label": "最佳画质 · MP4 (自动)",
                    "short_label": "最佳画质",
                    "kind": "video",
                    "ext": "mp4",
                    "width": 0,
                    "height": 0,
                    "fps": 0,
                    "filesize": 0,
                }
            )

        if not raw_formats:
            return curated

        # 2. 逐档列出可用的分辨率
        for tier in sorted_tiers:
            fmt = tier_best[tier]
            fmt_id = str(fmt.get("format_id"))
            has_audio = fmt.get("acodec") not in (None, "none")
            est_size = _estimate_stream_size(fmt, duration) + (0 if has_audio else best_audio_size)
            fps = int(fmt.get("fps") or 0)
            tier_title = _TIER_NAMES.get(tier, f"{tier}p")
            fps_tag = f" {fps}fps" if fps >= 50 else ""
            size_tag = f" (~{format_bytes(est_size)})" if est_size > 0 else ""

            if has_ffmpeg and not has_audio:
                if best_audio and best_audio.get("format_id"):
                    selector = (
                        f"{fmt_id}+{best_audio['format_id']}/"
                        f"bestvideo[height<={max(tier, int(fmt.get('height') or tier))}][ext=mp4]+bestaudio[ext=m4a]/"
                        f"best[height<={max(tier, int(fmt.get('height') or tier))}]"
                    )
                else:
                    selector = f"{fmt_id}+bestaudio/best"
            else:
                selector = f"{fmt_id}/best[ext=mp4]/best"

            curated.append(
                {
                    "id": f"{tier}p",
                    "format_selector": selector,
                    "label": f"{tier_title}{fps_tag} · MP4{size_tag}",
                    "short_label": f"{tier_title}{fps_tag}",
                    "kind": "video",
                    "ext": "mp4",
                    "width": int(fmt.get("width") or 0),
                    "height": int(fmt.get("height") or 0),
                    "fps": fps,
                    "filesize": est_size,
                }
            )

        # 3. 纯音频选项
        if best_audio or has_ffmpeg:
            audio_size_tag = f" (~{format_bytes(best_audio_size)})" if best_audio_size > 0 else ""
            curated.append(
                {
                    "id": "audio_m4a",
                    "format_selector": "bestaudio[ext=m4a]/bestaudio",
                    "label": f"仅音频 · M4A 原声{audio_size_tag}",
                    "short_label": "音频 M4A",
                    "kind": "audio",
                    "ext": "m4a",
                    "width": 0,
                    "height": 0,
                    "fps": 0,
                    "filesize": best_audio_size,
                }
            )
            if has_ffmpeg:
                curated.append(
                    {
                        "id": "audio_mp3",
                        "format_selector": "bestaudio/best",
                        "label": f"仅音频 · MP3 192k{audio_size_tag}",
                        "short_label": "音频 MP3",
                        "kind": "audio",
                        "ext": "mp3",
                        "width": 0,
                        "height": 0,
                        "fps": 0,
                        "filesize": best_audio_size,
                    }
                )

        return curated

    @staticmethod
    def humanize_error(err_msg: str, *, downloading: bool = False) -> str:
        """将 yt-dlp 英文异常转化为清晰的中文排查提示"""
        lowered = (err_msg or "").lower()
        if "http error 403" in lowered or "403 forbidden" in lowered:
            return "YouTube 拒绝了媒体请求（HTTP 403），请重新解析并检查 yt-dlp 版本"
        if "http error 429" in lowered:
            return "YouTube 请求过于频繁（HTTP 429），请稍后再试"
        if "no space left" in lowered or "disk full" in lowered:
            return "服务器临时目录磁盘空间不足，请释放空间后重试"
        if "requested format is not available" in lowered:
            return "所选格式已不可用，请重新解析并选择其他画质"
        if "ffmpeg" in lowered or "postprocessing" in lowered:
            return "音视频处理失败，请检查服务器上的 FFmpeg"
        if any(k in lowered for k in ("not a bot", "sign in", "cookies", "age-restricted", "confirm your age")):
            return "该 YouTube 视频需要登录验证，请在 .env 中配置 YOUTUBE_COOKIE 或 YOUTUBE_COOKIES_FROM_BROWSER"
        if "page needs to be reloaded" in lowered:
            return "YouTube 触发了页面风控校验，请稍后重试或在 .env 中配置 YOUTUBE_COOKIE"
        if "video unavailable" in lowered or "private video" in lowered:
            return "该 YouTube 视频不可用、已删除或设为私享"
        if YouTubeHandler._network_status(lowered):
            return "连接 YouTube 失败，请检查服务端网络和 PROXY_URL"
        return "YouTube 媒体下载失败，请稍后重试" if downloading else "YouTube 视频解析失败，请稍后重试"

    @staticmethod
    def _network_status(message: str) -> int | None:
        msg = message.lower()
        if "http error" in msg or "403 forbidden" in msg:
            return None  # 已收到 HTTP 响应，保留上游错误详情
        if "timed out" in msg or "timeout" in msg:
            return 504
        if any(k in msg for k in ("connection", "proxy", "ssl", "unable to download webpage",
                                  "unable to download api page", "network is unreachable", "name resolution")):
            return 502
        return None

    def _extract_metadata(self, url: str) -> tuple[dict[str, Any] | None, bool]:
        # 外层协程超时后，正在运行的线程仍可能读写临时文件，由线程负责创建和清理。
        opts, cookie_file, is_temp_cookie = self._build_base_ydl_opts(url)
        try:
            opts.update(extract_flat=False, ignoreerrors=False, socket_timeout=10, extractor_retries=1)
            with yt_dlp.YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False), bool(opts.get("ffmpeg_location"))
        finally:
            if is_temp_cookie and cookie_file:
                try:
                    os.remove(cookie_file)
                except OSError:
                    logger.warning("清理 YouTube 解析临时文件失败")

    async def extract_youtube_info(self, url: str) -> dict[str, Any]:
        """提取 YouTube 视频元数据与聚合画质清单，返回与 /extract 兼容的统一结构"""
        if not is_youtube_url(url):
            return {"type": "unknown", "platform": "youtube", "tweet": None, "media": [], "formats": []}

        try:
            loop = asyncio.get_running_loop()
            async with asyncio.timeout(self.EXTRACT_TIMEOUT_SECONDS):
                info, has_ffmpeg = await loop.run_in_executor(self.extract_executor, self._extract_metadata, url)
        except Exception as e:
            status = 504 if isinstance(e, TimeoutError) else self._network_status(str(e))
            if status:
                reason = "YouTube 解析超时" if status == 504 else "YouTube 连接失败"
                hint = ("请检查代理服务和 PROXY_URL 地址" if self.config.resolve_proxy(url) else
                        "服务未检测到代理，使用 PAC 规则时请在 .env 设置 PROXY_URL 并重启服务")
                error = f"{reason}，{hint}"
            else:
                error = self.humanize_error(str(e))
                if "http error" in str(e).lower() or "403 forbidden" in str(e).lower():
                    status = 502
            logger.warning("YouTube 解析失败 (%s, %s) %s", extract_youtube_id(url), type(e).__name__, error)
            return {
                "type": "unknown",
                "platform": "youtube",
                "error": error,
                "http_status": status or 404,
                "tweet": None,
                "media": [],
                "formats": [],
            }

        if not info:
            return {"type": "unknown", "platform": "youtube", "tweet": None, "media": [], "formats": []}

        if isinstance(info.get("entries"), list) and info["entries"]:
            info = next((e for e in info["entries"] if isinstance(e, dict)), info)

        video_id = info.get("id") or extract_youtube_id(url) or ""
        title = (info.get("title") or "YouTube 视频").strip()
        description = (info.get("description") or "").strip()
        uploader = (info.get("uploader") or info.get("channel") or "YouTube").strip()
        uploader_id = (info.get("uploader_id") or "").lstrip("@").strip()
        duration = float(info.get("duration") or 0)
        view_count = int(info.get("view_count") or 0)

        # 上游未返回缩略图时按视频 ID 补齐
        thumbnail = info.get("thumbnail") or ""
        if video_id and not thumbnail:
            thumbnail = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

        curated_formats = self.aggregate_formats(
            info.get("formats") or [],
            duration=duration,
            has_ffmpeg=has_ffmpeg,
        )
        primary_fmt = curated_formats[0]

        # 组合标题与简介摘要展示在原格式文本区
        text_lines = [title]
        if description and description != title:
            text_lines.append("")
            text_lines.append(description[:800])
        combined_text = "\n".join(text_lines).strip()

        media_item = {
            "index": 0,
            "kind": "video",
            "platform": "youtube",
            "url": f"https://www.youtube.com/watch?v={video_id}" if video_id else url,
            "thumbnail": thumbnail,
            "width": primary_fmt.get("width") or int(info.get("width") or 0),
            "height": primary_fmt.get("height") or int(info.get("height") or 0),
            "duration": duration,
            "filesize": primary_fmt.get("filesize") or 0,
            "ext": "mp4",
            "formats": curated_formats,
        }

        return {
            "type": "video",
            "platform": "youtube",
            "tweet": {
                "id": video_id,
                "author_name": uploader,
                "author_handle": uploader_id,
                "author_avatar": "",
                "created_at": info.get("upload_date") or "",
                "raw_text": combined_text,
                "title": title,
                "view_count": view_count,
                "original_url": url,
            },
            "media": [media_item],
            "formats": curated_formats,
        }

    def cleanup_expired_tasks(self) -> int:
        """清理超过 TTL 的终态下载任务与临时目录，防止磁盘占用"""
        now = time.monotonic()
        expired = [
            tid
            for tid, task in list(self.tasks.items())
            if now - task.get("updated_at", now) > self.TASK_TTL_SECONDS
            and task.get("status") in ("completed", "error", "cancelled")
        ]
        for tid in expired:
            self.cleanup_task(tid)
        return len(expired)

    def cleanup_stale_temp_dirs(self, max_age_seconds: int = 1800) -> int:
        """启动时扫描并清理上次异常退出遗留的孤儿临时目录"""
        active_dirs = {
            os.path.abspath(task["tmp_dir"])
            for task in self.tasks.values()
            if task.get("tmp_dir")
        }
        now = time.time()
        removed = 0
        tmp_root = Path(tempfile.gettempdir())
        for path in tmp_root.glob("xvideo_ytb_*"):
            if not path.is_dir():
                continue
            if os.path.abspath(str(path)) in active_dirs:
                continue
            try:
                if now - path.stat().st_mtime > max_age_seconds:
                    shutil.rmtree(path, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
        return removed

    @property
    def max_download_bytes(self) -> int:
        mb = int(getattr(self.config, "max_download_size_mb", 0) or 0)
        return mb * 1024 * 1024 if mb > 0 else 0

    @property
    def max_duration_seconds(self) -> int:
        sec = int(getattr(self.config, "max_video_duration_seconds", 0) or 0)
        return sec if sec > 0 else 0

    def _duration_limit_message(self) -> str:
        limit = self.max_duration_seconds
        if limit >= 60 and limit % 60 == 0:
            return f"视频时长超过服务器限制（上限 {limit // 60} 分钟）"
        return f"视频时长超过服务器限制（上限 {limit} 秒）"

    def _size_limit_message(self, preflight: bool = False) -> str:
        mb = int(self.config.max_download_size_mb)
        if preflight:
            return f"所选画质预计体积超过服务器限制（上限 {mb} MB），请改选较低画质"
        return f"媒体体积超过服务器限制（上限 {mb} MB），已中止下载"

    def check_preflight_limits(
        self,
        duration: float | int | None = None,
        estimated_bytes: int | None = None,
    ) -> str | None:
        """下载前校验视频时长与预估体积上限，超限时返回友好错误文本"""
        if self.max_duration_seconds > 0 and duration and float(duration) > self.max_duration_seconds:
            return self._duration_limit_message()
        if self.max_download_bytes > 0 and estimated_bytes and int(estimated_bytes) > self.max_download_bytes:
            return self._size_limit_message(preflight=True)
        return None

    def cancel_task(self, task_id: str) -> bool:
        """主动中止指定下载任务并立即清理可用临时目录"""
        task = self.tasks.get(task_id)
        if not task:
            return False
        cancel_event = task.get("cancel_event")
        if isinstance(cancel_event, threading.Event):
            cancel_event.set()
        prev_status = task.get("status")
        task["status"] = "cancelled"
        task["phase"] = "cancelled"
        task["error"] = "已取消下载"
        task["speed_text"] = ""
        task["eta"] = None
        task["updated_at"] = time.monotonic()
        # 若任务尚未运行或已处于终态，立即释放磁盘；正在下载的线程会在 hook 抛出后于 finally 中清盘。
        if prev_status in ("pending", "completed", "error", "cancelled"):
            tmp_dir = task.get("tmp_dir")
            if tmp_dir and os.path.isdir(tmp_dir):
                shutil.rmtree(tmp_dir, ignore_errors=True)
        return True

    def cleanup_task(self, task_id: str) -> None:
        """立即删除指定任务及其临时目录"""
        task = self.tasks.pop(task_id, None)
        if not task:
            return
        cancel_event = task.get("cancel_event")
        if isinstance(cancel_event, threading.Event):
            cancel_event.set()
        tmp_dir = task.get("tmp_dir")
        if tmp_dir and os.path.isdir(tmp_dir):
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def get_task_status(self, task_id: str) -> dict[str, Any] | None:
        """查询后台下载任务的实时进度"""
        self.cleanup_expired_tasks()
        task = self.tasks.get(task_id)
        if not task:
            return None
        return {
            "task_id": task["task_id"],
            "status": task["status"],
            "phase": task["phase"],
            "percent": round(float(task.get("percent") or 0.0), 1),
            "speed": task.get("speed_text") or "",
            "downloaded_bytes": int(task.get("downloaded_bytes") or 0),
            "total_bytes": int(task.get("total_bytes") or 0),
            "eta": task.get("eta"),
            "filename": task.get("filename"),
            "error": task.get("error"),
        }

    @staticmethod
    def _resolve_download_spec(
        format_key: str | None,
        format_selector: str | None,
        has_ffmpeg: bool,
    ) -> tuple[str, str, bool]:
        """解析下载选择器，返回 `(ydl_format_str, target_ext, extract_mp3)`"""
        key = (format_key or "best").strip()
        if key == "audio_mp3" and has_ffmpeg:
            return "bestaudio/best", "mp3", True
        if key in ("audio_m4a", "audio_mp3"):
            return "bestaudio[ext=m4a]/bestaudio", "m4a", False

        if format_selector and _SAFE_FORMAT_RE.match(format_selector.strip()):
            return format_selector.strip(), "mp4", False

        tier_match = re.match(r"^(\d{3,4})p$", key)
        if tier_match:
            h = int(tier_match.group(1))
            if has_ffmpeg:
                return (
                    f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={h}]+bestaudio/best[height<={h}][ext=mp4]/best[height<={h}]/best",
                    "mp4",
                    False,
                )
            return f"best[height<={h}][ext=mp4]/best[ext=mp4]/best", "mp4", False

        if key != "best" and _SAFE_FORMAT_RE.match(key):
            return key, "mp4", False

        if has_ffmpeg:
            return "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best", "mp4", False
        return "best[ext=mp4]/best", "mp4", False

    async def start_download_task(
        self,
        url: str,
        format_key: str = "best",
        format_selector: str | None = None,
    ) -> tuple[str, asyncio.Future[dict[str, Any]]]:
        """启动后台本地代理下载与音视频合并任务，返回 `(task_id, future)`"""
        self.cleanup_expired_tasks()
        ydl_opts, cookie_file, is_temp_cookie = self._build_base_ydl_opts(url)
        has_ffmpeg = bool(ydl_opts.get("ffmpeg_location"))
        ydl_format, target_ext, extract_mp3 = self._resolve_download_spec(
            format_key=format_key,
            format_selector=format_selector,
            has_ffmpeg=has_ffmpeg,
        )

        task_id = uuid.uuid4().hex
        tmp_dir = tempfile.mkdtemp(prefix="xvideo_ytb_")
        now = time.monotonic()
        cancel_event = threading.Event()
        max_bytes = self.max_download_bytes
        max_duration = self.max_duration_seconds

        task_state: dict[str, Any] = {
            "task_id": task_id,
            "status": "pending",
            "phase": "preparing",
            "percent": 0.0,
            "speed_text": "",
            "downloaded_bytes": 0,
            "total_bytes": 0,
            "eta": None,
            "filepath": None,
            "filename": None,
            "title": "youtube_video",
            "ext": "mp4",
            "content_type": "video/mp4",
            "error": None,
            "updated_at": now,
            "tmp_dir": tmp_dir,
            "cancel_event": cancel_event,
        }
        self.tasks[task_id] = task_state

        files_completed = 0

        def _check_abort(downloaded: int = 0, total: int = 0) -> None:
            if cancel_event.is_set() or task_id not in self.tasks:
                raise DownloadCancelledError("已取消下载")
            if max_bytes > 0 and (downloaded > max_bytes or total > max_bytes):
                raise DownloadLimitExceededError(self._size_limit_message(preflight=False))

        def _progress_hook(d: dict[str, Any]) -> None:
            nonlocal files_completed
            downloaded = int(d.get("downloaded_bytes") or 0)
            total = int(d.get("total_bytes") or d.get("total_bytes_estimate") or 0)
            _check_abort(downloaded=downloaded, total=total)
            state = self.tasks.get(task_id)
            if not state:
                return
            state["updated_at"] = time.monotonic()
            st = d.get("status")

            if st == "downloading":
                if target_ext in ("m4a", "mp3") or files_completed > 0:
                    state["phase"] = "downloading_audio"
                else:
                    state["phase"] = "downloading_video"

                spd = float(d.get("speed") or 0.0)
                pct = (downloaded / total * 100.0) if total > 0 else state["percent"]

                state["status"] = "downloading"
                state["downloaded_bytes"] = downloaded
                state["total_bytes"] = total
                state["speed_text"] = format_speed(spd)
                state["eta"] = d.get("eta")
                state["percent"] = min(99.0, max(0.0, pct))
            elif st == "finished":
                files_completed += 1
                state["percent"] = 100.0
                if files_completed >= 2 or extract_mp3:
                    state["status"] = "processing"
                    state["phase"] = "extracting_audio" if extract_mp3 else "merging"

        def _postprocessor_hook(d: dict[str, Any]) -> None:
            _check_abort()
            state = self.tasks.get(task_id)
            if not state:
                return
            state["updated_at"] = time.monotonic()
            if d.get("status") == "started":
                state["status"] = "processing"
                state["phase"] = "extracting_audio" if extract_mp3 else "merging"
                state["percent"] = 100.0

        outtmpl = os.path.join(tmp_dir, "output.%(ext)s")
        ydl_opts.update(
            {
                "format": ydl_format,
                "outtmpl": outtmpl,
                "progress_hooks": [_progress_hook],
                "postprocessor_hooks": [_postprocessor_hook],
            }
        )
        if max_duration > 0:
            def _duration_filter(info_dict: dict[str, Any], *, incomplete: bool = False) -> str | None:
                _check_abort()
                dur = info_dict.get("duration")
                if dur and float(dur) > max_duration:
                    raise DownloadLimitExceededError(self._duration_limit_message())
                return None

            ydl_opts["match_filter"] = _duration_filter
        if extract_mp3:
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ]
        elif target_ext == "mp4" and has_ffmpeg:
            ydl_opts["merge_output_format"] = "mp4"

        def _run_download() -> dict[str, Any]:
            nonlocal files_completed
            state = self.tasks.get(task_id)
            try:
                _check_abort()
                retries = 0
                refreshed = False
                fallback = False
                while True:
                    _check_abort()
                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            info = ydl.extract_info(url, download=True)
                        break
                    except (DownloadCancelledError, DownloadLimitExceededError):
                        raise
                    except Exception as exc:
                        _check_abort()
                        lower = str(exc).lower()
                        # 只对已开始传输的媒体重新解析一次，不重试登录限制或限流。
                        if (not refreshed and state and state["downloaded_bytes"] > 0
                                and "http error 403" in lower and "download video data" in lower):
                            refreshed = True
                        elif retries < 3 and any(k in lower for k in (
                            "connection reset", "connection aborted", "timed out", "timeout", "ssl", "eof",
                        )):
                            retries += 1
                        elif (not fallback and target_ext == "mp4"
                              and "requested format is not available" in lower):
                            fallback = True
                            selector, _, _ = self._resolve_download_spec(format_key, None, has_ffmpeg)
                            if selector == ydl_opts["format"]:
                                raise
                            ydl_opts["format"] = selector
                        else:
                            raise
                        files_completed = 0
                        if state:
                            state.update(phase="retrying", speed_text="", eta=None)
                        if cancel_event.wait(min(2 * max(1, retries), 6)):
                            raise DownloadCancelledError("已取消下载")

                _check_abort()
                if isinstance(info, dict) and isinstance(info.get("entries"), list) and info["entries"]:
                    info = next((e for e in info["entries"] if isinstance(e, dict)), info)

                if max_duration > 0 and isinstance(info, dict):
                    dur = info.get("duration")
                    if dur and float(dur) > max_duration:
                        raise DownloadLimitExceededError(self._duration_limit_message())

                # 仅允许完整产物，排除 output.f401.mp4 等尚未合并的单轨文件。
                candidates = [
                    path for path in Path(tmp_dir).iterdir()
                    if path.stem == "output" and path.suffix.lower() in (
                        ".mp4", ".webm", ".mkv", ".m4a", ".mp3", ".opus", ".ogg",
                    ) and path.is_file() and path.stat().st_size > 0
                ]
                if not candidates:
                    raise RuntimeError("未找到下载完成的媒体文件")
                final_file = max(candidates, key=lambda p: (p.suffix == f".{target_ext}", p.stat().st_size))
                final_size = final_file.stat().st_size
                if max_bytes > 0 and final_size > max_bytes:
                    raise DownloadLimitExceededError(self._size_limit_message(preflight=False))
                final_ext = final_file.suffix.lstrip(".").lower() or target_ext

                mime_map = {
                    "mp4": "video/mp4",
                    "webm": "audio/webm" if target_ext == "m4a" else "video/webm",
                    "opus": "audio/ogg",
                    "ogg": "audio/ogg",
                    "mkv": "video/x-matroska",
                    "m4a": "audio/mp4",
                    "mp3": "audio/mpeg",
                }
                title = ((info or {}).get("title") if isinstance(info, dict) else None) or "youtube_video"

                _check_abort()
                if state:
                    state["filepath"] = str(final_file)
                    state["filename"] = final_file.name
                    state["ext"] = final_ext
                    state["title"] = title
                    state["content_type"] = mime_map.get(final_ext, "application/octet-stream")
                    state["total_bytes"] = final_size
                    state["downloaded_bytes"] = final_size
                    state["percent"] = 100.0
                    state["speed_text"] = ""
                    state["eta"] = 0
                    state["phase"] = "completed"
                    state["updated_at"] = time.monotonic()
                    state["status"] = "completed"
                return self.tasks.get(task_id, {})
            except DownloadCancelledError:
                logger.info(f"YouTube 下载任务已取消 [{task_id}]")
                shutil.rmtree(tmp_dir, ignore_errors=True)
                if state:
                    state["speed_text"] = ""
                    state["eta"] = None
                    state["phase"] = "cancelled"
                    state["error"] = "已取消下载"
                    state["updated_at"] = time.monotonic()
                    state["status"] = "cancelled"
                raise
            except DownloadLimitExceededError as e:
                logger.warning(f"YouTube 下载任务触达保护上限 [{task_id}]: {e}")
                shutil.rmtree(tmp_dir, ignore_errors=True)
                if state:
                    state["speed_text"] = ""
                    state["eta"] = None
                    state["phase"] = "error"
                    state["error"] = str(e)
                    state["updated_at"] = time.monotonic()
                    state["status"] = "error"
                raise
            except Exception as e:
                logger.error(f"YouTube 下载任务失败 [{task_id}]: {e}")
                friendly = self.humanize_error(str(e), downloading=True)
                # 保留错误状态供前端查询，失败的分片立即释放。
                shutil.rmtree(tmp_dir, ignore_errors=True)
                if state:
                    state["speed_text"] = ""
                    state["eta"] = None
                    state["phase"] = "error"
                    state["error"] = friendly
                    state["updated_at"] = time.monotonic()
                    state["status"] = "error"
                raise RuntimeError(friendly) from e
            finally:
                if is_temp_cookie and cookie_file and os.path.exists(cookie_file):
                    try:
                        os.remove(cookie_file)
                    except OSError:
                        pass

        loop = asyncio.get_running_loop()
        fut = loop.run_in_executor(self.executor, _run_download)
        return task_id, fut
