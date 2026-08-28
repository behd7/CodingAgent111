"""Shared runtime controls for asynchronous LangChain tool calls."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.types import Command


DEFAULT_TOOL_TIMEOUT = 60


async def invoke_tool_with_timeout(
    tool: BaseTool,
    args: dict,
    timeout: int = DEFAULT_TOOL_TIMEOUT,
) -> Any:
    """Invoke any LangChain tool and limit one call's execution time."""

    return await asyncio.wait_for(
        tool.ainvoke(args),
        timeout=timeout,
    )


class ToolTimeoutMiddleware(AgentMiddleware):
    """Apply the same timeout policy to tools invoked inside an Agent."""

    def __init__(self, timeout: int = DEFAULT_TOOL_TIMEOUT) -> None:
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
            return await asyncio.wait_for(
                handler(request),
                timeout=self.timeout,
            )
        except TimeoutError:
            tool_call = request.tool_call
            tool_name = tool_call.get("name", "unknown")
            return ToolMessage(
                content=(
                    f"工具 {tool_name} 执行超过 {self.timeout} 秒，"
                    "已自动中止。请缩小任务范围或改用其他工具。"
                ),
                tool_call_id=tool_call["id"],
                name=tool_name,
                status="error",
            )
