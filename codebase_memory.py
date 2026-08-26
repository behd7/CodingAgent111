"""Load codebase-memory-mcp as LangChain tools."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from pathlib import Path

import yaml
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient


PROJECT_ROOT = Path(__file__).parent.resolve()
CONFIG_FILE = PROJECT_ROOT / "config" / "agent.yaml"


# 索引在启动时由程序更新；Agent 只获得只读查询工具。
READ_ONLY_TOOLS = {
    "check_index_coverage",
    "detect_changes",
    "get_architecture",
    "get_code_snippet",
    "get_graph_schema",
    "index_status",
    "list_projects",
    "query_graph",
    "search_code",
    "search_graph",
    "trace_path",
}


def _load_config() -> dict:
    config = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8")) or {}
    return config.get("code_index", {})


def _resolve_command(configured_command: str) -> str:
    """Prefer the executable installed beside the active Python runtime."""

    suffix = ".exe" if sys.platform == "win32" else ""
    local_command = Path(sys.executable).parent / f"{configured_command}{suffix}"

    if local_command.is_file():
        return str(local_command)

    discovered = shutil.which(configured_command)
    return discovered or configured_command


def _server_environment(config: dict) -> dict[str, str]:
    """Build the MCP environment without discarding the parent process PATH."""

    environment = os.environ.copy()

    # 默认使用 codebase-memory-mcp 的用户级缓存。它会验证 Windows
    # 目录所有者，仓库可能位于其他账户拥有的磁盘目录，不能安全地
    # 充当原生程序缓存。
    if runtime_dir := config.get("runtime_dir"):
        environment["LOCALAPPDATA"] = str(
            Path(runtime_dir).expanduser().resolve()
        )
    if cache_dir := config.get("cache_dir"):
        environment["CBM_CACHE_DIR"] = str(
            Path(cache_dir).expanduser().resolve()
        )

    # 某些受限 Windows 进程无法从系统 API 读取架构。
    if sys.platform == "win32" and not platform.machine():
        environment["PROCESSOR_ARCHITECTURE"] = (
            "AMD64" if sys.maxsize > 2**32 else "x86"
        )

    return environment


async def load_codebase_memory_tools() -> list[BaseTool]:
    """Start the MCP backend, update the project index, and return safe tools."""

    config = _load_config()
    if not config.get("enabled", True):
        return []

    required = config.get("required", False)
    command = _resolve_command(
        config.get("command", "codebase-memory-mcp")
    )

    client = MultiServerMCPClient(
        {
            "codebase_memory": {
                "transport": "stdio",
                "command": command,
                "args": [],
                "cwd": str(PROJECT_ROOT),
                "env": _server_environment(config),
            }
        },
        handle_tool_errors=True,
    )

    try:
        print("[Code Index] 正在连接 codebase-memory-mcp...")
        tools = await client.get_tools()
        tools_by_name = {tool.name: tool for tool in tools}

        if config.get("auto_index", True):
            print("[Code Index] 正在增量更新当前仓库索引...")
            index_tool = tools_by_name.get("index_repository")
            if index_tool is None:
                raise RuntimeError("MCP server did not provide index_repository")

            await index_tool.ainvoke({"repo_path": str(PROJECT_ROOT)})

        selected = [
            tool
            for tool in tools
            if tool.name in READ_ONLY_TOOLS
        ]

        print(
            "[Code Index] codebase-memory-mcp 已连接，"
            f"加载 {len(selected)} 个查询工具。"
        )
        return selected

    except Exception as error:
        if required:
            raise RuntimeError(
                f"Failed to initialize codebase-memory-mcp: {error}"
            ) from error

        print(f"[Code Index] codebase-memory-mcp 不可用: {error}")
        print("[Code Index] Agent 将继续使用文件搜索工具。")
        return []
