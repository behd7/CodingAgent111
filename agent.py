from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from langgraph.checkpoint.memory import InMemorySaver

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
"""


def get_skill_directories() -> list[str]:
    """Return existing project Skill directories as virtual paths."""

    return [
        "/" + directory
        for directory in SKILL_DIRECTORY_CANDIDATES
        if (PROJECT_ROOT / directory).is_dir()
    ]


def build_agent():
    """Create the Deep Agent with native Skill loading."""

    backend = FilesystemBackend(
        root_dir=PROJECT_ROOT,
        virtual_mode=True
    )


    return create_deep_agent(
        model=load_model(),
        tools=DEEP_AGENT_TOOLS,
        system_prompt=SYSTEM_PROMPT,
        skills=get_skill_directories() or None,
        backend=backend,
        checkpointer=InMemorySaver(),
        name="CodingAgent111"
    )
