"""代码索引生命周期测试。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from codebase_memory import CodebaseMemoryManager


class FakeTool:
    def __init__(self, name, handler=None):
        self.name = name
        self.handler = handler or (lambda _arguments: {})
        self.calls = []

    async def ainvoke(self, arguments):
        self.calls.append(arguments)
        result = self.handler(arguments)
        return [{"type": "text", "text": json.dumps(result)}]


class FakeClient:
    def __init__(self, tools):
        self.tools = tools

    async def get_tools(self):
        return self.tools


class CodebaseMemoryManagerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary_directory = TemporaryDirectory()
        self.root = Path(self.temporary_directory.name).resolve()
        self.events = []

    def tearDown(self):
        self.temporary_directory.cleanup()

    def make_manager(self, tools):
        manager = CodebaseMemoryManager(
            project_root=self.root,
            event_handler=lambda **event: self.events.append(event),
        )
        manager.config = {
            "enabled": True,
            "auto_index": True,
            "refresh_on_start": False,
            "required": True,
        }
        manager._create_client = lambda: FakeClient(tools)
        return manager

    def project_payload(self):
        return {
            "projects": [
                {
                    "name": "sample-project",
                    "root_path": self.root.as_posix(),
                }
            ]
        }

    async def test_existing_index_is_not_rebuilt_on_start(self):
        list_projects = FakeTool(
            "list_projects",
            lambda _arguments: self.project_payload(),
        )
        index_repository = FakeTool("index_repository")
        search_graph = FakeTool("search_graph")
        delete_project = FakeTool("delete_project")
        manager = self.make_manager(
            [list_projects, index_repository, search_graph, delete_project]
        )

        selected = await manager.initialize()

        self.assertEqual(manager.project_name, "sample-project")
        self.assertEqual(index_repository.calls, [])
        self.assertEqual(
            [tool.name for tool in selected],
            ["list_projects", "search_graph"],
        )
        self.assertIn("index_found", [event["event"] for event in self.events])

    async def test_missing_index_is_created_on_start(self):
        state = {"indexed": False}

        def list_handler(_arguments):
            return self.project_payload() if state["indexed"] else {"projects": []}

        def index_handler(_arguments):
            state["indexed"] = True
            return {"status": "indexed"}

        list_projects = FakeTool("list_projects", list_handler)
        index_repository = FakeTool("index_repository", index_handler)
        manager = self.make_manager([list_projects, index_repository])

        await manager.initialize()

        self.assertEqual(len(index_repository.calls), 1)
        self.assertEqual(manager.project_name, "sample-project")
        self.assertIn("index_missing", [event["event"] for event in self.events])
        self.assertIn("index_end", [event["event"] for event in self.events])

    async def test_status_uses_discovered_project_name(self):
        list_projects = FakeTool(
            "list_projects",
            lambda _arguments: self.project_payload(),
        )
        index_status = FakeTool(
            "index_status",
            lambda _arguments: {
                "status": "ready",
                "nodes": 12,
                "edges": 34,
            },
        )
        manager = self.make_manager([list_projects, index_status])

        await manager.initialize()
        message = await manager.status()

        self.assertEqual(
            index_status.calls,
            [{"project": "sample-project"}],
        )
        self.assertIn("状态：ready", message)
        self.assertIn("节点：12", message)
        self.assertIn("关系：34", message)


if __name__ == "__main__":
    unittest.main()
