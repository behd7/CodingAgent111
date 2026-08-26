from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from langgraph.checkpoint.memory import InMemorySaver

from codebase_memory import load_codebase_memory_tools
from settings import load_model
from Tools import DEEP_AGENT_TOOLS


PROJECT_MARKERS = (
    ".git",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "package.json",
    "Cargo.toml",
    "go.mod",
    ".hg",
)


def detect_project_root(start: Path | None = None) -> Path:
    """Find the nearest ancestor containing a project marker."""

    start = (start or Path.cwd()).resolve()
    current = start

    while True:
        if any((current / marker).exists() for marker in PROJECT_MARKERS):
            return current

        if current.parent == current:
            return start

        current = current.parent


PROJECT_ROOT = detect_project_root()


SKILL_DIRECTORY_CANDIDATES = (
    "skills",
    ".agents/skills",
    ".codex/skills",
)


INSTRUCTION_FILES = (
    "AGENTS.override.md",
    "AGENTS.md",
    "AGENTS.MD",
    "CLAUDE.md",
    "CLAUDE.MD",
)


def _first_instruction_in(directory: Path) -> tuple[str, str] | None:
    """Return the first matching instruction file in a directory."""

    for name in INSTRUCTION_FILES:
        path = directory / name

        if not path.is_file():
            continue

        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError:
            return None

        if content:
            return name, content

    return None


def load_project_instructions(
    start: Path | None = None,
    root: Path = PROJECT_ROOT,
) -> str:
    """Load project instructions from start directory up to project root."""

    root = root.resolve()
    start = (start or Path.cwd()).resolve()

    try:
        start.relative_to(root)
    except ValueError:
        start = root

    blocks: list[str] = []

    current = start

    while True:
        found = _first_instruction_in(current)

        if found:
            name, content = found
            file_path = (current / name).resolve()

            blocks.append(
                f'<project_instructions path="{file_path}">\n'
                f"{content}\n"
                "</project_instructions>"
            )

        if current == root:
            break

        current = current.parent

    if not blocks:
        return ""

    body = "\n\n".join(blocks)

    return (
        "Project instructions are provided below. "
        "For a given file, follow the deepest applicable instruction block.\n"
        "<project_context>\n\n"
        f"{body}\n\n"
        "</project_context>"
    )


def build_system_prompt() -> str:
    """Build the Coding Agent system prompt."""

    base = """You are a Coding Agent working inside a project.

Use the provided tools to inspect, modify, and verify the project.

For code changes:

- Inspect relevant files first.
- Make targeted edits.
- Run appropriate tests or checks before reporting completion.

For repository-wide structural questions, prefer the code index tools:

- get_architecture for a repository overview.
- search_graph for definitions and structural search.
- trace_path for callers and callees.
- get_code_snippet before editing a symbol.
- detect_changes for change impact.

The code index is a navigation aid.
Read the relevant source files before making changes,
and use normal file tools to modify and verify code.
"""

    instructions = load_project_instructions()

    if not instructions:
        return base

    return f"{base}\n\n{instructions}"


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
        virtual_mode=True,
    )

    code_index_tools = await load_codebase_memory_tools()

    return create_deep_agent(
        model=load_model(),
        tools=[
            *DEEP_AGENT_TOOLS,
            *code_index_tools,
        ],
        system_prompt=build_system_prompt(),
        skills=get_skill_directories() or None,
        backend=backend,
        checkpointer=InMemorySaver(),
        name="CodingAgent111",
    )