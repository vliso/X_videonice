from utils.validators import (
    detect_platform,
    extract_tweet_id,
    extract_youtube_id,
    is_x_video_url,
    is_youtube_url,
)


def test_valid_x_url():
    """测试有效的 X 链接"""
    assert is_x_video_url("https://x.com/user/status/123456789") is True
    assert is_x_video_url("https://www.x.com/user/status/123456789") is True
    assert is_x_video_url("https://mobile.x.com/user/status/123456789") is True
    assert is_x_video_url("https://twitter.com/user/status/123456789") is True
    assert is_x_video_url("https://mobile.twitter.com/user/status/123456789") is True
    assert is_x_video_url("https://x.com/user/status/123456789/video/1") is True


def test_invalid_x_url():
    """测试无效的链接"""
    assert is_x_video_url("https://youtube.com/watch?v=123") is False
    assert is_x_video_url("https://example.com") is False
    assert is_x_video_url("not a url") is False
    assert is_x_video_url("https://x.com/home") is False
    assert is_x_video_url("https://x.com/user/status/invalid") is False
    assert is_x_video_url("ftp://x.com/user/status/123") is False


def test_extract_tweet_id():
    """测试提取推文 ID"""
    assert extract_tweet_id("https://x.com/user/status/123456789") == "123456789"
    assert extract_tweet_id("https://twitter.com/user/status/987654321") == "987654321"
    assert extract_tweet_id("https://x.com/user/status/123456789/video/1") == "123456789"


def test_extract_tweet_id_invalid():
    """测试无效链接返回 None"""
    assert extract_tweet_id("https://youtube.com/watch?v=123") is None
    assert extract_tweet_id("not a url") is None


def test_valid_youtube_urls():
    """测试各类有效 YouTube 视频 / Shorts / 直播 / 短链"""
    assert extract_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://music.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://youtu.be/dQw4w9WgXcQ?si=abc") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share") == "dQw4w9WgXcQ"
    assert extract_youtube_id("https://www.youtube.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert is_youtube_url("https://youtu.be/dQw4w9WgXcQ") is True


def test_invalid_youtube_urls():
    """测试非单视频页或非法 ID 的 YouTube 链接"""
    assert is_youtube_url("https://www.youtube.com/") is False
    assert is_youtube_url("https://www.youtube.com/@GoogleDevelopers") is False
    assert is_youtube_url("https://youtu.be/too_short") is False
    assert is_youtube_url("ftp://youtu.be/dQw4w9WgXcQ") is False


def test_detect_platform():
    """测试双平台统一判别"""
    assert detect_platform("https://x.com/user/status/123456789") == "x"
    assert detect_platform("https://youtu.be/dQw4w9WgXcQ") == "youtube"
    assert detect_platform("https://example.com/video") is None
