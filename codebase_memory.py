"""管理 codebase-memory-mcp 连接和当前项目的代码索引。"""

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

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from settings import PROJECT_ROOT, load_agent_config
from Tools.tool_runtime import invoke_tool_with_timeout


IndexEventHandler = Callable[..., None]
CONNECT_TIMEOUT = 30
DISCOVERY_TIMEOUT = 15
INDEX_TIMEOUT = 300
STATUS_TIMEOUT = 15
DEFAULT_MCP_COMMAND = "codebase-memory-mcp"

# 索引更新属于程序控制流程；Agent 只接收只读查询工具，避免误改索引状态。
READ_ONLY_TOOLS = frozenset(
    {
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
)


def _load_config() -> dict[str, Any]:
    """读取代码索引配置；配置缺失时使用默认行为。"""

    try:
        config = load_agent_config()
    except ValueError:
        return {}
    code_index = config.get("code_index", {})
    return code_index if isinstance(code_index, dict) else {}


def _resolve_command(configured_command: str) -> str:
    """优先使用当前 Python 环境旁的可执行文件。"""

    suffix = ".exe" if sys.platform == "win32" else ""
    local_command = Path(sys.executable).parent / f"{configured_command}{suffix}"
    if local_command.is_file():
        return str(local_command)
    return shutil.which(configured_command) or configured_command


def _server_environment(config: dict[str, Any]) -> dict[str, str]:
    """构造 MCP 环境，并保留父进程的 PATH 等变量。"""

    environment = os.environ.copy()
    if runtime_dir := config.get("runtime_dir"):
        environment["LOCALAPPDATA"] = str(Path(runtime_dir).expanduser().resolve())
    if cache_dir := config.get("cache_dir"):
        environment["CBM_CACHE_DIR"] = str(Path(cache_dir).expanduser().resolve())

    # 某些受限 Windows 进程无法从系统 API 获取架构，主动补充兜底值。
    if sys.platform == "win32" and not platform.machine():
        environment["PROCESSOR_ARCHITECTURE"] = (
            "AMD64" if sys.maxsize > 2**32 else "x86"
        )
    return environment


def _result_text(result: Any) -> str:
    """提取 LangChain MCP 工具结果中的文本内容。"""

    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if isinstance(result, (list, tuple)):
        parts = [
            block if isinstance(block, str) else str(block["text"])
            for block in result
            if isinstance(block, str)
            or (isinstance(block, dict) and block.get("text"))
        ]
        return "\n".join(parts)

    content = getattr(result, "content", None)
    return _result_text(content) if content is not None else str(result)


def _result_json(result: Any) -> dict[str, Any]:
    """将工具结果转换为统一的字典结构，兼容纯文本返回值。"""

    text = _result_text(result).strip()
    if not text:
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {"text": text}
    return value if isinstance(value, dict) else {"value": value}


class CodebaseMemoryManager:
    """负责 MCP 工具发现、项目识别、索引更新和状态查询。"""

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

    def set_event_handler(self, event_handler: IndexEventHandler | None) -> None:
        """设置索引生命周期事件处理器。"""

        self.event_handler = event_handler

    async def initialize(self) -> list[BaseTool]:
        """连接 MCP，检查当前仓库索引，并按配置创建缺失索引。"""

        if not self.config.get("enabled", True):
            self._emit("disabled", "代码索引已在配置中关闭。")
            return []

        self._emit("connect_start", "正在连接 codebase-memory-mcp...")
        started_at = perf_counter()
        try:
            await self._connect()
            await self._prepare_index()
            return self._finish_initialization(started_at)
        except Exception as error:
            return self._handle_initialization_error(error, started_at)

    async def _connect(self) -> None:
        """创建 MCP 客户端并缓存服务端工具。"""

        self.client = self._create_client()
        loaded_tools = await asyncio.wait_for(
            self.client.get_tools(),
            timeout=CONNECT_TIMEOUT,
        )
        self.tools = {tool.name: tool for tool in loaded_tools}
        self.available = True

    async def _prepare_index(self) -> None:
        """发现当前项目，并按启动配置决定是否更新索引。"""

        await self._discover_project()
        if self.project_name is None:
            self._emit("index_missing", "当前仓库还没有代码索引。")
            if self.config.get("auto_index", True):
                await self.index(reason="startup_missing")
            return

        self._emit("index_found", f"已找到当前仓库索引：{self.project_name}")
        if self.config.get("refresh_on_start", False):
            await self.index(reason="startup_refresh")

    def _finish_initialization(self, started_at: float) -> list[BaseTool]:
        """筛选查询工具并发送连接完成事件。"""

        selected_tools = self._selected_tools()
        self._emit(
            "connect_end",
            f"代码索引已就绪，加载 {len(selected_tools)} 个查询工具。",
            duration_ms=self._duration_ms(started_at),
            tool_count=len(selected_tools),
            project=self.project_name,
        )
        return selected_tools

    def _handle_initialization_error(
        self,
        error: Exception,
        started_at: float,
    ) -> list[BaseTool]:
        """记录连接失败，并根据 required 配置决定是否抛出异常。"""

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

        self._emit("fallback", "Agent 将继续使用普通文件搜索工具。")
        return []

    async def index(self, reason: str = "manual") -> str:
        """创建或增量更新当前仓库的代码索引。"""

        if not self.available:
            return self._emit_and_return(
                "index_unavailable",
                "代码索引后端当前不可用。",
                reason=reason,
            )

        index_tool = self.tools.get("index_repository")
        if index_tool is None:
            return self._emit_and_return(
                "index_error",
                "MCP 服务没有提供 index_repository 工具。",
                reason=reason,
            )

        self._emit("index_start", "正在增量更新当前仓库索引...", reason=reason)
        started_at = perf_counter()
        try:
            payload = await self._run_index(index_tool)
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

    async def _run_index(self, index_tool: BaseTool) -> dict[str, Any]:
        """执行索引更新并重新发现项目名称。"""

        result = await invoke_tool_with_timeout(
            index_tool,
            {"repo_path": str(self.project_root)},
            timeout=INDEX_TIMEOUT,
        )
        await self._discover_project()
        return _result_json(result)

    async def status(
        self,
        *,
        show_result: bool = True,
        reason: str = "manual",
    ) -> str:
        """查询当前仓库代码索引状态。"""

        if not self.available:
            return self._emit_and_return(
                "status_unavailable",
                "代码索引后端当前不可用。",
                reason=reason,
            )

        if self.project_name is None:
            await self._discover_project()
        if self.project_name is None:
            return self._emit_and_return(
                "status_missing",
                "当前仓库还没有代码索引，请执行 /index。",
                reason=reason,
            )

        status_tool = self.tools.get("index_status")
        if status_tool is None:
            return self._emit_and_return(
                "status_error",
                "MCP 服务没有提供 index_status 工具。",
                reason=reason,
            )

        started_at = perf_counter()
        try:
            payload = await self._read_index_status(status_tool)
            message = self._format_status(payload)
            self._emit(
                "status",
                message,
                show=show_result,
                reason=reason,
                duration_ms=self._duration_ms(started_at),
                project=self.project_name,
                result=payload,
            )
            return message
        except Exception as error:
            message = f"读取索引状态失败：{error}"
            self._emit("status_error", message, reason=reason, error=str(error))
            return message

    async def _read_index_status(self, status_tool: BaseTool) -> dict[str, Any]:
        """读取索引状态并转换为统一字典。"""

        result = await invoke_tool_with_timeout(
            status_tool,
            {"project": self.project_name},
            timeout=STATUS_TIMEOUT,
        )
        return _result_json(result)

    async def _discover_project(self) -> None:
        """从 MCP 项目列表中找到与当前目录对应的索引项目。"""

        list_tool = self.tools.get("list_projects")
        if list_tool is None:
            raise RuntimeError("MCP server did not provide list_projects")

        result = await invoke_tool_with_timeout(
            list_tool,
            {},
            timeout=DISCOVERY_TIMEOUT,
        )
        projects = _result_json(result).get("projects", [])
        self.project_name = _find_project_name(projects, self.project_root)

    def _create_client(self) -> MultiServerMCPClient:
        """根据配置创建使用 stdio 通信的 MCP 客户端。"""

        configured_command = self.config.get("command", DEFAULT_MCP_COMMAND)
        command = _resolve_command(str(configured_command))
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

    def _selected_tools(self) -> list[BaseTool]:
        """只返回允许 Agent 查询的索引工具，并保持服务返回顺序。"""

        return [tool for tool in self.tools.values() if tool.name in READ_ONLY_TOOLS]

    def _emit(self, event: str, message: str, **data: Any) -> None:
        """统一分发索引事件，兼容终端展示和 Langfuse 追踪。"""

        show = data.pop("show", True)
        if self.event_handler is not None:
            self.event_handler(event=event, message=message, show=show, **data)
        elif show:
            print(f"[Code Index] {message}")

    def _emit_and_return(self, event: str, message: str, **data: Any) -> str:
        """发送生命周期事件并返回相同的用户提示。"""

        self._emit(event, message, **data)
        return message

    @staticmethod
    def _duration_ms(started_at: float) -> int:
        return round((perf_counter() - started_at) * 1000)

    def _format_status(self, payload: dict[str, Any]) -> str:
        """把索引服务返回的统计字段格式化为用户可读状态。"""

        def first_present(*keys: str) -> Any:
            for key in keys:
                if payload.get(key) is not None:
                    return payload[key]
            return None

        details = [
            f"项目：{self.project_name}",
            f"状态：{payload.get('status', 'ready')}",
        ]
        labels = (
            ("文件", first_present("files", "file_count")),
            ("节点", first_present("nodes", "node_count")),
            ("关系", first_present("edges", "edge_count")),
        )
        details.extend(f"{label}：{value}" for label, value in labels if value is not None)
        return "，".join(details)


def _find_project_name(projects: Any, project_root: Path) -> str | None:
    """从项目列表中按规范化根路径匹配当前项目。"""

    expected_root = os.path.normcase(str(project_root))
    for project in projects if isinstance(projects, list) else []:
        if not isinstance(project, dict) or not project.get("root_path"):
            continue
        # normcase 兼容 Windows 大小写不敏感的路径比较。
        candidate = os.path.normcase(str(Path(project["root_path"]).resolve()))
        if candidate == expected_root:
            return project.get("name")
    return None


async def load_codebase_memory_tools() -> list[BaseTool]:
    """兼容旧调用方：只初始化并返回可供 Agent 使用的查询工具。"""

    return await CodebaseMemoryManager().initialize()
