"""每个测试独立存储；绝不把 Mock 会话写入产品数据目录。"""
import os
import sys
from pathlib import Path
os.environ["MOCK_MODE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
import config


@pytest.fixture(autouse=True)
def isolated_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SESSION_DIR", tmp_path / "sessions")
