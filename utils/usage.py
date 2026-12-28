"""Persistent site totals. No URLs, IP addresses or visitor identifiers."""
import asyncio
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from aiohttp import web


def increment(path: Path, visit: bool) -> tuple[int, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS usage (
            id INTEGER PRIMARY KEY, visits INTEGER NOT NULL, parses INTEGER NOT NULL
        )""")
        db.execute("""INSERT INTO usage VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET visits=visits+excluded.visits,
            parses=parses+excluded.parses""", (int(visit), int(not visit)))
        return db.execute("SELECT visits, parses FROM usage WHERE id=1").fetchone()


def usage_middleware(path: Path):
    lock = asyncio.Lock()

    @web.middleware
    async def count(request, handler):
        response = await handler(request)
        route = (request.method, request.path)
        if response.status != 200 or route not in {
            ("GET", "/"), ("GET", "/extract"), ("POST", "/parse")
        }:
            return response
        visit = request.path == "/"
        try:
            async with lock:
                visits, parses = await asyncio.to_thread(increment, path, visit)
        except (OSError, sqlite3.Error):
            logging.getLogger(__name__).warning("统计写入失败", exc_info=True)
            if visit:
                response.text = response.text.replace('{{VISITS}}', '—').replace('{{PARSES}}', '—')
            return response
        if visit:
            response.text = (
                response.text.replace('{{VISITS}}', f'{visits:,}').replace('{{PARSES}}', f'{parses:,}')
            )
        else:
            response.headers["X-Site-Visits"] = str(visits)
            response.headers["X-Site-Parses"] = str(parses)
            response.headers["Cache-Control"] = "no-store"
        return response

    return count
