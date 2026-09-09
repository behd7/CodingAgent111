"""项目路径、环境变量和模型配置。"""

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model


PROJECT_MARKERS = (
    ".git",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "go.mod",
    ".hg",
)


def detect_project_root(start: Path | None = None) -> Path:
    """向上查找最近的项目根目录；找不到时返回起始目录。"""

    start = (start or Path.cwd()).resolve()
    current = start
    while True:
        if any((current / marker).exists() for marker in PROJECT_MARKERS):
            return current
        if current.parent == current:
            return start
        current = current.parent


PROJECT_ROOT = detect_project_root()
AGENT_ROOT = Path(__file__).parent.resolve()
CONFIG_DIR = AGENT_ROOT / "config"


def load_agent_config() -> dict[str, Any]:
    """读取 Agent YAML 配置，并为缺少内容提供空映射。"""

    config_path = CONFIG_DIR / "agent.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    if not isinstance(config, dict):
        raise ValueError(f"Agent 配置必须是对象：{config_path}")
    return config


def load_model():
    """加载环境变量并创建 LangChain 聊天模型。"""

    # 系统环境变量优先，便于部署环境覆盖本地配置且不泄露密钥。
    load_dotenv(CONFIG_DIR / ".env", override=False)
    config = load_agent_config()
    model_config = config.get("model")
    if not isinstance(model_config, dict):
        raise ValueError("agent.yaml 缺少有效的 model 配置。")

    return init_chat_model(**model_config)
