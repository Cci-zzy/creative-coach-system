"""V2 系统配置。

默认接入 DeepSeek（OpenAI 兼容协议）。没有 API key 时自动降级为
离线 Mock 模式，界面与状态机照常可跑 —— 方便队友看界面、方便跑测试、
也避免调试期白白消耗大创的 API 预算。
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except Exception:
    pass

BASE_DIR = Path(__file__).parent
DATA_DIR = Path(os.getenv("COACH_DATA_DIR", str(BASE_DIR / "data")))
SESSION_DIR = DATA_DIR / "sessions"
SESSION_DIR.mkdir(parents=True, exist_ok=True)

# ---- 模型 ----
API_KEY = os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
MODEL = os.getenv("LLM_MODEL", "deepseek-flash")
TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.7"))
MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "1600"))
REQUEST_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "90"))
MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))

# 强制离线：不调用任何外部接口
MOCK_MODE = os.getenv("MOCK_MODE", "").strip().lower() in ("1", "true", "yes") or not API_KEY


def is_deepseek_official(base_url: str) -> bool:
    endpoint = urlsplit(base_url)
    return (
        endpoint.scheme == "https"
        and endpoint.netloc == "api.deepseek.com"
        and endpoint.path.rstrip("/") in ("", "/v1")
        and not endpoint.query
        and not endpoint.fragment
    )

# ---- 对话控制 ----
# 送入模型的最近对话轮数。结构化工作记忆承担了长期记忆，
# 这里只需保留短期语气连贯性，因此可以取得很小。
RECENT_TURNS = int(os.getenv("RECENT_TURNS", "6"))
# 工作记忆中每类条目送入模型的最大条数
MEMORY_ITEM_LIMIT = int(os.getenv("MEMORY_ITEM_LIMIT", "8"))

# ---- 界面 ----
# 对话区与右栏都用固定高度的可滚动容器：
# 否则对话一长，整页被撑高，左右两栏的阶段导航和思维地图就被顶出视野。
CHAT_HEIGHT = int(os.getenv("CHAT_HEIGHT", "540"))
PANEL_HEIGHT = int(os.getenv("PANEL_HEIGHT", "500"))

APP_TITLE = "Creative Coach"
APP_SUBTITLE = "V2 · 生成式 AI 驱动的创造性思维引导系统"

APP_VERSION = "2.1.0"
PROMPT_VERSION = "2026-10-21"
MAX_INPUT_CHARS = 4000
