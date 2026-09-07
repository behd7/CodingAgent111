"""Tests for shared asynchronous tool runtime controls."""

import asyncio
import unittest
from types import SimpleNamespace

from langchain_core.messages import ToolMessage
from langchain_core.tools import tool

from Tools.tool_runtime import (
    ToolTimeoutMiddleware,
    invoke_tool_with_timeout,
)


class ToolRuntimeTest(unittest.IsolatedAsyncioTestCase):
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
