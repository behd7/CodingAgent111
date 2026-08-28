"""Manage the codebase-memory-mcp connection and repository index."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from typing import Any

import yaml
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from settings import CONFIG_DIR, PROJECT_ROOT
from Tools.tool_runtime import invoke_tool_with_timeout


CONFIG_FILE = CONFIG_DIR / "agent.yaml"
IndexEventHandler = Callable[..., None]
CONNECT_TIMEOUT = 30
DISCOVERY_TIMEOUT = 15
INDEX_TIMEOUT = 300
STATUS_TIMEOUT = 15


# 索引由程序更新；Agent 只获得只读查询工具。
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
    """Build the MCP environment without discarding the parent PATH."""

    environment = os.environ.copy()

    # 默认使用 codebase-memory-mcp 的用户级可信缓存目录。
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


def _result_text(result: Any) -> str:
    """Extract text from a LangChain MCP tool result."""

    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        parts = []
        for block in result:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("text"):
                parts.append(str(block["text"]))
        return "\n".join(parts)

    content = getattr(result, "content", None)
    if content is not None:
        return _result_text(content)
    return str(result)


def _result_json(result: Any) -> dict:
    text = _result_text(result).strip()
    if not text:
        return {}

    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {"text": text}
    return value if isinstance(value, dict) else {"value": value}


class CodebaseMemoryManager:
    """Own the MCP tools and the index lifecycle for one repository."""

    def __init__(
        self,
        project_root: str | Path = PROJECT_ROOT,
        event_handler: IndexEventHandler | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        self.event_handler = event_handler
        self.config = _load_config()
        self.client: MultiServerMCPClient | None = None
        self.tools: dict[str, BaseTool] = {}
        self.project_name: str | None = None
        self.available = False

    def set_event_handler(
        self,
        event_handler: IndexEventHandler | None,
    ) -> None:
        self.event_handler = event_handler

    async def initialize(self) -> list[BaseTool]:
        """Connect, inspect existing state, and create a missing index."""

        if not self.config.get("enabled", True):
            self._emit("disabled", "代码索引已在配置中关闭。")
            return []

        self._emit("connect_start", "正在连接 codebase-memory-mcp...")
        started_at = perf_counter()

        try:
            self.client = self._create_client()
            loaded_tools = await asyncio.wait_for(
                self.client.get_tools(),
                timeout=CONNECT_TIMEOUT,
            )
            self.tools = {tool.name: tool for tool in loaded_tools}
            self.available = True

            await self._discover_project()

            if self.project_name is None:
                self._emit(
                    "index_missing",
                    "当前仓库还没有代码索引。",
                )
                if self.config.get("auto_index", True):
                    await self.index(reason="startup_missing")
            else:
                self._emit(
                    "index_found",
                    f"已找到当前仓库索引：{self.project_name}",
                )
                if self.config.get("refresh_on_start", False):
                    await self.index(reason="startup_refresh")

            selected = [
                tool
                for tool in loaded_tools
                if tool.name in READ_ONLY_TOOLS
            ]
            self._emit(
                "connect_end",
                f"代码索引已就绪，加载 {len(selected)} 个查询工具。",
                duration_ms=self._duration_ms(started_at),
                tool_count=len(selected),
                project=self.project_name,
            )
            return selected

        except Exception as error:
            self.available = False
            self._emit(
                "connect_error",
                f"codebase-memory-mcp 不可用：{error}",
                duration_ms=self._duration_ms(started_at),
                error=str(error),
            )

            if self.config.get("required", False):
                raise RuntimeError(
                    f"Failed to initialize codebase-memory-mcp: {error}"
                ) from error

            self._emit(
                "fallback",
                "Agent 将继续使用普通文件搜索工具。",
            )
            return []

    async def index(self, reason: str = "manual") -> str:
        """Build or incrementally refresh the current repository index."""

        if not self.available:
            message = "代码索引后端当前不可用。"
            self._emit("index_unavailable", message, reason=reason)
            return message

        index_tool = self.tools.get("index_repository")
        if index_tool is None:
            message = "MCP 服务没有提供 index_repository 工具。"
            self._emit("index_error", message, reason=reason)
            return message

        self._emit(
            "index_start",
            "正在增量更新当前仓库索引...",
            reason=reason,
        )
        started_at = perf_counter()

        try:
            result = await invoke_tool_with_timeout(
                index_tool,
                {"repo_path": str(self.project_root)},
                timeout=INDEX_TIMEOUT,
            )
            await self._discover_project()
            payload = _result_json(result)
            duration_ms = self._duration_ms(started_at)
            message = f"索引更新完成，用时 {duration_ms / 1000:.2f} 秒。"
            self._emit(
                "index_end",
                message,
                reason=reason,
                duration_ms=duration_ms,
                project=self.project_name,
                result=payload,
            )
            return message

        except Exception as error:
            duration_ms = self._duration_ms(started_at)
            message = f"索引更新失败：{error}"
            self._emit(
                "index_error",
                message,
                reason=reason,
                duration_ms=duration_ms,
                error=str(error),
            )
            return message

    async def status(
        self,
        *,
        show_result: bool = True,
        reason: str = "manual",
    ) -> str:
        """Return the current repository index status."""

        if not self.available:
            message = "代码索引后端当前不可用。"
            self._emit("status_unavailable", message, reason=reason)
            return message

        if self.project_name is None:
            await self._discover_project()

        if self.project_name is None:
            message = "当前仓库还没有代码索引，请执行 /index。"
            self._emit("status_missing", message, reason=reason)
            return message

        status_tool = self.tools.get("index_status")
        if status_tool is None:
            message = "MCP 服务没有提供 index_status 工具。"
            self._emit("status_error", message, reason=reason)
            return message

        started_at = perf_counter()

        try:
            result = await invoke_tool_with_timeout(
                status_tool,
                {"project": self.project_name},
                timeout=STATUS_TIMEOUT,
            )
            payload = _result_json(result)
            duration_ms = self._duration_ms(started_at)
            message = self._format_status(payload)
            self._emit(
                "status",
                message,
                show=show_result,
                reason=reason,
                duration_ms=duration_ms,
                project=self.project_name,
                result=payload,
            )
            return message

        except Exception as error:
            message = f"读取索引状态失败：{error}"
            self._emit(
                "status_error",
                message,
                reason=reason,
                error=str(error),
            )
            return message

    async def _discover_project(self) -> None:
        list_tool = self.tools.get("list_projects")
        if list_tool is None:
            raise RuntimeError("MCP server did not provide list_projects")

        result = await invoke_tool_with_timeout(
            list_tool,
            {},
            timeout=DISCOVERY_TIMEOUT,
        )
        projects = _result_json(result).get("projects", [])
        expected_root = os.path.normcase(str(self.project_root))
        self.project_name = None

        for project in projects:
            if not isinstance(project, dict):
                continue

            root_path = project.get("root_path")
            if not root_path:
                continue

            candidate = os.path.normcase(str(Path(root_path).resolve()))
            if candidate == expected_root:
                self.project_name = project.get("name")
                return

    def _create_client(self) -> MultiServerMCPClient:
        command = _resolve_command(
            self.config.get("command", "codebase-memory-mcp")
        )
        return MultiServerMCPClient(
            {
                "codebase_memory": {
                    "transport": "stdio",
                    "command": command,
                    "args": [],
                    "cwd": str(self.project_root),
                    "env": _server_environment(self.config),
                }
            },
            handle_tool_errors=True,
        )

    def _emit(self, event: str, message: str, **data: Any) -> None:
        show = data.pop("show", True)

        if self.event_handler is not None:
            self.event_handler(
                event=event,
                message=message,
                show=show,
                **data,
            )
        elif show:
            print(f"[Code Index] {message}")

    @staticmethod
    def _duration_ms(started_at: float) -> int:
        return round((perf_counter() - started_at) * 1000)

    def _format_status(self, payload: dict) -> str:
        status = payload.get("status", "ready")
        files = payload.get("files") or payload.get("file_count")
        nodes = payload.get("nodes") or payload.get("node_count")
        edges = payload.get("edges") or payload.get("edge_count")

        details = [f"项目：{self.project_name}", f"状态：{status}"]
        if files is not None:
            details.append(f"文件：{files}")
        if nodes is not None:
            details.append(f"节点：{nodes}")
        if edges is not None:
            details.append(f"关系：{edges}")
        return "，".join(details)


async def load_codebase_memory_tools() -> list[BaseTool]:
    """Backward-compatible helper for callers that only need tools."""

    manager = CodebaseMemoryManager()
    return await manager.initialize()
