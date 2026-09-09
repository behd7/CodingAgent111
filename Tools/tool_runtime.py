"""异步工具调用的统一超时和重复调用控制。"""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, TypeVar

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.types import Command


DEFAULT_TOOL_TIMEOUT = 60
CALL_SIGNATURE_KEY = "call_signature"
ResultT = TypeVar("ResultT")


def build_tool_call_signature(tool_call: Mapping[str, Any]) -> str:
    """根据工具名和规范化参数生成稳定、紧凑的调用签名。"""

    name = str(tool_call.get("name", "unknown"))
    arguments = json.dumps(
        tool_call.get("args", {}),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(f"{name}:{arguments}".encode("utf-8")).hexdigest()
    return f"{name}:sha256:{digest}"


def _get_messages(state: Any) -> list[Any]:
    """从图状态中提取消息列表，兼容字典、对象和列表状态。"""

    if isinstance(state, list):
        return state
    if isinstance(state, dict):
        messages = state.get("messages", [])
    else:
        messages = getattr(state, "messages", [])
    return list(messages) if isinstance(messages, (list, tuple)) else []


def _message_type(message: Any) -> str:
    if isinstance(message, dict):
        return str(message.get("role") or message.get("type") or "")
    return str(getattr(message, "role", None) or getattr(message, "type", ""))


def _message_signature(message: Any) -> str | None:
    if isinstance(message, dict):
        metadata = message.get("additional_kwargs", {})
    else:
        metadata = getattr(message, "additional_kwargs", {})
    if not isinstance(metadata, Mapping):
        return None
    signature = metadata.get(CALL_SIGNATURE_KEY)
    return str(signature) if signature else None


def _last_user_index(messages: list[Any]) -> int:
    for index in range(len(messages) - 1, -1, -1):
        if _message_type(messages[index]) in {"human", "user"}:
            return index
    return -1


def _last_signature_in_turn(messages: list[Any], user_index: int) -> str | None:
    for message in reversed(messages[user_index + 1:]):
        if signature := _message_signature(message):
            return signature
    return None


def _thread_id(request: ToolCallRequest) -> str:
    runtime = getattr(request, "runtime", None)
    config = getattr(runtime, "config", {}) or {}
    configurable = config.get("configurable", {})
    if isinstance(configurable, Mapping) and configurable.get("thread_id"):
        return str(configurable["thread_id"])
    return "__default_thread__"


def _add_signature(message: ToolMessage, signature: str) -> ToolMessage:
    """把签名写入 ToolMessage 的标准扩展字段。"""

    metadata = {
        **message.additional_kwargs,
        CALL_SIGNATURE_KEY: signature,
    }
    return message.model_copy(update={"additional_kwargs": metadata})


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
    """为 Agent 工具应用统一超时策略，并阻止连续重复调用。"""

    def __init__(self, timeout: float = DEFAULT_TOOL_TIMEOUT) -> None:
        self.timeout = timeout
        self._signature_lock = asyncio.Lock()
        self._last_calls: dict[str, tuple[int, str]] = {}

    async def _allow_call(
        self,
        request: ToolCallRequest,
        signature: str,
    ) -> bool:
        """按线程和当前用户消息判断本次签名是否可以执行。"""

        messages = _get_messages(getattr(request, "state", None))
        user_index = _last_user_index(messages)
        thread_id = _thread_id(request)

        async with self._signature_lock:
            previous = self._last_calls.get(thread_id)
            if previous is None or previous[0] != user_index:
                previous_signature = _last_signature_in_turn(messages, user_index)
            else:
                previous_signature = previous[1]

            if signature == previous_signature:
                return False

            self._last_calls[thread_id] = (user_index, signature)
            return True

    @staticmethod
    def _duplicate_message(
        tool_call: Mapping[str, Any],
        signature: str,
    ) -> ToolMessage:
        tool_name = str(tool_call.get("name", "unknown"))
        return _add_signature(
            ToolMessage(
                content=(
                    f"工具 {tool_name} 的调用签名与本轮上一次调用一致，已跳过执行。"
                    "请改变参数、改用其他工具或采用不同的处理策略。"
                ),
                tool_call_id=str(tool_call.get("id", "")),
                name=tool_name,
                status="error",
            ),
            signature,
        )

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[
            [ToolCallRequest],
            Awaitable[ToolMessage | Command[Any]],
        ],
    ) -> ToolMessage | Command[Any]:
        tool_call = request.tool_call
        signature = build_tool_call_signature(tool_call)
        if not await self._allow_call(request, signature):
            return self._duplicate_message(tool_call, signature)

        try:
            result = await _wait_with_timeout(handler(request), self.timeout)
            if isinstance(result, ToolMessage):
                return _add_signature(result, signature)
            return result
        except TimeoutError:
            tool_name = tool_call.get("name", "unknown")
            # 超时返回 ToolMessage，让 Agent 可以继续解释或调整任务。
            return _add_signature(
                ToolMessage(
                    content=(
                        f"工具 {tool_name} 执行超过 {self.timeout} 秒，"
                        "已自动中止。请缩小任务范围或改用其他工具。"
                    ),
                    tool_call_id=tool_call["id"],
                    name=tool_name,
                    status="error",
                ),
                signature,
            )
