# tests/test_youtube_handler.py
import os
import tempfile
import threading
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp.test_utils import TestClient, TestServer

from config import Config
from handlers.youtube_handler import YouTubeHandler
from server import VIDEO_API_KEY, create_app


@pytest.mark.asyncio
@pytest.mark.parametrize('message, status, hint', [
    ('Unable to download API page: Connection reset by peer', 502, 'PAC'),
    ('Read timed out', 504, '超时'),
    ('Unable to download API page: HTTP Error 429', 502, '429'),
    ('Video unavailable', 404, '不可用'),
])
async def test_youtube_extract_error_and_retry(message, status, hint):
    url = 'https://www.youtube.com/watch?v=gafxvq0C-JQ&t=151s'
    app = create_app(Config())
    with patch('config.getproxies', return_value={}), patch('handlers.youtube_handler.yt_dlp.YoutubeDL') as factory:
        extract = factory.return_value.__enter__.return_value.extract_info
        extract.side_effect = [RuntimeError(message), {'title': 'Retry', 'id': 'gafxvq0C-JQ'}]
        async with TestClient(TestServer(app)) as client:
            response = await client.get('/extract', params={'url': url})
            assert response.status == status
            assert hint in (await response.json())['error']
            assert url not in app[VIDEO_API_KEY]._extract_cache
            retry = await client.get('/extract', params={'url': url})
            assert retry.status == 200
            assert (await retry.json())['tweet']['title'] == 'Retry'


@pytest.mark.asyncio
async def test_parse_deadline_and_worker_cleanup(monkeypatch, tmp_path):
    proxy = 'http://127.0.0.1:1087'
    env = tmp_path / '.env'
    env.write_text(f'PROXY_URL={proxy}\n')
    monkeypatch.setenv('HTTPS_PROXY', 'http://localhost:1234')
    app = create_app(Config(_env_file=env, youtube_cookie='SID=test'))
    handler = app[VIDEO_API_KEY].ytb_handler
    handler.EXTRACT_TIMEOUT_SECONDS = 0.25
    release = threading.Event()
    url = 'https://www.youtube.com/watch?v=gafxvq0C-JQ&t=151s'
    with patch('handlers.youtube_handler.yt_dlp.YoutubeDL') as factory:
        def stall(*args, **kwargs):
            release.wait(3)

        factory.return_value.__enter__.return_value.extract_info.side_effect = stall
        async with TestClient(TestServer(app)) as client:
            try:
                response = await client.post('/parse', json={'url': url})
                assert response.status == 504
                error = (await response.json())['error']
                assert '超时' in error and 'PROXY_URL' in error and 'PAC' not in error
                opts = factory.call_args.args[0]
                assert opts['proxy'] == proxy and opts['extractor_retries'] == 1
                cookie = Path(opts['cookiefile'])
                assert cookie.exists()
            finally:
                release.set()
                handler.extract_executor.shutdown(wait=True)
            assert not cookie.exists()


def test_aggregate_formats_prioritizes_h264_mp4_and_estimates_size():
    """测试画质聚合：1080p 优先选 H.264 MP4，保留 4K 档位并叠加音频体积估算"""
    raw_formats = [
        {
            "format_id": "140",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "abr": 128,
            "filesize": 3_000_000,
        },
        {
            "format_id": "399",
            "ext": "mp4",
            "vcodec": "av01.0.08M.08",
            "acodec": "none",
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "tbr": 1500,
            "filesize": 25_000_000,
        },
        {
            "format_id": "137",
            "ext": "mp4",
            "vcodec": "avc1.640028",
            "acodec": "none",
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "tbr": 2400,
            "filesize": 40_000_000,
        },
        {
            "format_id": "313",
            "ext": "webm",
            "vcodec": "vp9",
            "acodec": "none",
            "width": 3840,
            "height": 2160,
            "fps": 60,
            "tbr": 12000,
            "filesize": 150_000_000,
        },
    ]

    curated = YouTubeHandler.aggregate_formats(raw_formats, duration=180, has_ffmpeg=True)
    ids = [c["id"] for c in curated]
    assert ids == ["best", "2160p", "1080p", "audio_m4a", "audio_mp3"]

    fmt_1080 = next(c for c in curated if c["id"] == "1080p")
    # 1080p 应优先选择 H.264 的 137 而非 AV1 的 399，且体积 = 40MB + 3MB
    assert fmt_1080["format_selector"].startswith("137+140/")
    assert fmt_1080["filesize"] == 43_000_000

    fmt_4k = next(c for c in curated if c["id"] == "2160p")
    assert "60fps" in fmt_4k["label"]
    assert fmt_4k["filesize"] == 153_000_000


def test_aggregate_formats_vertical_shorts_resolution():
    """测试竖屏 9:16 YouTube Shorts (1080x1920) 按短边识别为 1080p 而非 1920p"""
    raw_formats = [
        {
            "format_id": "140",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "abr": 128,
            "filesize": 500_000,
        },
        {
            "format_id": "137",
            "ext": "mp4",
            "vcodec": "avc1.640028",
            "acodec": "none",
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "filesize": 8_000_000,
        },
    ]
    curated = YouTubeHandler.aggregate_formats(raw_formats, duration=30, has_ffmpeg=True)
    assert any(c["id"] == "1080p" for c in curated)


def test_config_proxy_and_youtube_cookie():
    """测试统一代理优先级与 YouTube Cookie 临时 Netscape 文件生成"""
    cfg = Config(
        _env_file=None,
        proxy_url="127.0.0.1:1087",
        youtube_cookie="SID=abc; __Secure-1PSID=xyz",
    )
    assert cfg.resolve_proxy("https://www.youtube.com") == "http://127.0.0.1:1087"

    cookie_path, is_temp = cfg.get_youtube_cookie_file()
    assert cookie_path is not None and is_temp is True
    try:
        text = Path(cookie_path).read_text(encoding="utf-8")
        assert ".youtube.com" in text
        assert "SID\tabc" in text
        assert "__Secure-1PSID\txyz" in text
    finally:
        if os.path.exists(cookie_path):
            os.remove(cookie_path)


@pytest.mark.asyncio
async def test_youtube_extract_and_task_file_lifecycle():
    """测试 /extract YouTube 响应结构、任务状态查询以及 /api/ytb/file 流式下载后自动清理临时目录"""
    config = Config(_env_file=None, rate_limit_per_minute=30)
    app = create_app(config=config)
    api = app[VIDEO_API_KEY]

    mock_ytb_content = {
        "type": "video",
        "platform": "youtube",
        "tweet": {
            "id": "dQw4w9WgXcQ",
            "author_name": "Rick Astley",
            "author_handle": "RickAstley",
            "author_avatar": "https://yt3.ggpht.com/avatar.jpg",
            "created_at": "20091025",
            "raw_text": "Never Gonna Give You Up\n\nOfficial Music Video",
            "title": "Never Gonna Give You Up",
            "view_count": 1500000000,
            "original_url": "https://youtu.be/dQw4w9WgXcQ",
        },
        "formats": [
            {
                "id": "best",
                "format_selector": "bestvideo+bestaudio/best",
                "label": "最佳画质 · 1080p HD (~45.0 MB)",
                "short_label": "最佳 (1080p HD)",
                "kind": "video",
                "ext": "mp4",
                "width": 1920,
                "height": 1080,
                "fps": 30,
                "filesize": 47185920,
            }
        ],
        "media": [
            {
                "index": 0,
                "kind": "video",
                "platform": "youtube",
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                "width": 1920,
                "height": 1080,
                "duration": 212.0,
                "filesize": 47185920,
                "ext": "mp4",
            }
        ],
    }

    mock_ytb_content["media"][0]["formats"] = mock_ytb_content["formats"]
    async with TestClient(TestServer(app)) as client:
        with patch.object(api.ytb_handler, "extract_youtube_info", new=AsyncMock(return_value=mock_ytb_content)):
            resp = await client.get("/extract?url=https://youtu.be/dQw4w9WgXcQ")
            assert resp.status == 200
            body = await resp.json()
            assert body["platform"] == "youtube"
            assert body["tweet"]["title"] == "Never Gonna Give You Up"
            assert len(body["formats"]) == 1
            assert body["media"][0]["thumbnail"].startswith("/media-proxy?url=")

        # 校验非白名单媒体代理被 403 拦截
        bad_proxy = await client.get("/media-proxy?url=https://evil.example.com/a.jpg")
        assert bad_proxy.status == 403

        # 模拟一个已完成合并的临时文件任务，验证流式取回后临时目录自动删除
        tmp_dir = tempfile.mkdtemp(prefix="xvideo_ytb_test_")
        tmp_mp4 = Path(tmp_dir) / "output.mp4"
        tmp_mp4.write_bytes(b"fake-mp4-binary-payload")
        fake_tid = "a" * 32
        api.ytb_handler.tasks[fake_tid] = {
            "task_id": fake_tid,
            "url": "https://youtu.be/dQw4w9WgXcQ",
            "status": "completed",
            "phase": "completed",
            "percent": 100.0,
            "speed_text": "5.0 MB/s",
            "downloaded_bytes": 23,
            "total_bytes": 23,
            "eta": 0,
            "filepath": str(tmp_mp4),
            "filename": "output.mp4",
            "title": "测试 YouTube 视频",
            "ext": "mp4",
            "content_type": "video/mp4",
            "error": None,
            "updated_at": 999999999.0,
            "tmp_dir": tmp_dir,
        }

        st_resp = await client.get(f"/api/ytb/status/{fake_tid}")
        assert st_resp.status == 200
        st_json = await st_resp.json()
        assert st_json["status"] == "completed"

        dl_resp = await client.get(f"/api/ytb/file/{fake_tid}")
        assert dl_resp.status == 200
        payload = await dl_resp.read()
        assert payload == b"fake-mp4-binary-payload"
        assert "UTF-8''" in dl_resp.headers.get("Content-Disposition", "")

        # 流式回传结束后应立即清理临时目录与内存任务记录
        assert fake_tid not in api.ytb_handler.tasks
        assert not os.path.exists(tmp_dir)


@pytest.mark.parametrize('has_ffmpeg', [True, False])
def test_no_formats_keeps_automatic_choice_only(has_ffmpeg):
    formats = YouTubeHandler.aggregate_formats([], has_ffmpeg=has_ffmpeg)
    assert [item['id'] for item in formats] == ['best']
    assert ('bestaudio' in formats[0]['format_selector']) == has_ffmpeg


@pytest.mark.asyncio
async def test_download_endpoints_share_selector_and_cleanup(tmp_path):
    import asyncio
    import time

    url = 'https://youtu.be/dQw4w9WgXcQ'
    app = create_app(Config())
    api = app[VIDEO_API_KEY]
    formats = [{'id': '720p', 'format_selector': '22'}]
    api._extract_cache[url] = (time.monotonic(), {'formats': formats})
    output = tmp_path / 'clip.mp4'
    output.write_bytes(b'video')
    task_id = 'a' * 32
    future = asyncio.get_running_loop().create_future()
    future.set_result({'filepath': str(output), 'title': '测试视频'})
    start = AsyncMock(return_value=(task_id, future))
    params = {'url': url, 'format_id': '720p'}
    api.ytb_handler.start_download_task = start
    async with TestClient(TestServer(app)) as client:
        response = await client.post('/api/ytb/download', json=params)
        assert (await response.json())['task_id'] == task_id
        start.assert_awaited_with(url=url, format_key='720p', format_selector='22')
        api._extract_cache[url] = (time.monotonic() - api.CACHE_TTL_SECONDS, {'formats': formats})
        with patch.object(api.ytb_handler, 'cleanup_task') as cleanup:
            response = await client.get('/download', params=params)
            assert await response.read() == b'video'
            assert response.headers['Content-Type'] == 'video/mp4'
            cleanup.assert_called_once_with(task_id)
        start.assert_awaited_with(url=url, format_key='720p', format_selector=None)


@pytest.mark.asyncio
async def test_download_progress_and_final_file():
    handler = YouTubeHandler(Config())
    stages = []

    def simulate_download(url, download):
        options = factory.call_args.args[0]
        progress = options['progress_hooks'][0]
        for _ in range(2):
            progress({'status': 'downloading', 'downloaded_bytes': 512, 'total_bytes': 1024, 'speed': 1024})
            state = next(iter(handler.tasks.values()))
            stages.append((state['phase'], state['speed_text']))
            progress({'status': 'finished'})
        options['postprocessor_hooks'][0]({'status': 'started'})
        assert state['phase'] == 'merging'
        Path(options['outtmpl'].replace('%(ext)s', 'mp4')).write_bytes(b'mp4')
        return {'title': '测试'}

    try:
        with patch('handlers.youtube_handler.yt_dlp.YoutubeDL') as factory:
            factory.return_value.__enter__.return_value.extract_info.side_effect = simulate_download
            task_id, future = await handler.start_download_task('https://youtu.be/dQw4w9WgXcQ')
            task = await future
        assert stages == [('downloading_video', '1 KB/s'), ('downloading_audio', '1 KB/s')]
        status = handler.get_task_status(task_id)
        assert status['filename'] == 'output.mp4'
        assert status['status'] == 'completed'
        assert status['total_bytes'] == 3
        path = Path(task['filepath'])
        handler.cleanup_task(task_id)
        assert not path.parent.exists()
    finally:
        for task_id in list(handler.tasks):
            handler.cleanup_task(task_id)
        handler.executor.shutdown()


def test_direct_track_preferred_over_estimated_hls_size():
    shared = dict(ext='mp4', vcodec='av01', acodec='none', width=2880, height=2160, fps=60)
    formats = [
        dict(shared, format_id='628', protocol='m3u8_native', tbr=20000),
        dict(shared, format_id='401', protocol='https', tbr=4900, filesize=908266476),
        dict(format_id='140', vcodec='none', acodec='aac', ext='m4a', filesize=23952510),
    ]
    best, video, *_ = YouTubeHandler.aggregate_formats(formats, duration=1480)
    assert video['format_selector'].startswith('401+140/')
    assert best['filesize'] == video['filesize'] == 932218986


@pytest.mark.asyncio
@pytest.mark.parametrize('outcome, attempts', [
    ('resume', 2), ('forbidden', 2), ('initial403', 1), ('rate_limit', 1), ('unmerged', 1),
])
async def test_transfer_recovery_and_cleanup(outcome, attempts):
    handler = YouTubeHandler(Config())
    directories = []

    def download_media(url, download):
        opts = factory.call_args.args[0]
        assert 'extractor_args' not in opts and 'http_chunk_size' not in opts
        assert opts['continuedl'] and not opts['skip_unavailable_fragments']
        folder = Path(opts['outtmpl']).parent
        directories.append(folder)
        partial = folder / 'output.f401.mp4.part'
        if outcome == 'unmerged':
            (folder / 'output.f401.mp4').write_bytes(b'video only')
            return {}
        if outcome == 'resume' and len(directories) > 1:
            assert partial.read_bytes() == b'partial'
            (folder / 'output.mp4').write_bytes(b'complete')
            return {'title': 'mp4'}
        if outcome != 'initial403':
            partial.write_bytes(b'partial')
            opts['progress_hooks'][0]({'status': 'downloading', 'downloaded_bytes': 7, 'total_bytes': 700})
        if outcome == 'rate_limit':
            raise RuntimeError('HTTP Error 429: Too Many Requests')
        raise RuntimeError('ERROR: unable to download video data: HTTP Error 403: Forbidden')

    try:
        with patch('handlers.youtube_handler.yt_dlp.YoutubeDL') as factory, patch('handlers.youtube_handler.time.sleep'):
            factory.return_value.__enter__.return_value.extract_info.side_effect = download_media
            task_id, future = await handler.start_download_task('https://youtu.be/abcdefghijk')
            if outcome == 'resume':
                task = await future
                assert Path(task['filepath']).read_bytes() == b'complete'
                assert handler.get_task_status(task_id)['status'] == 'completed'
            else:
                with pytest.raises(RuntimeError):
                    await future
                status = handler.get_task_status(task_id)
                assert status['status'] == 'error'
                assert not directories[0].exists()
                if outcome != 'unmerged':
                    assert ('429' if outcome == 'rate_limit' else '403') in status['error']
            assert len(directories) == attempts
            assert len(set(directories)) == 1
    finally:
        for task_id in list(handler.tasks):
            handler.cleanup_task(task_id)
        handler.executor.shutdown()


@pytest.mark.asyncio
async def test_youtube_cancel_endpoint_aborts_and_cleans_temp_dir():
    import threading

    started = threading.Event()
    allow_next = threading.Event()
    created_dirs: list[Path] = []

    def simulate_slow_download(url, download):
        options = factory.call_args.args[0]
        progress = options['progress_hooks'][0]
        tmp_dir = Path(options['outtmpl']).parent
        created_dirs.append(tmp_dir)
        (tmp_dir / 'partial.mp4').write_bytes(b'partial')
        progress({'status': 'downloading', 'downloaded_bytes': 128, 'total_bytes': 1024, 'speed': 128})
        started.set()
        allow_next.wait(timeout=3)
        # 下一次进度回调应立刻触发 DownloadCancelledError
        progress({'status': 'downloading', 'downloaded_bytes': 256, 'total_bytes': 1024, 'speed': 128})
        return {'title': 'cancelled'}

    app = create_app(Config(_env_file=None, rate_limit_per_minute=20))
    api = app[VIDEO_API_KEY]
    with patch('handlers.youtube_handler.yt_dlp.YoutubeDL') as factory:
        factory.return_value.__enter__.return_value.extract_info.side_effect = simulate_slow_download
        async with TestClient(TestServer(app)) as client:
            resp = await client.post('/api/ytb/download', json={'url': 'https://youtu.be/dQw4w9WgXcQ'})
            assert resp.status == 200
            task_id = (await resp.json())['task_id']
            assert started.wait(timeout=3)

            cancel_resp = await client.post(f'/api/ytb/cancel/{task_id}')
            assert cancel_resp.status == 200
            assert (await cancel_resp.json())['cancelled'] is True
            allow_next.set()

            # 等待后台线程响应取消并清盘
            for _ in range(30):
                if created_dirs and not created_dirs[0].exists():
                    break
                await __import__('asyncio').sleep(0.05)

            assert created_dirs and not created_dirs[0].exists()
            st_resp = await client.get(f'/api/ytb/status/{task_id}')
            assert st_resp.status == 200
            assert (await st_resp.json())['status'] == 'cancelled'


@pytest.mark.asyncio
async def test_youtube_duration_and_size_limits_reject_and_abort():
    import time

    url = 'https://youtu.be/dQw4w9WgXcQ'
    cfg = Config(_env_file=None, rate_limit_per_minute=20, max_video_duration_seconds=600, max_download_size_mb=10)
    app = create_app(cfg)
    api = app[VIDEO_API_KEY]

    # 1. 下载前缓存命中：时长超限直接 413
    api._extract_cache[url] = (
        time.monotonic(),
        {'media': [{'duration': 3600}], 'formats': [{'id': '720p', 'filesize': 1024}]},
    )
    async with TestClient(TestServer(app)) as client:
        r1 = await client.post('/api/ytb/download', json={'url': url, 'format_id': '720p'})
        assert r1.status == 413
        assert '时长' in (await r1.json())['error']

        # 2. 下载前缓存命中：预估体积超限直接 413
        api._extract_cache[url] = (
            time.monotonic(),
            {'media': [{'duration': 120}], 'formats': [{'id': '1080p', 'filesize': 25 * 1024 * 1024}]},
        )
        r2 = await client.post('/api/ytb/download', json={'url': url, 'format_id': '1080p'})
        assert r2.status == 413
        assert '体积' in (await r2.json())['error']

    # 3. 下载中实时熔断：progress_hook 报告超过 10 MB 立即中止并删除临时目录
    handler = YouTubeHandler(cfg)
    created_dirs: list[Path] = []

    def simulate_oversized(u, download):
        options = factory.call_args.args[0]
        tmp_dir = Path(options['outtmpl']).parent
        created_dirs.append(tmp_dir)
        options['progress_hooks'][0]({
            'status': 'downloading',
            'downloaded_bytes': 11 * 1024 * 1024,
            'total_bytes': 20 * 1024 * 1024,
            'speed': 1024,
        })
        return {'title': 'too_big'}

    try:
        with patch('handlers.youtube_handler.yt_dlp.YoutubeDL') as factory:
            factory.return_value.__enter__.return_value.extract_info.side_effect = simulate_oversized
            tid, fut = await handler.start_download_task(url)
            with pytest.raises(RuntimeError, match='体积超过'):
                await fut
            assert created_dirs and not created_dirs[0].exists()
            assert handler.get_task_status(tid)['status'] == 'error'
    finally:
        for tid in list(handler.tasks):
            handler.cleanup_task(tid)
        handler.executor.shutdown()


def test_cleanup_stale_temp_dirs_removes_only_expired_orphans():
    import os
    import tempfile
    import time

    handler = YouTubeHandler(Config(_env_file=None))
    stale_dir = Path(tempfile.mkdtemp(prefix='xvideo_ytb_test_stale_'))
    fresh_dir = Path(tempfile.mkdtemp(prefix='xvideo_ytb_test_fresh_'))
    try:
        old_ts = time.time() - 3600
        os.utime(stale_dir, (old_ts, old_ts))
        removed = handler.cleanup_stale_temp_dirs(max_age_seconds=1800)
        assert removed >= 1
        assert not stale_dir.exists()
        assert fresh_dir.exists()
    finally:
        import shutil
        shutil.rmtree(stale_dir, ignore_errors=True)
        shutil.rmtree(fresh_dir, ignore_errors=True)
        handler.executor.shutdown()
