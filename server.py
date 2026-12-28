#!/usr/bin/env python3
"""
X / YouTube 视频与全媒体下载服务

提供液态玻璃 Web 界面、推文与 YouTube 多画质解析、媒体封面安全代理和本地代理流式下载 API 服务
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import os
import plistlib
import re
import tempfile
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

import aiohttp
from aiohttp import web
from aiohttp.web import Request, Response

from config import Config
from utils.usage import usage_middleware
from handlers.link_handler import LinkHandler
from handlers.youtube_handler import (
    DownloadCancelledError,
    DownloadLimitExceededError,
    YouTubeHandler,
)
from utils.validators import detect_platform, is_youtube_url

# 静态文件目录
STATIC_DIR = Path(__file__).parent / 'static'
DEFAULT_STATS_PATH = STATIC_DIR.parent / "data" / "usage.sqlite3"

# 仅允许代理的官方媒体与缩略图域名（防 SSRF）
TWITTER_MEDIA_HOSTS = {
    'pbs.twimg.com',
    'video.twimg.com',
    'abs.twimg.com',
    'ton.twimg.com',
}

YOUTUBE_MEDIA_HOSTS = {
    'i.ytimg.com',
    'i9.ytimg.com',
    'img.youtube.com',
    'yt3.ggpht.com',
    'yt3.googleusercontent.com',
}

ALLOWED_MEDIA_HOSTS = TWITTER_MEDIA_HOSTS | YOUTUBE_MEDIA_HOSTS

# 单张代理图片/封面体积上限（防内存 DoS）
MAX_PROXY_BYTES = 15 * 1024 * 1024

_TASK_ID_RE = re.compile(r'^[a-f0-9]{32}$')

HTTP_SESSION_KEY = web.AppKey('http_session', aiohttp.ClientSession)
VIDEO_API_KEY = web.AppKey('video_api', object)
CLEANUP_TASK_KEY = web.AppKey('cleanup_task', asyncio.Task)
CLEANUP_INTERVAL_SECONDS = 60

USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
)
logger = logging.getLogger(__name__)


def _build_content_disposition(title: str, ext: str, fallback: str = 'xvideo', suffix: str = '') -> str:
    """构建兼容全浏览器的 ASCII + RFC 5987 UTF-8 下载文件名头"""
    first_line = (title or fallback).splitlines()[0].strip()
    safe_title = ''.join(c for c in first_line if c.isalnum() or c in (' ', '-', '_')).strip()
    utf8_filename = f"{(safe_title[:48] or fallback)}{suffix}.{ext}"
    ascii_title = ''.join(c for c in safe_title if c.isascii()).strip()
    ascii_filename = f"{(ascii_title[:48] or fallback)}{suffix}.{ext}"
    return f'attachment; filename="{ascii_filename}"; filename*=UTF-8\'\'{quote(utf8_filename)}'


async def _stream_file(request: Request, path: Path, disposition: str, content_type: str) -> web.StreamResponse:
    """在调用方清理临时目录之前完成回传。"""
    response = web.StreamResponse(headers={
        'Content-Disposition': disposition,
        'Content-Type': content_type,
        'Content-Length': str(path.stat().st_size),
        'X-Accel-Buffering': 'no',
    })
    await response.prepare(request)
    with path.open('rb') as file:
        while chunk := file.read(65536):
            await response.write(chunk)
    await response.write_eof()
    return response


async def _stream_youtube_file(request: Request, task: dict) -> web.StreamResponse:
    path = Path(task['filepath'])
    disposition = _build_content_disposition(
        title=task.get('title') or 'youtube_video',
        ext=task.get('ext') or path.suffix.lstrip('.') or 'mp4',
        fallback='youtube_video',
    )
    return await _stream_file(request, path, disposition, task.get('content_type') or 'video/mp4')


class VideoAPI:
    """视频与媒体解析 API（支持 X/Twitter 与 YouTube）"""

    CACHE_TTL_SECONDS = 180
    CACHE_MAX_SIZE = 128

    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self.handler = LinkHandler(self.config)
        self.ytb_handler = YouTubeHandler(self.config)
        self._extract_cache: dict[str, tuple[float, dict]] = {}

    def _cached_content(self, url: str) -> dict | None:
        cached = self._extract_cache.get(url)
        if cached and time.monotonic() - cached[0] < self.CACHE_TTL_SECONDS:
            return cached[1]
        self._extract_cache.pop(url, None)
        return None

    async def _extract_cached(self, url: str, platform: str, session: aiohttp.ClientSession) -> dict:
        """在解析和下载之间复用短期缓存。"""
        cached = self._cached_content(url)
        if cached is not None:
            return cached

        if platform == 'youtube':
            content = await self.ytb_handler.extract_youtube_info(url)
        else:
            content = await self.handler.extract_full_tweet(url, session=session)

        if content.get('type') != 'unknown':
            if len(self._extract_cache) >= self.CACHE_MAX_SIZE:
                oldest_key = min(self._extract_cache, key=lambda k: self._extract_cache[k][0])
                self._extract_cache.pop(oldest_key, None)
            self._extract_cache[url] = (time.monotonic(), content)
        return content

    @staticmethod
    def _proxify_media(url: str) -> str:
        """将 Twitter / YouTube 封面或头像包装为本地白名单代理地址，保证浏览器稳定加载"""
        if not url:
            return ''
        return f'/media-proxy?url={quote(url, safe="")}'

    async def parse(self, request: Request) -> Response:
        """解析视频 API（POST /parse，兼容 X 与 YouTube）"""
        try:
            data = await request.json()
            url = (data.get('url') or '').strip()

            if not url:
                return web.json_response({'error': '缺少 url 参数'}, status=400)

            platform = detect_platform(url)
            if not platform:
                return web.json_response({'error': '不支持的链接格式，请输入 X/Twitter 或 YouTube 链接'}, status=400)

            logger.info(f"解析请求 [{platform}]: {url}")
            if platform == 'youtube':
                content = await self._extract_cached(url, platform, request.app[HTTP_SESSION_KEY])
                media_list = content.get('media') or []
                if content.get('type') == 'unknown' or not media_list:
                    return web.json_response({'error': content.get('error') or '未找到视频'},
                                             status=content.get('http_status', 404))
                first = media_list[0]
                tweet = content.get('tweet') or {}
                return web.json_response({
                    'success': True,
                    'platform': 'youtube',
                    'data': {
                        'title': tweet.get('title') or tweet.get('raw_text') or 'YouTube 视频',
                        'duration': first.get('duration', 0),
                        'width': first.get('width', 0),
                        'height': first.get('height', 0),
                        'url': first.get('url', url),
                        'original_url': url,
                        'formats': content.get('formats') or [],
                    }
                })

            video_info = await self.handler.parse_x_video(url)
            if not video_info:
                return web.json_response({'error': '未找到视频'}, status=404)

            return web.json_response({
                'success': True,
                'platform': 'x',
                'data': {
                    'title': video_info.title,
                    'duration': video_info.duration,
                    'width': video_info.width,
                    'height': video_info.height,
                    'url': video_info.url,
                    'original_url': url,
                }
            })

        except Exception as e:
            logger.error(f"解析失败: {e}", exc_info=True)
            return web.json_response({'error': '服务端解析失败，请稍后重试'}, status=500)

    async def extract(self, request: Request) -> Response:
        """统一全量提取 API（支持 X/Twitter 全媒体推文与 YouTube 多画质视频）

        GET /extract?url=...
        """
        try:
            url = request.query.get('url', '').strip()
            if not url:
                return web.json_response({'error': '缺少 url 参数'}, status=400)

            platform = detect_platform(url)
            if not platform:
                return web.json_response({'error': '请输入有效的 X/Twitter 推文或 YouTube 视频链接'}, status=400)

            logger.info(f"提取请求 [{platform}]: {url}")
            content = await self._extract_cached(url, platform, request.app[HTTP_SESSION_KEY])

            if content.get('type') == 'unknown':
                default_err = '未找到 YouTube 视频内容' if platform == 'youtube' else '未找到推文或媒体内容'
                return web.json_response({'error': content.get('error') or default_err},
                                         status=content.get('http_status', 404))

            tweet = content.get('tweet') or {}
            raw_media = content.get('media') or []

            encoded_original = quote(url, safe='')
            media_payload = []
            for item in raw_media:
                thumb = item.get('thumbnail') or (item.get('url') if item.get('kind') == 'photo' else '')
                entry = {
                    'index': item['index'],
                    'kind': item['kind'],  # video | gif | photo
                    'platform': platform,
                    'url': item.get('url', ''),
                    'thumbnail': self._proxify_media(thumb),
                    'download_url': f'/download?url={encoded_original}&index={item["index"]}',
                    'width': item.get('width', 0),
                    'height': item.get('height', 0),
                    'duration': item.get('duration', 0),
                    'ext': item.get('ext', 'mp4' if item['kind'] != 'photo' else 'jpg'),
                }
                if item.get('filesize'):
                    entry['filesize'] = item['filesize']
                if item.get('formats'):
                    entry['formats'] = item['formats']
                media_payload.append(entry)

            tweet_payload = {
                'id': tweet.get('id', ''),
                'author_name': tweet.get('author_name', ''),
                'author_handle': tweet.get('author_handle', ''),
                'author_avatar': self._proxify_media(tweet.get('author_avatar', '')),
                'created_at': tweet.get('created_at', ''),
                'raw_text': tweet.get('raw_text', ''),
                'original_url': url,
            }
            if tweet.get('title'):
                tweet_payload['title'] = tweet['title']
            if tweet.get('view_count'):
                tweet_payload['view_count'] = tweet['view_count']

            result = {
                'success': True,
                'platform': platform,
                'type': content['type'],  # video | photos | mixed | text
                'original_url': url,
                'tweet': tweet_payload,
                'media': media_payload,
            }
            if platform == 'youtube':
                result['formats'] = content.get('formats') or []

            # 向后兼容旧版 video / photos 字段（保障 iOS 快捷指令等老客户端不破坏）
            first_video = next((m for m in media_payload if m['kind'] in ('video', 'gif')), None)
            if first_video:
                result['video'] = {
                    'title': tweet_payload.get('title') or tweet_payload['raw_text'] or tweet_payload['author_name'] or '媒体视频',
                    'uploader': tweet_payload['author_handle'] or tweet_payload['author_name'],
                    'thumbnail': first_video['thumbnail'],
                    'url': first_video['url'],
                    'duration': first_video['duration'],
                    'width': first_video['width'],
                    'height': first_video['height'],
                }

            photo_items = [m for m in media_payload if m['kind'] == 'photo']
            if photo_items:
                result['photos'] = [
                    {
                        'url': p['url'],
                        'thumbnail': p['thumbnail'],
                        'width': p['width'],
                        'height': p['height'],
                    }
                    for p in photo_items
                ]

            return web.json_response(result)

        except Exception as e:
            logger.error(f"提取失败: {e}", exc_info=True)
            return web.json_response({'error': '服务端提取失败，请稍后重试'}, status=500)

    def _check_youtube_preflight(self, url: str, format_id: str) -> str | None:
        cached = self._cached_content(url) or {}
        media_list = cached.get('media') or []
        duration = media_list[0].get('duration') if media_list else None
        selected = next((
            fmt for fmt in cached.get('formats') or []
            if fmt.get('id') == format_id
        ), None)
        est_bytes = selected.get('filesize') if isinstance(selected, dict) else None
        return self.ytb_handler.check_preflight_limits(
            duration=duration,
            estimated_bytes=est_bytes,
        )

    async def _start_youtube_task(self, url: str, format_id: str):
        cached = self._cached_content(url) or {}
        selector = next((
            fmt.get('format_selector') for fmt in cached.get('formats') or []
            if fmt.get('id') == format_id
        ), None)
        return await self.ytb_handler.start_download_task(
            url=url, format_key=format_id, format_selector=selector,
        )

    async def ytb_start_download(self, request: Request) -> Response:
        """启动 YouTube 指定画质/音频的本地代理下载任务（POST /api/ytb/download）"""
        try:
            data = await request.json()
        except Exception:
            return web.json_response({'error': '无效的 JSON 请求体'}, status=400)

        url = (data.get('url') or '').strip()
        format_id = (data.get('format_id') or 'best').strip()
        if not url or not is_youtube_url(url):
            return web.json_response({'error': '请输入有效的 YouTube 视频链接'}, status=400)

        limit_err = self._check_youtube_preflight(url, format_id)
        if limit_err:
            return web.json_response({'error': limit_err}, status=413)

        task_id, future = await self._start_youtube_task(url, format_id)
        # 异步调用方通过状态接口获取失败原因。读取异常以避免重复的事件循环告警。
        future.add_done_callback(lambda done: None if done.cancelled() else done.exception())
        return web.json_response({'success': True, 'task_id': task_id})

    async def ytb_cancel_download(self, request: Request) -> Response:
        """主动取消进行中或排队中的 YouTube 下载任务并立即清理临时文件（POST /api/ytb/cancel/{task_id}）"""
        task_id = request.match_info.get('task_id', '').strip()
        if not _TASK_ID_RE.match(task_id):
            return web.json_response({'error': '无效的任务 ID'}, status=400)

        cancelled = self.ytb_handler.cancel_task(task_id)
        return web.json_response({'success': True, 'cancelled': cancelled})

    async def ytb_task_status(self, request: Request) -> Response:
        """查询 YouTube 本地代理下载进度（GET /api/ytb/status/{task_id}）"""
        task_id = request.match_info.get('task_id', '').strip()
        if not _TASK_ID_RE.match(task_id):
            return web.json_response({'error': '无效的任务 ID'}, status=400)

        status = self.ytb_handler.get_task_status(task_id)
        if not status:
            return web.json_response({'error': '任务不存在或已过期'}, status=404)
        return web.json_response(status)

    async def ytb_task_file(self, request: Request) -> web.StreamResponse:
        """流式回传合并完成的 YouTube 媒体文件并自动清理临时目录（GET /api/ytb/file/{task_id}）"""
        task_id = request.match_info.get('task_id', '').strip()
        if not _TASK_ID_RE.match(task_id):
            return web.Response(text='无效的任务 ID', status=400)

        task = self.ytb_handler.tasks.get(task_id)
        if not task:
            return web.Response(text='任务不存在或文件已清理', status=404)
        if task.get('status') != 'completed':
            return web.Response(text='媒体尚未准备完成', status=409)

        filepath = task.get('filepath')
        if not filepath or not os.path.isfile(filepath):
            self.ytb_handler.cleanup_task(task_id)
            return web.Response(text='临时文件不存在', status=404)

        try:
            return await _stream_youtube_file(request, task)
        finally:
            self.ytb_handler.cleanup_task(task_id)

    async def media_proxy(self, request: Request) -> Response:
        """白名单保护的封面/头像/图片代理（受控单跳白名单校验 + 体积上限 + 复用连接池）"""
        target = request.query.get('url', '').strip()
        if not target:
            return web.Response(text='缺少 url 参数', status=400)

        parsed = urlparse(target)
        host = (parsed.hostname or '').lower()
        if parsed.scheme not in ('http', 'https') or host not in ALLOWED_MEDIA_HOSTS:
            return web.Response(text='不支持的媒体域名', status=403)

        proxy = self.config.resolve_proxy(target)
        timeout = aiohttp.ClientTimeout(total=30, sock_connect=15, sock_read=20)
        referer = 'https://www.youtube.com/' if host in YOUTUBE_MEDIA_HOSTS else 'https://x.com/'
        headers = {
            'User-Agent': USER_AGENT,
            'Referer': referer,
        }
        session: aiohttp.ClientSession = request.app[HTTP_SESSION_KEY]
        try:
            current_url = target
            for _ in range(2):
                async with session.get(
                    current_url,
                    headers=headers,
                    proxy=proxy,
                    timeout=timeout,
                    allow_redirects=False,
                ) as upstream:
                    if upstream.status in (301, 302, 303, 307, 308):
                        loc = upstream.headers.get('Location', '')
                        next_url = urljoin(current_url, loc)
                        next_parsed = urlparse(next_url)
                        if (
                            next_parsed.scheme in ('http', 'https')
                            and (next_parsed.hostname or '').lower() in ALLOWED_MEDIA_HOSTS
                        ):
                            current_url = next_url
                            continue
                        return web.Response(text='不允许重定向到非白名单域名', status=403)

                    if upstream.status != 200:
                        return web.Response(status=upstream.status)
                    chunks = bytearray()
                    async for chunk in upstream.content.iter_chunked(65536):
                        chunks.extend(chunk)
                        if len(chunks) > MAX_PROXY_BYTES:
                            return web.Response(text='媒体体积超出限制', status=413)
                    return web.Response(
                        body=bytes(chunks),
                        headers={
                            'Content-Type': upstream.headers.get('Content-Type', 'image/jpeg'),
                            'Cache-Control': 'public, max-age=3600',
                        },
                    )
            return web.Response(status=502)
        except Exception as e:
            logger.warning(f"媒体代理加载失败: {e}")
            return web.Response(status=502)

    async def health(self, request: Request) -> Response:
        """健康检查"""
        return web.json_response({'status': 'ok'})

    async def public_config(self, request: Request) -> Response:
        """前端公开配置（不含任何敏感密钥）"""
        return web.json_response({
            'ios_shortcut_url': (self.config.ios_shortcut_url or '').strip(),
        })

    async def shortcut_file(self, request: Request) -> Response:
        """动态生成预填当前服务地址的 Apple 快捷指令 (.shortcut) 模板文件"""
        scheme = request.headers.get('X-Forwarded-Proto') or request.scheme
        host = request.headers.get('X-Forwarded-Host') or request.host
        base_url = f"{scheme}://{host}/download?url="
        clip_uuid = str(uuid.uuid4()).upper()
        http_uuid = str(uuid.uuid4()).upper()

        workflow = {
            'WFWorkflowClientVersion': '2302.0.4',
            'WFWorkflowMinimumClientVersion': 900,
            'WFWorkflowMinimumClientVersionString': '900',
            'WFWorkflowIcon': {
                'WFWorkflowIconStartColor': 255,
                'WFWorkflowIconGlyphNumber': 59722,
            },
            'WFWorkflowImportQuestions': [
                {
                    'ActionIndex': 1,
                    'Category': 'Parameter',
                    'DefaultValue': base_url,
                    'ParameterKey': 'WFURL',
                    'Text': '确认 XVideo 服务器下载地址',
                }
            ],
            'WFWorkflowInputContentItemClasses': [
                'WFURLContentItem',
                'WFStringContentItem',
            ],
            'WFWorkflowActions': [
                {
                    'WFWorkflowActionIdentifier': 'is.workflow.actions.getclipboard',
                    'WFWorkflowActionParameters': {'UUID': clip_uuid},
                },
                {
                    'WFWorkflowActionIdentifier': 'is.workflow.actions.downloadurl',
                    'WFWorkflowActionParameters': {
                        'UUID': http_uuid,
                        'WFHTTPMethod': 'GET',
                        'WFURL': {
                            'Value': {
                                'string': f'{base_url}\ufffc',
                                'attachmentsByRange': {
                                    f'{{{len(base_url)}, 1}}': {
                                        'Type': 'ActionOutput',
                                        'OutputUUID': clip_uuid,
                                        'OutputName': '剪贴板',
                                    }
                                },
                            },
                            'WFSerializationType': 'WFTextTokenString',
                        },
                    },
                },
                {
                    'WFWorkflowActionIdentifier': 'is.workflow.actions.savetocameraroll',
                    'WFWorkflowActionParameters': {
                        'WFInput': {
                            'Value': {
                                'Type': 'ActionOutput',
                                'OutputUUID': http_uuid,
                                'OutputName': 'URL 的内容',
                            },
                            'WFSerializationType': 'WFTextTokenAttachment',
                        }
                    },
                },
                {
                    'WFWorkflowActionIdentifier': 'is.workflow.actions.notification',
                    'WFWorkflowActionParameters': {
                        'WFNotificationActionTitle': 'XVideo',
                        'WFNotificationActionBody': '视频已保存到相册',
                    },
                },
            ],
        }

        payload = plistlib.dumps(workflow, fmt=plistlib.FMT_BINARY)
        return web.Response(
            body=payload,
            headers={
                'Content-Type': 'application/octet-stream',
                'Content-Disposition': 'attachment; filename="XVideo.shortcut"',
            },
        )

    @staticmethod
    def _compute_asset_version() -> str:
        """基于静态资源内容生成短哈希，发版升级后自动刷新浏览器缓存"""
        digest = hashlib.sha256()
        for name in ('style.css', 'effects.js', 'app.js'):
            p = STATIC_DIR / name
            if p.is_file():
                digest.update(p.read_bytes())
        return digest.hexdigest()[:10]

    @staticmethod
    def _request_origin(request: Request) -> str:
        """安全推导当前请求对外公开的协议与域名（供 canonical / sitemap / robots 使用）"""
        raw_scheme = (request.headers.get('X-Forwarded-Proto') or request.scheme or 'http').split(',')[0].strip().lower()
        scheme = raw_scheme if raw_scheme in ('http', 'https') else 'http'
        raw_host = (request.headers.get('X-Forwarded-Host') or request.host or 'localhost').split(',')[0].strip()
        safe_host = re.sub(r'[^A-Za-z0-9._:\-\[\]]', '', raw_host) or 'localhost'
        return f'{scheme}://{safe_host}'

    async def index(self, request: Request) -> Response:
        """Web 首页（注入动态 canonical 与静态资源版本哈希，防止升级后旧 JS 缓存错配）"""
        index_file = STATIC_DIR / 'index.html'
        if index_file.exists():
            origin = self._request_origin(request)
            asset_v = getattr(self, '_asset_version', None) or self._compute_asset_version()
            self._asset_version = asset_v
            html = (
                index_file.read_text(encoding='utf-8')
                .replace('{{ORIGIN}}', origin)
                .replace('{{ASSET_V}}', asset_v)
            )
            return web.Response(
                text=html,
                content_type='text/html',
                headers={'Cache-Control': 'no-cache, must-revalidate'},
            )
        return web.Response(text='前端文件未找到', status=404)

    async def robots_txt(self, request: Request) -> Response:
        """搜索引擎爬虫规则（放行首页收录，屏蔽 API 接口）"""
        origin = self._request_origin(request)
        body = (
            'User-agent: *\n'
            'Allow: /\n'
            'Disallow: /extract\n'
            'Disallow: /parse\n'
            'Disallow: /download\n'
            'Disallow: /api/\n'
            'Disallow: /media-proxy\n'
            f'Sitemap: {origin}/sitemap.xml\n'
        )
        return web.Response(
            text=body,
            content_type='text/plain',
            headers={'Cache-Control': 'public, max-age=3600'},
        )

    async def sitemap_xml(self, request: Request) -> Response:
        """动态站点地图（适配 Google / Bing / 百度等主流搜索引擎）"""
        origin = self._request_origin(request)
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            '  <url>\n'
            f'    <loc>{origin}/</loc>\n'
            '    <changefreq>weekly</changefreq>\n'
            '    <priority>1.0</priority>\n'
            '  </url>\n'
            '</urlset>\n'
        )
        return web.Response(
            text=xml,
            content_type='application/xml',
            headers={'Cache-Control': 'public, max-age=3600'},
        )

    async def download(self, request: Request) -> web.StreamResponse:
        """流式代理下载任意媒体（X 视频 / 实况动图 / 高清原图 + YouTube 视频/音频）

        GET /download?url=...&index=0[&format_id=best]
        """
        url = request.query.get('url', '').strip()
        if not url:
            return web.Response(text='缺少 url 参数', status=400)

        platform = detect_platform(url)
        if not platform:
            return web.Response(text='无效的链接，仅支持 X/Twitter 与 YouTube', status=400)

        # YouTube 同步流式下载分支（兼容 Apple 快捷指令、curl 与直接链接调用）
        if platform == 'youtube':
            format_id = request.query.get('format_id', 'best').strip() or 'best'
            limit_err = self._check_youtube_preflight(url, format_id)
            if limit_err:
                return web.Response(text=limit_err, status=413)
            task_id, fut = await self._start_youtube_task(url, format_id)
            try:
                done_task = await fut
                filepath = done_task.get('filepath')
                if not filepath or not os.path.isfile(filepath):
                    return web.Response(text='下载失败：未找到媒体文件', status=500)

                return await _stream_youtube_file(request, done_task)
            except DownloadLimitExceededError as e:
                return web.Response(text=str(e), status=413)
            except DownloadCancelledError:
                return web.Response(text='已取消下载', status=499)
            except Exception as e:
                logger.error(f"YouTube 同步流式下载失败: {e}")
                return web.Response(text=str(e) or 'YouTube 下载失败，请稍后重试', status=502)
            finally:
                self.ytb_handler.cleanup_task(task_id)

        raw_index = request.query.get('index', '0').strip()
        if not raw_index.isdigit():
            return web.Response(text='无效的 index 参数', status=400)
        media_index = int(raw_index)

        try:
            session: aiohttp.ClientSession = request.app[HTTP_SESSION_KEY]
            content = await self._extract_cached(url, platform, session)
            media_items = content.get('media') or []
            if not media_items:
                return web.Response(text='未找到可下载的媒体内容', status=404)
            if media_index >= len(media_items):
                return web.Response(text='媒体索引超出范围', status=404)

            target_item = media_items[media_index]
            tweet = content.get('tweet') or {}
            title = tweet.get('raw_text') or tweet.get('author_name') or 'xvideo'
            ext = target_item.get('ext') or ('jpg' if target_item.get('kind') == 'photo' else 'mp4')
            suffix = f'_{media_index + 1}' if len(media_items) > 1 else ''
            disposition = _build_content_disposition(title=title, ext=ext, fallback='xvideo', suffix=suffix)

            direct_url = target_item.get('url') or ''
            default_mime = 'image/jpeg' if target_item.get('kind') == 'photo' else 'video/mp4'

            # 优先流式直连代理（复用连接池，支持视频 MP4、实况动图 MP4 和高清原图）
            if direct_url and '.m3u8' not in direct_url:
                proxy = self.config.resolve_proxy(direct_url)
                logger.info(f"流式代理下载 [{target_item.get('kind')}#{media_index}]: {direct_url}")
                timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=60)
                headers = {
                    'User-Agent': USER_AGENT,
                    'Referer': 'https://x.com/',
                }
                max_bytes = self.ytb_handler.max_download_bytes
                async with session.get(direct_url, headers=headers, proxy=proxy, timeout=timeout) as upstream:
                    if upstream.status == 200:
                        raw_cl = upstream.headers.get('Content-Length')
                        if max_bytes > 0 and raw_cl and raw_cl.isdigit() and int(raw_cl) > max_bytes:
                            return web.Response(
                                text=f'媒体体积超过服务器限制（上限 {self.config.max_download_size_mb} MB）',
                                status=413,
                            )
                        resp_headers = {
                            'Content-Disposition': disposition,
                            'Content-Type': upstream.headers.get('Content-Type', default_mime),
                            'X-Accel-Buffering': 'no',
                        }
                        if raw_cl:
                            resp_headers['Content-Length'] = raw_cl
                        stream_resp = web.StreamResponse(status=200, headers=resp_headers)
                        await stream_resp.prepare(request)
                        transferred = 0
                        async for chunk in upstream.content.iter_chunked(65536):
                            transferred += len(chunk)
                            if max_bytes > 0 and transferred > max_bytes:
                                logger.warning(f"流式代理下载超过体积上限 ({self.config.max_download_size_mb} MB)，已中止")
                                break
                            await stream_resp.write(chunk)
                        await stream_resp.write_eof()
                        return stream_resp
                    logger.warning(f"直链下载返回状态码 {upstream.status}")

            # 图片类媒体直链失败时不回退 yt-dlp，直接返回 502
            if target_item.get('kind') == 'photo':
                return web.Response(text='图片下载失败，请稍后重试', status=502)

            # HLS 或直链不可用时，先将视频下载到临时文件。
            with tempfile.TemporaryDirectory() as tmp_dir:
                video = await self.handler.download_video(
                    url, Path(tmp_dir) / 'video.mp4', index=target_item.get('source_index', media_index),
                )
                if not video:
                    return web.Response(text='下载失败：未找到视频文件', status=500)
                ext = video.suffix.lstrip('.')
                disposition = _build_content_disposition(title, ext, suffix=suffix)
                mime = {'webm': 'video/webm', 'mkv': 'video/x-matroska'}.get(ext, 'video/mp4')
                return await _stream_file(request, video, disposition, mime)

        except Exception as e:
            logger.error(f"下载失败: {e}", exc_info=True)
            return web.Response(text='下载失败，请稍后重试', status=500)

    def cleanup_all(self) -> None:
        """退出时清理所有残余 YouTube 临时目录与线程池"""
        for tid in list(self.ytb_handler.tasks):
            self.ytb_handler.cleanup_task(tid)
        self.ytb_handler.executor.shutdown(wait=False)
        self.ytb_handler.extract_executor.shutdown(wait=False, cancel_futures=True)


def create_rate_limit_middleware(limit_per_minute: int, trust_proxy: bool = False):
    """基于客户端 IP 的滑动窗口限流中间件（防转发头伪造 + 定期清理空桶）"""
    buckets: dict[str, deque[float]] = defaultdict(deque)
    protected_paths = {'/parse', '/extract', '/api/ytb/download'}

    @web.middleware
    async def rate_limit_middleware(request: Request, handler):
        if request.path in protected_paths and limit_per_minute > 0:
            if trust_proxy:
                client_ip = (
                    request.headers.get('X-Real-IP')
                    or (request.headers.get('X-Forwarded-For', '').split(',')[0].strip())
                    or request.remote
                    or 'unknown'
                )
            else:
                client_ip = request.remote or 'unknown'

            now = time.monotonic()
            window = buckets[client_ip]
            while window and now - window[0] >= 60.0:
                window.popleft()
            if len(window) >= limit_per_minute:
                return web.json_response(
                    {'error': '请求过于频繁，请稍后再试'},
                    status=429
                )
            window.append(now)

            if len(buckets) > 2000:
                stale = [k for k, v in buckets.items() if not v or now - v[-1] >= 60.0]
                for k in stale:
                    buckets.pop(k, None)
        return await handler(request)

    return rate_limit_middleware


async def _periodic_cleanup_loop(api: VideoAPI, interval: float = CLEANUP_INTERVAL_SECONDS) -> None:
    """后台定时清理超时未领取的孤儿临时目录，避免无人访问时占盘"""
    try:
        while True:
            await asyncio.sleep(interval)
            cleaned = api.ytb_handler.cleanup_expired_tasks()
            if cleaned:
                logger.info(f"后台定时清理已移除 {cleaned} 个过期下载任务")
    except asyncio.CancelledError:
        return


async def _init_http_session(app: web.Application) -> None:
    connector = aiohttp.TCPConnector(limit=50, ttl_dns_cache=300)
    app[HTTP_SESSION_KEY] = aiohttp.ClientSession(connector=connector)
    api = app.get(VIDEO_API_KEY)
    if isinstance(api, VideoAPI):
        removed = api.ytb_handler.cleanup_stale_temp_dirs()
        if removed:
            logger.info(f"启动时已清理 {removed} 个历史残留临时目录")
        app[CLEANUP_TASK_KEY] = asyncio.create_task(_periodic_cleanup_loop(api))


async def _close_http_session(app: web.Application) -> None:
    cleanup_task = app.get(CLEANUP_TASK_KEY)
    if cleanup_task and not cleanup_task.done():
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass
    session = app.get(HTTP_SESSION_KEY)
    if session and not session.closed:
        await session.close()
    api = app.get(VIDEO_API_KEY)
    if isinstance(api, VideoAPI):
        api.cleanup_all()


def create_app(config: Config | None = None, *, stats_path: Path | None = None) -> web.Application:
    """创建 aiohttp 应用"""
    api = VideoAPI(config=config)

    app = web.Application(
        middlewares=[
            create_rate_limit_middleware(
                api.config.rate_limit_per_minute,
                trust_proxy=api.config.trust_proxy,
            ),
            usage_middleware(stats_path or DEFAULT_STATS_PATH),
        ]
    )
    app[VIDEO_API_KEY] = api
    app.on_startup.append(_init_http_session)
    app.on_cleanup.append(_close_http_session)
    app.router.add_get('/', api.index)
    app.router.add_post('/parse', api.parse)
    app.router.add_get('/extract', api.extract)
    app.router.add_get('/health', api.health)
    app.router.add_get('/download', api.download)
    app.router.add_post('/api/ytb/download', api.ytb_start_download)
    app.router.add_post('/api/ytb/cancel/{task_id}', api.ytb_cancel_download)
    app.router.add_get('/api/ytb/status/{task_id}', api.ytb_task_status)
    app.router.add_get('/api/ytb/file/{task_id}', api.ytb_task_file)
    app.router.add_get('/media-proxy', api.media_proxy)
    app.router.add_get('/api/config', api.public_config)
    app.router.add_get('/shortcut', api.shortcut_file)
    app.router.add_get('/robots.txt', api.robots_txt)
    app.router.add_get('/sitemap.xml', api.sitemap_xml)
    app.router.add_static('/static', path=str(STATIC_DIR), name='static')

    return app


def main():
    """启动服务器"""
    os.chdir(Path(__file__).resolve().parent)
    parser = argparse.ArgumentParser(description="X / YouTube 视频与媒体解析 API 服务")
    parser.add_argument('--host', default='0.0.0.0', help='监听地址')
    parser.add_argument('--port', type=int, default=4202, help='监听端口')
    args = parser.parse_args()

    config = Config()
    logging.basicConfig(
        level=config.log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    )
    if config.resolve_proxy():
        logger.info("媒体代理来源为 %s", "PROXY_URL" if config.proxy_url.strip() else "环境变量或系统静态代理")
    else:
        logger.info("未检测到媒体代理。使用 PAC 规则时，请在 .env 配置 PROXY_URL 后重启。")
    app = create_app(config)
    web.run_app(app, host=args.host, port=args.port)


if __name__ == '__main__':
    main()
