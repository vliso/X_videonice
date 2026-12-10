#!/usr/bin/env python3
"""
X 视频与媒体下载网站

提供 Web 界面、全量推文解析、媒体封面代理和流式下载 API 服务
"""
import argparse
import asyncio
import logging
import os
import plistlib
import shutil
import tempfile
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import getproxies

import aiohttp
from aiohttp import web
from aiohttp.web import Request, Response

from config import Config
from handlers.link_handler import LinkHandler
from utils.validators import is_x_video_url

# 静态文件目录
STATIC_DIR = Path(__file__).parent / 'static'

# 仅允许代理的 Twitter/X 官方媒体域名（防 SSRF）
ALLOWED_MEDIA_HOSTS = {
    'pbs.twimg.com',
    'video.twimg.com',
    'abs.twimg.com',
    'ton.twimg.com',
}

# 单张代理图片/封面体积上限（防内存 DoS）
MAX_PROXY_BYTES = 15 * 1024 * 1024

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class VideoAPI:
    """视频与媒体解析 API"""

    CACHE_TTL_SECONDS = 180
    CACHE_MAX_SIZE = 128

    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self.handler = LinkHandler(self.config)
        self._extract_cache: dict[str, tuple[float, dict]] = {}

    async def _extract_cached(self, url: str, session: aiohttp.ClientSession | None = None) -> dict:
        """带短 TTL 缓存的全量推文解析，避免 /extract 后立即 /download 重复请求 X API"""
        now = time.monotonic()
        cached = self._extract_cache.get(url)
        if cached and now - cached[0] < self.CACHE_TTL_SECONDS:
            return cached[1]

        content = await self.handler.extract_full_tweet(url, session=session)
        if content.get('type') != 'unknown':
            if len(self._extract_cache) >= self.CACHE_MAX_SIZE:
                oldest_key = min(self._extract_cache, key=lambda k: self._extract_cache[k][0])
                self._extract_cache.pop(oldest_key, None)
            self._extract_cache[url] = (now, content)
        return content

    @staticmethod
    def _select_best_video_format(formats: list[dict]) -> dict | None:
        return LinkHandler.select_best_video_format(formats)

    @staticmethod
    def _get_system_proxy(target_url: str) -> str | None:
        """获取环境变量或 Windows 系统代理"""
        proxies = getproxies()
        if not proxies:
            return None
        scheme = 'https' if target_url.startswith('https://') else 'http'
        proxy = proxies.get(scheme) or proxies.get('http') or proxies.get('all')
        if proxy and '://' not in proxy:
            proxy = f'http://{proxy}'
        return proxy

    @staticmethod
    def _proxify_media(url: str) -> str:
        """将 Twitter 封面/头像包装为本地代理地址，保证浏览器稳定加载"""
        if not url:
            return ''
        return f'/media-proxy?url={quote(url, safe="")}'

    async def parse(self, request: Request) -> Response:
        """解析视频 API（POST /parse）"""
        try:
            data = await request.json()
            url = data.get('url', '')

            if not url:
                return web.json_response({'error': '缺少 url 参数'}, status=400)

            logger.info(f"解析请求: {url}")
            video_info = await self.handler.parse_x_video(url)
            if not video_info:
                return web.json_response({'error': '未找到视频'}, status=404)

            return web.json_response({
                'success': True,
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
        """全量提取推文 API（支持多视频、实况动图、高清多图与推文原格式正文）

        GET /extract?url=https://x.com/user/status/123456
        """
        try:
            url = request.query.get('url', '').strip()
            if not url:
                return web.json_response({'error': '缺少 url 参数'}, status=400)

            if not is_x_video_url(url):
                return web.json_response({'error': '无效的 X/Twitter 推文链接'}, status=400)

            logger.info(f"提取请求: {url}")
            content = await self._extract_cached(url, session=request.app.get('http_session'))

            if content.get('type') == 'unknown':
                return web.json_response({'error': '未找到推文或媒体内容'}, status=404)

            tweet = content.get('tweet') or {}
            raw_media = content.get('media') or []

            encoded_original = quote(url, safe='')
            media_payload = []
            for item in raw_media:
                thumb = item.get('thumbnail') or (item.get('url') if item.get('kind') == 'photo' else '')
                media_payload.append({
                    'index': item['index'],
                    'kind': item['kind'],  # video | gif | photo
                    'url': item.get('url', ''),
                    'thumbnail': self._proxify_media(thumb),
                    'download_url': f'/download?url={encoded_original}&index={item["index"]}',
                    'width': item.get('width', 0),
                    'height': item.get('height', 0),
                    'duration': item.get('duration', 0),
                    'ext': item.get('ext', 'mp4' if item['kind'] != 'photo' else 'jpg'),
                })

            tweet_payload = {
                'id': tweet.get('id', ''),
                'author_name': tweet.get('author_name', ''),
                'author_handle': tweet.get('author_handle', ''),
                'author_avatar': self._proxify_media(tweet.get('author_avatar', '')),
                'created_at': tweet.get('created_at', ''),
                'raw_text': tweet.get('raw_text', ''),
                'original_url': url,
            }

            result = {
                'success': True,
                'type': content['type'],  # video | photos | mixed | text
                'original_url': url,
                'tweet': tweet_payload,
                'media': media_payload,
            }

            # 向后兼容旧版 video / photos 字段（保障 iOS 快捷指令等老客户端不破坏）
            first_video = next((m for m in media_payload if m['kind'] in ('video', 'gif')), None)
            if first_video:
                result['video'] = {
                    'title': tweet_payload['raw_text'] or tweet_payload['author_name'] or 'X 视频',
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

    async def media_proxy(self, request: Request) -> Response:
        """白名单保护的封面/头像/图片代理（禁重定向 + 体积上限 + 复用连接池）"""
        target = request.query.get('url', '').strip()
        if not target:
            return web.Response(text='缺少 url 参数', status=400)

        parsed = urlparse(target)
        if parsed.scheme not in ('http', 'https') or (parsed.hostname or '').lower() not in ALLOWED_MEDIA_HOSTS:
            return web.Response(text='不支持的媒体域名', status=403)

        proxy = self._get_system_proxy(target)
        timeout = aiohttp.ClientTimeout(total=30, sock_connect=15, sock_read=20)
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
            'Referer': 'https://x.com/',
        }
        session: aiohttp.ClientSession = request.app['http_session']
        try:
            async with session.get(
                target,
                headers=headers,
                proxy=proxy,
                timeout=timeout,
                allow_redirects=False,
            ) as upstream:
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

    async def index(self, request: Request) -> Response:
        """Web 首页"""
        index_file = STATIC_DIR / 'index.html'
        if index_file.exists():
            return web.Response(text=index_file.read_text(encoding='utf-8'), content_type='text/html')
        return web.Response(text='前端文件未找到', status=404)

    async def download(self, request: Request) -> Response:
        """流式代理下载任意媒体（视频 / 实况动图 / 高清原图）

        GET /download?url=https://x.com/user/status/123&index=0
        """
        url = request.query.get('url', '').strip()
        if not url:
            return web.Response(text='缺少 url 参数', status=400)

        if not is_x_video_url(url):
            return web.Response(text='无效的 X/Twitter 推文链接', status=400)

        raw_index = request.query.get('index', '0').strip()
        if not raw_index.isdigit():
            return web.Response(text='无效的 index 参数', status=400)
        media_index = int(raw_index)

        try:
            session: aiohttp.ClientSession = request.app['http_session']
            content = await self._extract_cached(url, session=session)
            media_items = content.get('media') or []
            if not media_items:
                return web.Response(text='未找到可下载的媒体内容', status=404)
            if media_index >= len(media_items):
                return web.Response(text='媒体索引超出范围', status=404)

            target_item = media_items[media_index]
            tweet = content.get('tweet') or {}
            title = (tweet.get('raw_text') or tweet.get('author_name') or 'xvideo').splitlines()[0]
            ext = target_item.get('ext') or ('jpg' if target_item.get('kind') == 'photo' else 'mp4')
            suffix = f'_{media_index + 1}' if len(media_items) > 1 else ''

            safe_title = ''.join(c for c in title if c.isalnum() or c in (' ', '-', '_')).strip()
            utf8_filename = f"{(safe_title[:45] or 'xvideo')}{suffix}.{ext}"
            ascii_title = ''.join(c for c in safe_title if c.isascii()).strip()
            ascii_filename = f"{(ascii_title[:45] or 'xvideo')}{suffix}.{ext}"
            disposition = f'attachment; filename="{ascii_filename}"; filename*=UTF-8\'\'{quote(utf8_filename)}'

            direct_url = target_item.get('url') or ''
            default_mime = 'image/jpeg' if target_item.get('kind') == 'photo' else 'video/mp4'

            # 优先流式直连代理（复用连接池，支持视频 MP4、实况动图 MP4 和高清原图）
            if direct_url and '.m3u8' not in direct_url:
                proxy = self._get_system_proxy(direct_url)
                logger.info(f"流式代理下载 [{target_item.get('kind')}#{media_index}]: {direct_url}")
                timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=60)
                headers = {
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
                    'Referer': 'https://x.com/',
                }
                async with session.get(direct_url, headers=headers, proxy=proxy, timeout=timeout) as upstream:
                    if upstream.status == 200:
                        resp_headers = {
                            'Content-Disposition': disposition,
                            'Content-Type': upstream.headers.get('Content-Type', default_mime),
                        }
                        if upstream.headers.get('Content-Length'):
                            resp_headers['Content-Length'] = upstream.headers['Content-Length']
                        stream_resp = web.StreamResponse(status=200, headers=resp_headers)
                        await stream_resp.prepare(request)
                        async for chunk in upstream.content.iter_chunked(65536):
                            await stream_resp.write(chunk)
                        await stream_resp.write_eof()
                        return stream_resp
                    logger.warning(f"直链下载返回状态码 {upstream.status}")

            # 图片类媒体直链失败时不回退 yt-dlp，直接返回 502
            if target_item.get('kind') == 'photo':
                return web.Response(text='图片下载失败，请稍后重试', status=502)

            # 回退：当推文仅有 HLS 流时使用 yt-dlp 按索引并发分片下载并流式分块输出
            import yt_dlp

            tmp_dir = tempfile.mkdtemp()
            tmp_path = tmp_dir + '/video.%(ext)s'
            ydl_opts = {
                'quiet': True,
                'no_warnings': True,
                'outtmpl': tmp_path,
                'format': 'best[ext=mp4]/bestvideo+bestaudio/best',
                'merge_output_format': 'mp4',
                'playlist_items': str(media_index + 1),
                'concurrent_fragment_downloads': 8,
            }

            cookie_file = None
            if self.config:
                cookie_file = self.config.get_twitter_cookie_file()
                if cookie_file:
                    ydl_opts['cookiefile'] = cookie_file

            try:
                loop = asyncio.get_running_loop()
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    await loop.run_in_executor(None, ydl.download, [url])

                downloaded_file = None
                for f in Path(tmp_dir).iterdir():
                    if f.is_file() and f.suffix in ('.mp4', '.webm', '.mkv'):
                        downloaded_file = f
                        break

                if not downloaded_file:
                    return web.Response(text='下载失败：未找到视频文件', status=500)

                stream_resp = web.StreamResponse(
                    status=200,
                    headers={
                        'Content-Disposition': disposition,
                        'Content-Type': 'video/mp4',
                        'Content-Length': str(downloaded_file.stat().st_size),
                    }
                )
                await stream_resp.prepare(request)
                with downloaded_file.open('rb') as f:
                    while chunk := f.read(65536):
                        await stream_resp.write(chunk)
                await stream_resp.write_eof()
                return stream_resp
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                if cookie_file:
                    try:
                        os.remove(cookie_file)
                    except OSError:
                        pass

        except Exception as e:
            logger.error(f"下载失败: {e}", exc_info=True)
            return web.Response(text='下载失败，请稍后重试', status=500)


def create_rate_limit_middleware(limit_per_minute: int, trust_proxy: bool = False):
    """基于客户端 IP 的滑动窗口限流中间件（防转发头伪造 + 定期清理空桶）"""
    buckets: dict[str, deque[float]] = defaultdict(deque)
    protected_paths = {'/parse', '/extract'}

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


async def _init_http_session(app: web.Application) -> None:
    connector = aiohttp.TCPConnector(limit=50, ttl_dns_cache=300)
    app['http_session'] = aiohttp.ClientSession(connector=connector)


async def _close_http_session(app: web.Application) -> None:
    session = app.get('http_session')
    if session and not session.closed:
        await session.close()


def create_app(config: Config | None = None) -> web.Application:
    """创建 aiohttp 应用"""
    api = VideoAPI(config=config)

    app = web.Application(
        middlewares=[
            create_rate_limit_middleware(
                api.config.rate_limit_per_minute,
                trust_proxy=api.config.trust_proxy,
            )
        ]
    )
    app.on_startup.append(_init_http_session)
    app.on_cleanup.append(_close_http_session)
    app.router.add_get('/', api.index)
    app.router.add_post('/parse', api.parse)
    app.router.add_get('/extract', api.extract)
    app.router.add_get('/health', api.health)
    app.router.add_get('/download', api.download)
    app.router.add_get('/media-proxy', api.media_proxy)
    app.router.add_get('/api/config', api.public_config)
    app.router.add_get('/shortcut', api.shortcut_file)
    app.router.add_static('/static', path=str(STATIC_DIR), name='static')

    return app


def main():
    """启动服务器"""
    parser = argparse.ArgumentParser(description="X 视频解析 API 服务")
    parser.add_argument('--host', default='0.0.0.0', help='监听地址')
    parser.add_argument('--port', type=int, default=8080, help='监听端口')
    args = parser.parse_args()

    logger.info(f"🚀 启动服务: http://{args.host}:{args.port}")
    logger.info(f"🌐 Web 界面: http://{args.host}:{args.port}/")
    logger.info(f"📝 API 端点:")
    logger.info(f"   POST   /parse       - 解析视频 (JSON Body)")
    logger.info(f"   GET    /extract     - 全量提取推文与媒体")
    logger.info(f"   GET    /download    - 按索引流式代理下载媒体")
    logger.info(f"   GET    /media-proxy - 封面/图片代理")
    logger.info(f"   GET    /health      - 健康检查")

    app = create_app()
    web.run_app(app, host=args.host, port=args.port)


if __name__ == '__main__':
    main()
