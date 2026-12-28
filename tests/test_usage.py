import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from server import create_app


@pytest.mark.asyncio
async def test_visits_persist_and_exclude_head_and_errors(tmp_path):
    path = tmp_path / "counts.sqlite3"
    async with TestClient(TestServer(create_app(stats_path=path))) as client:
        await client.head("/")
        await client.get("/health")
        await client.get("/extract")
        responses = await asyncio.gather(*(client.get("/") for _ in range(5)))
        assert all(response.status == 200 for response in responses)
    async with TestClient(TestServer(create_app(stats_path=path))) as client:
        page = await (await client.get("/")).text()
        assert 'id="site-visits">6<' in page
        assert 'id="site-parses">0<' in page


@pytest.mark.asyncio
async def test_unwritable_stats_do_not_break_homepage(tmp_path):
    async with TestClient(TestServer(create_app(stats_path=tmp_path))) as client:
        response = await client.get("/")
        assert response.status == 200
        assert 'id="site-visits">—<' in await response.text()
