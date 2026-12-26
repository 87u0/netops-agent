"""配置加载：不依赖 python-dotenv，手写一个极简 .env 读取器。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None) -> None:
    """读取项目根目录的 .env；已存在的环境变量优先，不覆盖。"""
    path = path or (ROOT / ".env")
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass
class LLMConfig:
    """任意 OpenAI 兼容接口的配置。默认指向 DeepSeek。"""

    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    api_key: str = ""
    timeout: int = 60

    @classmethod
    def from_env(cls) -> "LLMConfig":
        load_dotenv()
        return cls(
            base_url=os.getenv("LLM_BASE_URL") or "https://api.deepseek.com",
            model=os.getenv("LLM_MODEL") or "deepseek-chat",
            api_key=os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or "",
            timeout=int(os.getenv("LLM_TIMEOUT", "60")),
        )
