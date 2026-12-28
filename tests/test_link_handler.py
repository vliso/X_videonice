# tests/test_link_handler.py
import pytest
from handlers.link_handler import LinkHandler
from unittest.mock import AsyncMock, patch


@pytest.mark.asyncio
async def test_parse_x_video_success():
    """测试成功解析 X 视频"""
    handler = LinkHandler()

    mock_result = {
        "url": "https://video.twimg.com/test.mp4",
        "title": "Test Video",
        "duration": 60,
        "width": 1920,
        "height": 1080,
    }

    with patch.object(handler, "_extract_info", AsyncMock(return_value=mock_result)):
        result = await handler.parse_x_video("https://x.com/user/status/123456789")

        assert result.url == "https://video.twimg.com/test.mp4"
        assert result.title == "Test Video"
        assert result.duration == 60
        assert result.width == 1920
        assert result.height == 1080


@pytest.mark.asyncio
async def test_parse_x_video_no_video():
    """测试推文无视频"""
    handler = LinkHandler()

    with patch.object(handler, "_extract_info", AsyncMock(return_value=None)):
        result = await handler.parse_x_video("https://x.com/user/status/123456789")

        assert result is None


@pytest.mark.asyncio
async def test_parse_x_video_invalid_url():
    """测试无效 URL"""
    handler = LinkHandler()
    result = await handler.parse_x_video("https://youtube.com/watch?v=123")

    assert result is None


@pytest.mark.asyncio
async def test_multi_video_skips_empty_entries_without_index_gaps():
    handler = LinkHandler()
    entries = [None, {'title': 'empty'}, {'url': 'https://video.twimg.com/test.mp4'}]
    with patch.object(handler, '_extract_info', AsyncMock(return_value={'entries': entries})):
        content = await handler._extract_via_ytdlp_multi('https://x.com/user/status/123')
    assert [item['index'] for item in content['media']] == [0]
    assert content['media'][0]['source_index'] == 2


@pytest.mark.asyncio
async def test_download_uses_proxy_index_and_actual_extension(tmp_path):
    from config import Config

    handler = LinkHandler(Config(proxy_url='http://localhost:1234'))
    output = tmp_path / 'video.mp4'
    with patch('handlers.link_handler.yt_dlp.YoutubeDL') as ydl:
        ydl.return_value.__enter__.return_value.download.side_effect = lambda urls: output.with_suffix('.webm').touch()
        result = await handler.download_video('https://x.com/user/status/123', output, index=1)
    assert result == output.with_suffix('.webm')
    options = ydl.call_args.args[0]
    assert options['playlist_items'] == '2'
    assert options['proxy'] == 'http://localhost:1234'

@pytest.mark.asyncio
@pytest.mark.parametrize("tweet_id", ["2137439307753525654", "999"])
async def test_vx_fallback_after_fx_miss(tweet_id):
    from unittest.mock import MagicMock

    handler = LinkHandler()
    url = "https://x.com/paluyyds/status/2137439307753525654?5F=_Ui9gb_vVWe7dbSCF3I&s=20"
    handler._fetch_via_fxtwitter = AsyncMock(return_value=None)
    handler._extract_via_ytdlp_multi = AsyncMock(return_value={"type": "unknown"})
    session = MagicMock(closed=False)
    response = session.get.return_value.__aenter__.return_value
    response.status = 200
    response.json = AsyncMock(return_value={
        "tweetID": tweet_id,
        "media_extended": [
            {"type": "video", "url": f"https://video.twimg.com/{i}.mp4",
             "duration_millis": 4016, "size": {"width": 960, "height": 540}}
            for i in range(4)
        ],
    })
    result = await handler.extract_full_tweet(url, session)
    if tweet_id == "999":
        handler._extract_via_ytdlp_multi.assert_awaited_once_with(url)
    else:
        handler._extract_via_ytdlp_multi.assert_not_awaited()
        assert [m["index"] for m in result["media"]] == list(range(4))
        assert result["media"][0]["duration"] == 4.016
        assert result["media"][0]["width"] == 960
