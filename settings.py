from pathlib import Path

import yaml
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model


PROJECT_ROOT = Path(__file__).parent.resolve()
CONFIG_DIR = PROJECT_ROOT / "config"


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
