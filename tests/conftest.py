"""测试使用独立配置，不读取开发者的 .env 或同名环境变量。"""
import os

import pytest

from config import Config


@pytest.fixture(autouse=True)
def isolated_config(monkeypatch):
    monkeypatch.setitem(Config.model_config, 'env_file', None)
    for key in os.environ.copy():
        if key.lower() in Config.model_fields:
            monkeypatch.delenv(key)
