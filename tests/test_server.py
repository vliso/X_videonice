import pytest
from aiohttp.test_utils import TestClient, TestServer
from unittest.mock import AsyncMock, patch

from config import Config
from handlers.link_handler import LinkHandler
from server import create_app


def test_select_best_video_format_prefers_progressive_mp4():
    """测试优先选择渐进式 MP4 而非 HLS 分片流"""
    formats = [
        {"format_id": "hls-405", "ext": "mp4", "protocol": "m3u8_native", "height": 720, "vcodec": "avc1", "acodec": "none", "tbr": 405, "url": "https://video.twimg.com/a.m3u8"},
        {"format_id": "http-832", "ext": "mp4", "protocol": "https", "height": 360, "vcodec": None, "acodec": None, "tbr": 832, "url": "https://video.twimg.com/360.mp4"},
        {"format_id": "http-2176", "ext": "mp4", "protocol": "https", "height": 720, "vcodec": None, "acodec": None, "tbr": 2176, "url": "https://video.twimg.com/720.mp4"},
    ]
    best = LinkHandler.select_best_video_format(formats)
    assert best is not None
    assert best["format_id"] == "http-2176"
    assert best["url"] == "https://video.twimg.com/720.mp4"


@pytest.mark.asyncio
async def test_health_and_extract_endpoints():
    """测试 /health、/extract 参数校验与正常返回"""
    config = Config(_env_file=None, rate_limit_per_minute=20)
    app = create_app(config=config)

    async with TestClient(TestServer(app)) as client:
        resp = await client.get("/health")
        assert resp.status == 200
        assert await resp.json() == {"status": "ok"}

        # 缺少 url
        resp = await client.get("/extract")
        assert resp.status == 400

        # 非法域名
        resp = await client.get("/extract?url=https://example.com/status/1")
        assert resp.status == 400

        # 合法链接（mock 全量解析：混合视频 + 实况动图 + 原图 + 原格式正文）
        mock_content = {
            "type": "mixed",
            "tweet": {
                "id": "123456",
                "author_name": "测试作者",
                "author_handle": "tester",
                "author_avatar": "https://pbs.twimg.com/avatar.jpg",
                "created_at": "2026-12-10",
                "raw_text": "第一行\n\n第二行 #测试",
                "original_url": "https://x.com/user/status/123456",
            },
            "media": [
                {
                    "index": 0,
                    "kind": "video",
                    "url": "https://video.twimg.com/demo.mp4",
                    "thumbnail": "https://pbs.twimg.com/thumb.jpg",
                    "width": 1280,
                    "height": 720,
                    "duration": 12.5,
                    "ext": "mp4",
                },
                {
                    "index": 1,
                    "kind": "gif",
                    "url": "https://video.twimg.com/live.mp4",
                    "thumbnail": "https://pbs.twimg.com/live.jpg",
                    "width": 720,
                    "height": 720,
                    "duration": 3.0,
                    "ext": "mp4",
                },
                {
                    "index": 2,
                    "kind": "photo",
                    "url": "https://pbs.twimg.com/media/abc.jpg?name=orig",
                    "thumbnail": "https://pbs.twimg.com/media/abc.jpg",
                    "width": 1440,
                    "height": 1920,
                    "duration": 0,
                    "ext": "jpg",
                },
            ],
        }
        with patch.object(LinkHandler, "extract_full_tweet", AsyncMock(return_value=mock_content)):
            resp = await client.get("/extract?url=https://x.com/user/status/123456")
            assert resp.status == 200
            data = await resp.json()
            assert data["success"] is True
            assert data["type"] == "mixed"
            assert data["tweet"]["raw_text"] == "第一行\n\n第二行 #测试"
            assert len(data["media"]) == 3
            assert data["media"][0]["thumbnail"].startswith("/media-proxy?url=")
            assert data["media"][1]["kind"] == "gif"
            assert data["media"][2]["kind"] == "photo"
            assert data["video"]["url"] == "https://video.twimg.com/demo.mp4"
            assert resp.headers["X-Site-Parses"] == "1"
            cached = await client.get("/extract?url=https://x.com/user/status/123456")
            assert cached.headers["X-Site-Parses"] == "2"
            page = await (await client.get("/")).text()
            assert 'id="site-parses">2<' in page

        # /media-proxy 只接受允许的媒体域名
        bad_proxy = await client.get("/media-proxy?url=https://example.com/evil.jpg")
        assert bad_proxy.status == 403

        # /download 非法 index 校验（负数/非数字返回 400）
        bad_idx = await client.get("/download?url=https://x.com/user/status/123456&index=-1")
        assert bad_idx.status == 400
        bad_idx2 = await client.get("/download?url=https://x.com/user/status/123456&index=abc")
        assert bad_idx2.status == 400

        # /download 越界 index 返回 404
        with patch.object(LinkHandler, "extract_full_tweet", AsyncMock(return_value=mock_content)):
            oob_idx = await client.get("/download?url=https://x.com/user/status/123456&index=99")
            assert oob_idx.status == 404


def test_infer_photo_ext():
    """测试 PNG / WebP / JPG 原图真实扩展名推断"""
    assert LinkHandler._infer_photo_ext("https://pbs.twimg.com/media/abc?format=png&name=orig") == "png"
    assert LinkHandler._infer_photo_ext("https://pbs.twimg.com/media/abc.webp?name=orig") == "webp"
    assert LinkHandler._infer_photo_ext("https://pbs.twimg.com/media/abc.jpeg") == "jpg"
    assert LinkHandler._infer_photo_ext("https://pbs.twimg.com/media/abc") == "jpg"


@pytest.mark.asyncio
async def test_rate_limit_enforced():
    """测试 API 限流中间件生效，且默认不信任伪造的 X-Forwarded-For"""
    config = Config(_env_file=None, rate_limit_per_minute=2, trust_proxy=False)
    app = create_app(config=config)

    async with TestClient(TestServer(app)) as client:
        r1 = await client.get("/extract", headers={"X-Forwarded-For": "1.1.1.1"})
        r2 = await client.get("/extract", headers={"X-Forwarded-For": "2.2.2.2"})
        r3 = await client.get("/extract", headers={"X-Forwarded-For": "3.3.3.3"})
        assert r1.status == 400
        assert r2.status == 400
        assert r3.status == 429


@pytest.mark.asyncio
async def test_hls_fallback_streams_actual_file_and_cleans_up():
    from server import VIDEO_API_KEY

    app = create_app(Config())
    api = app[VIDEO_API_KEY]
    content = {
        'type': 'video',
        'tweet': {'raw_text': 'sample'},
        'media': [{'index': 0, 'source_index': 2, 'kind': 'video', 'url': 'https://video.twimg.com/x.m3u8'}],
    }
    api.handler.extract_full_tweet = AsyncMock(return_value=content)

    async def fake_download(url, output, *, index):
        path = output.with_suffix('.webm')
        path.write_bytes(b'video-data')
        return path

    api.handler.download_video = AsyncMock(side_effect=fake_download)
    async with TestClient(TestServer(app)) as client:
        response = await client.get('/download', params={'url': 'https://x.com/user/status/123'})
        assert await response.read() == b'video-data'
        assert response.headers['Content-Type'] == 'video/webm'
        assert 'sample.webm' in response.headers['Content-Disposition']
        call = api.handler.download_video.await_args
        assert call.kwargs['index'] == 2
        assert not call.args[1].parent.exists()


@pytest.mark.asyncio
async def test_seo_endpoints_and_asset_cache_busting():
    """测试首页防缓存错配版本哈希、动态 canonical、robots.txt 与 sitemap.xml"""
    config = Config(_env_file=None, rate_limit_per_minute=20)
    app = create_app(config=config)
    headers = {'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': 'x.vsve.cn'}
    async with TestClient(TestServer(app)) as client:
        home = await client.get('/', headers=headers)
        assert home.status == 200
        assert 'no-cache' in home.headers.get('Cache-Control', '')
        html = await home.text()
        assert 'https://x.vsve.cn/' in html
        assert '{{ORIGIN}}' not in html
        assert '{{ASSET_V}}' not in html
        assert '/static/app.js?v=' in html
        assert 'application/ld+json' in html

        robots = await client.get('/robots.txt', headers=headers)
        assert robots.status == 200
        robots_text = await robots.text()
        assert 'Disallow: /extract' in robots_text
        assert 'Sitemap: https://x.vsve.cn/sitemap.xml' in robots_text

        sitemap = await client.get('/sitemap.xml', headers=headers)
        assert sitemap.status == 200
        assert '<loc>https://x.vsve.cn/</loc>' in await sitemap.text()
