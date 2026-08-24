from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from langgraph.checkpoint.memory import InMemorySaver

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
    ".hg"
)


def detect_project_root(start: Path | None = None) -> Path:
    """Nearest ancestor of start that contains a project marker.

    Walks up from the runtime working directory; returns the first directory
    containing a common project file (e.g. .git, pyproject.toml). Falls
    back to the start directory if no marker is found.
    """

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
    ".codex/skills"
)

INSTRUCTION_FILES = (
    "AGENTS.override.md",
    "AGENTS.md",
    "AGENTS.MD",
    "CLAUDE.md",
    "CLAUDE.MD"
)



def _first_instruction_in(directory: Path) -> tuple[str, str] | None:
    """Return (filename, content) for the first existing instruction file.

    INSTRUCTION_FILES is a priority list: only the first file that exists
    in a directory is used; lower-priority candidates are ignored.
    """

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
    root: Path = PROJECT_ROOT
) -> str:
    """Collect instruction files by walking UP from start to root.

    Starts at the runtime current working directory and walks up parent by
    parent until (and including) the project root. At each level the first
    instruction file that exists (by INSTRUCTION_FILES priority) is loaded.
    结果以 <project_context> / <project_instructions path="..."> 的 XML 包裹
    格式返回，最深目录的指令块排在最前，优先级高于更浅的块。
    """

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
            # 使用文件绝对路径作为 path 属性，便于定位
            file_path = (current / name).resolve()
            open_tag = f'<project_instructions path="{file_path}">'
            close_tag = "</project_instructions>"
            blocks.append(open_tag + "\n" + content + "\n" + close_tag)
        if current == root:
            break
        current = current.parent

    if not blocks:
        return ""

    body = "\n\n".join(blocks)
    return (
        "<project_context>\n"
        "\nProject-specific instructions and guidelines:\n\n"
        + body
        + "\n\n</project_context>"
    )


def build_system_prompt() -> str:
    """Base prompt plus project instructions embedded directly.

    项目指令以 <project_context> / <project_instructions> 形式直接嵌入系统
    提示词，Agent 无需再自行检索这些文件。
    """

    base = """You are a Coding Agent working inside a project.

Use the provided tools to inspect, modify, and verify the project.

Project instructions (AGENTS.md / CLAUDE.md) are provided in the
<project_context> block below; you do not need to search for them. For a
given file, follow the most specific (deepest directory) instruction block
that applies; shallower blocks are overridden by deeper ones.

For code changes, inspect relevant files first, make targeted edits,
and run appropriate tests or checks before reporting completion.
"""

    instructions = load_project_instructions()
    if not instructions:
        return base
    prompt = f"{base}\n{instructions}\n"
    print(prompt)
    print("-------------------------------------------------------")
    return prompt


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
        system_prompt=build_system_prompt(),
        skills=get_skill_directories() or None,
        backend=backend,
        checkpointer=InMemorySaver(),
        name="CodingAgent111"
    )
