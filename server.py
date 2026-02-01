#!/usr/bin/env python3
"""
X 视频下载网站

提供 Web 界面和 API 服务
"""
import logging
import argparse
from pathlib import Path

from aiohttp import web
from aiohttp.web import Request, Response
import aiohttp

from config import Config
from handlers.link_handler import LinkHandler

# 静态文件目录
STATIC_DIR = Path(__file__).parent / 'static'


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class VideoAPI:
    """视频解析 API"""

    def __init__(self):
        self.config = Config()
        self.handler = LinkHandler(self.config)

    async def parse(self, request: Request) -> Response:
        """解析视频 API

        POST /parse
        Body: {"url": "https://x.com/user/status/123456"}
        """
        try:
            data = await request.json()
            url = data.get('url', '')

            if not url:
                return web.json_response(
                    {'error': '缺少 url 参数'},
                    status=400
                )

            logger.info(f"解析请求: {url}")

            # 解析视频
            video_info = await self.handler.parse_x_video(url)

            if not video_info:
                return web.json_response(
                    {'error': '未找到视频'},
                    status=404
                )

            return web.json_response({
                'success': True,
                'data': {
                    'title': video_info.title,
                    'duration': video_info.duration,
                    'width': video_info.width,
                    'height': video_info.height,
                    'url': video_info.url,
                    'original_url': url
                }
            })

        except Exception as e:
            logger.error(f"解析失败: {e}", exc_info=True)
            return web.json_response(
                {'error': str(e)},
                status=500
            )

    async def extract(self, request: Request) -> Response:
        """提取内容 API（支持图片）

        GET /extract?url=https://x.com/user/status/123456
        """
        try:
            url = request.query.get('url', '')

            if not url:
                return web.json_response(
                    {'error': '缺少 url 参数'},
                    status=400
                )

            logger.info(f"提取请求: {url}")

            # 提取内容
            content = await self.handler.extract_x_content(url)

            if content['type'] == 'unknown':
                return web.json_response(
                    {'error': '未找到媒体内容'},
                    status=404
                )

            result = {
                'success': True,
                'type': content['type'],
                'original_url': url
            }

            if content['type'] == 'video':
                item = content['items'][0]
                # 从 yt-dlp 返回的数据中提取视频直链
                video_url = None

                # 优先从 formats 获取最佳视频 URL
                formats = item.get('formats', [])
                if formats:
                    # 选择有视频流的最佳格式
                    best_format = None
                    for f in formats:
                        vcodec = f.get('vcodec', 'none')
                        if vcodec and vcodec != 'none':
                            height = f.get('height', 0)
                            if best_format is None or height > best_format.get('height', 0):
                                best_format = f
                    if best_format:
                        video_url = best_format.get('url')

                # 如果没有找到，尝试直接从 url 字段获取
                if not video_url:
                    video_url = item.get('url')

                result['video'] = {
                    'title': item.get('title', ''),
                    'url': video_url or item.get('webpage_url', ''),
                    'duration': item.get('duration', 0),
                    'width': item.get('width', 0),
                    'height': item.get('height', 0)
                }
            elif content['type'] == 'photos':
                result['photos'] = [
                    {'url': photo.url, 'width': photo.width, 'height': photo.height}
                    for photo in content['items']
                ]

            return web.json_response(result)

        except Exception as e:
            logger.error(f"提取失败: {e}", exc_info=True)
            return web.json_response(
                {'error': str(e)},
                status=500
            )

    async def health(self, request: Request) -> Response:
        """健康检查"""
        return web.json_response({'status': 'ok'})

    async def index(self, request: Request) -> Response:
        """Web 首页"""
        index_file = STATIC_DIR / 'index.html'
        if index_file.exists():
            return web.Response(text=index_file.read_text(encoding='utf-8'), content_type='text/html')
        return web.Response(text='前端文件未找到', status=404)

    async def download(self, request: Request) -> Response:
        """代理下载视频

        GET /download?url=https://x.com/user/status/123
        """
        url = request.query.get('url', '')

        if not url:
            return web.Response(text='缺少 url 参数', status=400)

        try:
            import yt_dlp
            import tempfile
            import asyncio
            from pathlib import Path

            # 获取标题作为文件名
            content = await self.handler.extract_x_content(url)
            if content['type'] == 'unknown':
                return web.Response(text='未找到媒体内容', status=404)

            title = 'video'
            if content['type'] == 'video':
                title = content['items'][0].get('title', 'video')

            # 清理文件名
            filename = ''.join(c for c in title if c.isalnum() or c in (' ', '-', '_')).strip()
            filename = filename[:50] + '.mp4'

            # 创建临时目录
            tmp_dir = tempfile.mkdtemp()
            tmp_path = tmp_dir + '/video.%(ext)s'

            # 配置 yt-dlp 下载选项
            ydl_opts = {
                'quiet': True,
                'no_warnings': True,
                'proxy': '',
                'outtmpl': tmp_path,
                'format': 'bestvideo+bestaudio/best',
                'merge_output_format': 'mp4',
            }

            # 添加 cookie 支持
            cookie_file = None
            if self.config:
                cookie_file = self.config.get_twitter_cookie_file()
                if cookie_file:
                    ydl_opts['cookiefile'] = cookie_file

            try:
                # 使用 yt-dlp 下载视频
                loop = asyncio.get_event_loop()
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    await loop.run_in_executor(None, ydl.download, [url])

                # 查找下载的文件（可能是 mp4 或其他格式）
                downloaded_file = None
                for f in Path(tmp_dir).iterdir():
                    if f.is_file() and f.suffix in ['.mp4', '.webm', '.mkv']:
                        downloaded_file = f
                        break

                if not downloaded_file:
                    # 列出所有文件用于调试
                    files = list(Path(tmp_dir).iterdir())
                    logger.error(f"No video file found in {tmp_dir}. Files: {[str(f) for f in files]}")
                    return web.Response(text='下载失败：未找到视频文件', status=500)

                # 读取下载的文件
                video_data = downloaded_file.read_bytes()

                # 返回文件
                response = web.Response(
                    body=video_data,
                    headers={
                        'Content-Disposition': f'attachment; filename="{filename}"',
                        'Content-Type': 'video/mp4',
                    }
                )
                return response

            finally:
                # 清理临时目录
                try:
                    import shutil
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                except:
                    pass
                # 清理 cookie 文件
                if cookie_file:
                    try:
                        import os
                        os.remove(cookie_file)
                    except:
                        pass

        except Exception as e:
            logger.error(f"下载失败: {e}", exc_info=True)
            return web.Response(text=f'下载失败: {str(e)}', status=500)


def create_app() -> web.Application:
    """创建 aiohttp 应用"""
    api = VideoAPI()

    app = web.Application()
    # API 路由
    app.router.add_get('/', api.index)
    app.router.add_post('/parse', api.parse)
    app.router.add_get('/extract', api.extract)
    app.router.add_get('/health', api.health)
    app.router.add_get('/download', api.download)

    # 静态文件路由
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
    logger.info(f"   GET    /parse   - 解析视频 (JSON Body)")
    logger.info(f"   GET    /extract - 提取内容 (URL 参数)")
    logger.info(f"   GET    /download - 代理下载视频")
    logger.info(f"   GET    /health  - 健康检查")

    app = create_app()
    web.run_app(app, host=args.host, port=args.port)


if __name__ == '__main__':
    main()
