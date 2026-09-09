"""Tests for shared asynchronous tool runtime controls."""

import asyncio
import unittest
from types import SimpleNamespace

from langchain_core.messages import ToolMessage
from langchain_core.tools import tool

from Tools.tool_runtime import (
    CALL_SIGNATURE_KEY,
    ToolTimeoutMiddleware,
    build_tool_call_signature,
    invoke_tool_with_timeout,
)


class ToolRuntimeTest(unittest.IsolatedAsyncioTestCase):
    async def test_middleware_blocks_same_call_signature_in_one_turn(self):
        middleware = ToolTimeoutMiddleware(timeout=1)
        executed_calls = []

        async def handler(request):
            executed_calls.append(request.tool_call)
            return ToolMessage(
                content="执行成功",
                tool_call_id=request.tool_call["id"],
                name=request.tool.name,
            )

        first_request = SimpleNamespace(
            tool_call={"name": "read_file", "args": {"path": "README.md"}, "id": "1"},
            tool=SimpleNamespace(name="read_file"),
            state={"messages": [{"role": "user", "content": "读取 README"}]},
            runtime=SimpleNamespace(config={"configurable": {"thread_id": "thread-1"}}),
        )
        second_request = SimpleNamespace(
            tool_call={"name": "read_file", "args": {"path": "README.md"}, "id": "2"},
            tool=SimpleNamespace(name="read_file"),
            state=first_request.state,
            runtime=first_request.runtime,
        )

        first_result = await middleware.awrap_tool_call(first_request, handler)
        second_result = await middleware.awrap_tool_call(second_request, handler)

        self.assertEqual(len(executed_calls), 1)
        self.assertEqual(
            first_result.additional_kwargs[CALL_SIGNATURE_KEY],
            second_result.additional_kwargs[CALL_SIGNATURE_KEY],
        )
        self.assertEqual(second_result.status, "error")
        self.assertIn("调用签名", second_result.content)

    async def test_middleware_blocks_concurrent_duplicate_calls(self):
        middleware = ToolTimeoutMiddleware(timeout=1)
        executed_calls = []
        request = SimpleNamespace(
            tool_call={"name": "read_file", "args": {"path": "README.md"}, "id": "1"},
            tool=SimpleNamespace(name="read_file"),
            state={"messages": [{"role": "user", "content": "读取 README"}]},
            runtime=SimpleNamespace(config={"configurable": {"thread_id": "thread-1"}}),
        )

        async def handler(current_request):
            executed_calls.append(current_request.tool_call)
            await asyncio.sleep(0)
            return ToolMessage(content="执行成功", tool_call_id="1")

        results = await asyncio.gather(
            middleware.awrap_tool_call(request, handler),
            middleware.awrap_tool_call(request, handler),
        )

        self.assertEqual(len(executed_calls), 1)
        self.assertEqual(
            sum(result.status == "error" for result in results),
            1,
        )

    async def test_allows_same_call_signature_in_a_new_turn(self):
        middleware = ToolTimeoutMiddleware(timeout=1)
        executed_calls = []

        async def handler(request):
            executed_calls.append(request.tool_call)
            return ToolMessage(
                content="执行成功",
                tool_call_id=request.tool_call["id"],
                name=request.tool.name,
            )

        runtime = SimpleNamespace(config={"configurable": {"thread_id": "thread-1"}})
        first_request = SimpleNamespace(
            tool_call={"name": "read_file", "args": {"path": "README.md"}, "id": "1"},
            tool=SimpleNamespace(name="read_file"),
            state={"messages": [{"role": "user", "content": "第一轮读取 README"}]},
            runtime=runtime,
        )
        first_result = await middleware.awrap_tool_call(first_request, handler)

        second_request = SimpleNamespace(
            tool_call=first_request.tool_call,
            tool=first_request.tool,
            state={
                "messages": [
                    first_request.state["messages"][0],
                    first_result,
                    {"role": "user", "content": "第二轮读取 README"},
                ]
            },
            runtime=runtime,
        )
        second_result = await middleware.awrap_tool_call(second_request, handler)

        self.assertEqual(len(executed_calls), 2)
        self.assertEqual(second_result.status, "success")

    def test_signature_ignores_mapping_key_order(self):
        first_call = {"name": "search", "args": {"query": {"text": "工具", "limit": 5}}}
        second_call = {"name": "search", "args": {"query": {"limit": 5, "text": "工具"}}}

        self.assertEqual(
            build_tool_call_signature(first_call),
            build_tool_call_signature(second_call),
        )

    async def test_invoke_tool_returns_result_before_timeout(self):
        @tool
        async def double(value: int) -> int:
            """Double a number."""

            return value * 2

        result = await invoke_tool_with_timeout(
            double,
            {"value": 4},
            timeout=1,
        )

        self.assertEqual(result, 8)

    async def test_invoke_tool_raises_timeout(self):
        @tool
        async def slow_tool() -> str:
            """Wait before returning."""

            await asyncio.sleep(0.05)
            return "done"

        with self.assertRaises(TimeoutError):
            await invoke_tool_with_timeout(slow_tool, {}, timeout=0.01)

    async def test_middleware_returns_tool_error_on_timeout(self):
        middleware = ToolTimeoutMiddleware(timeout=0.01)
        request = SimpleNamespace(
            tool_call={"id": "call-1", "name": "slow_tool", "args": {}},
        )

        async def handler(_request):
            await asyncio.sleep(0.05)
            return ToolMessage(content="done", tool_call_id="call-1")

        result = await middleware.awrap_tool_call(request, handler)

        self.assertEqual(result.status, "error")
        self.assertEqual(result.tool_call_id, "call-1")
        self.assertIn("超过", result.content)


if __name__ == "__main__":
    unittest.main()
