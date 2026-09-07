"""异步工具调用的统一超时控制。"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.types import Command


DEFAULT_TOOL_TIMEOUT = 60
ResultT = TypeVar("ResultT")


async def _wait_with_timeout(
    operation: Awaitable[ResultT],
    timeout: float,
) -> ResultT:
    """执行异步操作并统一使用项目级超时策略。"""

    return await asyncio.wait_for(operation, timeout=timeout)


async def invoke_tool_with_timeout(
    tool: BaseTool,
    args: dict,
    timeout: float = DEFAULT_TOOL_TIMEOUT,
) -> Any:
    """调用 LangChain 工具，并限制单次调用时长。"""

    return await _wait_with_timeout(tool.ainvoke(args), timeout)


class ToolTimeoutMiddleware(AgentMiddleware):
    """为 Agent 内部调用的工具应用统一超时策略。"""

    def __init__(self, timeout: float = DEFAULT_TOOL_TIMEOUT) -> None:
        self.timeout = timeout

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[
            [ToolCallRequest],
            Awaitable[ToolMessage | Command[Any]],
        ],
    ) -> ToolMessage | Command[Any]:
        try:
            return await _wait_with_timeout(handler(request), self.timeout)
        except TimeoutError:
            tool_call = request.tool_call
            tool_name = tool_call.get("name", "unknown")
            # 超时返回 ToolMessage，让 Agent 可以继续解释或调整任务。
            return ToolMessage(
                content=(
                    f"工具 {tool_name} 执行超过 {self.timeout} 秒，"
                    "已自动中止。请缩小任务范围或改用其他工具。"
                ),
                tool_call_id=tool_call["id"],
                name=tool_name,
                status="error",
            )
