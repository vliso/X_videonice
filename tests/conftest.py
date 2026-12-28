"""测试使用独立配置，不读取开发者的 .env 或同名环境变量。"""
import os

import pytest

from config import Config


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch, tmp_path):
    monkeypatch.setitem(Config.model_config, 'env_file', None)
    monkeypatch.setattr("server.DEFAULT_STATS_PATH", tmp_path / "usage.sqlite3")
    for key in os.environ.copy():
        if key.lower() in Config.model_fields:
            monkeypatch.delenv(key)
