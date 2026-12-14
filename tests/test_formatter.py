from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from config import Config
from handlers.message_handler import MessageHandler
from utils.formatter import format_media_message


def test_mixed_media_message():
    content = {
        'tweet': {'author_name': '作者', 'author_handle': 'user', 'raw_text': '第一行\n\n#标签'},
        'media': [
            {'index': 0, 'kind': 'video', 'width': 1920, 'height': 1080, 'url': 'https://example.org/a.mp4'},
            {'index': 1, 'kind': 'gif', 'url': 'https://example.org/b.mp4'},
            {'index': 2, 'kind': 'photo', 'url': 'https://example.org/c.jpg'},
        ],
    }
    message = format_media_message(content)
    assert '作者 (@user)' in message
    assert '第一行\n\n#标签' in message
    assert '1. 🎬 视频 (1920x1080)' in message
    assert '2. 🎞️ 实况动图' in message
    assert '3. 🖼️ 原图' in message
    assert all(item['url'] in message for item in content['media'])


def test_text_only_message():
    assert format_media_message({'tweet': {'raw_text': '正文'}}) == '正文'


def test_missing_content_message():
    assert '未找到' in format_media_message({'type': 'unknown', 'tweet': None})


def test_message_length_bound():
    media = [{'index': 0, 'kind': 'video', 'url': 'x' * 4100}]
    assert len(format_media_message({'media': media})) == 4000


@pytest.mark.asyncio
@pytest.mark.parametrize('command', ['start_command', 'help_command'])
async def test_commands_describe_both_platforms(command):
    handler = MessageHandler(Config(allowed_user_ids='1'))
    update = SimpleNamespace(effective_user=SimpleNamespace(id=1), message=AsyncMock())
    await getattr(handler, command)(update, None)
    text = update.message.reply_text.await_args.args[0]
    assert 'YouTube' in text and 'X' in text


@pytest.mark.asyncio
async def test_invalid_message_describes_both_platforms():
    handler = MessageHandler(Config(allowed_user_ids='1'))
    update = SimpleNamespace(effective_user=SimpleNamespace(id=1), message=AsyncMock(text='invalid'))
    await handler.handle_message(update, None)
    text = update.message.reply_text.await_args.args[0]
    assert 'YouTube' in text and 'X' in text


@pytest.mark.asyncio
async def test_youtube_message_returns_watch_page():
    url = 'https://youtu.be/dQw4w9WgXcQ'
    handler = MessageHandler(Config(allowed_user_ids='1'))
    update = SimpleNamespace(effective_user=SimpleNamespace(id=1), message=AsyncMock(text=url))
    handler.ytb_handler.extract_youtube_info = AsyncMock(return_value={
        'tweet': {'raw_text': '标题'}, 'media': [{'index': 0, 'kind': 'video', 'url': url}],
    })
    await handler.handle_message(update, None)
    handler.ytb_handler.extract_youtube_info.assert_awaited_once_with(url)
    reply = update.message.reply_text.await_args.args[0]
    assert '标题' in reply and url in reply
