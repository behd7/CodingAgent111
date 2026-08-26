from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from langgraph.checkpoint.memory import InMemorySaver

from codebase_memory import load_codebase_memory_tools
from settings import load_model
from Tools import DEEP_AGENT_TOOLS


PROJECT_ROOT = Path(__file__).parent.resolve()
SKILL_DIRECTORY_CANDIDATES = (
    "skills",
    ".agents/skills",
    ".codex/skills"
)


SYSTEM_PROMPT = """You are a Coding Agent working inside a project.

Use the provided tools to inspect, modify, and verify the project.

Before working on a task:

1. Use glob with **/AGENTS.md to find project instructions.
2. Read the AGENTS.md files that apply to the files you will work on.
3. A nested AGENTS.md only applies to its directory and descendants.
4. When multiple AGENTS.md files apply, the deepest one has priority.
For code changes, inspect relevant files first, make targeted edits,
and run appropriate tests or checks before reporting completion.

For repository-wide structural questions, prefer the code index tools:

- get_architecture for a repository overview.
- search_graph for definitions and structural search.
- trace_path for callers and callees.
- get_code_snippet before editing a symbol.
- detect_changes for change impact.

The code index is a navigation aid. Read the relevant source files before
making changes, and use normal file tools to modify and verify code.
"""


def get_skill_directories() -> list[str]:
    """Return existing project Skill directories as virtual paths."""

    return [
        "/" + directory
        for directory in SKILL_DIRECTORY_CANDIDATES
        if (PROJECT_ROOT / directory).is_dir()
    ]


async def build_agent():
    """Create the Deep Agent with Skills and MCP code-index tools."""

    backend = FilesystemBackend(
        root_dir=PROJECT_ROOT,
        virtual_mode=True
    )

    code_index_tools = await load_codebase_memory_tools()

    return create_deep_agent(
        model=load_model(),
        tools=[*DEEP_AGENT_TOOLS, *code_index_tools],
        system_prompt=SYSTEM_PROMPT,
        skills=get_skill_directories() or None,
        backend=backend,
        checkpointer=InMemorySaver(),
        name="CodingAgent111"
    )
