from pathlib import Path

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
    """Find the nearest ancestor containing a project marker."""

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


def load_model():
    """Load model config and create the chat model."""

    # 加载 API Key、Base URL 等私密信息。
    # override=False 表示系统环境变量优先。
    load_dotenv(
        CONFIG_DIR / ".env",
        override=False
    )


    # agent.yaml 中 model 下的字段可以直接传给
    # LangChain 的 init_chat_model。
    config = yaml.safe_load(
        (CONFIG_DIR / "agent.yaml").read_text(
            encoding="utf-8"
        )
    )


    return init_chat_model(**config["model"])
