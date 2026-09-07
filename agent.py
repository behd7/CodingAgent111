"""组装 Coding Agent 及其项目级上下文。"""

from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from langgraph.checkpoint.memory import InMemorySaver

from codebase_memory import CodebaseMemoryManager
from settings import PROJECT_ROOT, load_model
from Tools import DEEP_AGENT_TOOLS, ToolTimeoutMiddleware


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

CODING_WORKFLOW = """Task workflow:

1. Classify the request. For questions or explanations, inspect evidence and
   answer directly without modifying files. For code changes, continue below.
2. Locate the relevant code. Use the built-in filesystem tools first, and use
   code-index queries for repository-wide structure or call relationships.
3. Form the smallest safe implementation plan. Check callers, configuration,
   and relevant tests before editing.
4. Implement the change with the narrowest suitable tool. Preserve existing
   behavior unless the request explicitly changes it.
5. Verify the result. Review the diff, run the most relevant tests or compile
   checks, and fix failures before reporting completion.
6. Summarize the changed files, verification results, and any remaining risk.

Do not claim a change was made without inspecting the resulting files. Do not
run broad or destructive operations when a targeted operation is sufficient.
"""


def _first_instruction_in(directory: Path) -> tuple[str, str] | None:
    """读取目录中优先级最高且有内容的项目指令文件。"""

    for name in INSTRUCTION_FILES:
        path = directory / name
        if not path.is_file():
            continue

        try:
            content = path.read_text(encoding="utf-8").strip()
        except OSError:
            # 单个指令文件不可读时继续尝试其他候选文件。
            continue
        if content:
            return name, content
    return None


def load_project_instructions(
    start: Path | None = None,
    root: Path = PROJECT_ROOT,
) -> str:
    """从当前目录向上收集项目指令，越深层的规则越优先。"""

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
    """构造 Agent 的基础规则，并附加项目自身的协作约定。"""

    base_prompt = f"""You are a Coding Agent working inside a project.

Use the provided tools to inspect, modify, and verify the project.

{CODING_WORKFLOW}

For repository-wide structural questions, prefer the code index tools:

- get_architecture for a repository overview.
- search_graph for definitions and structural search.
- trace_path for callers and callees.
- get_code_snippet before editing a symbol.
- detect_changes for change impact.

The code index is a navigation aid. Read the relevant source files before
making changes, and use normal file tools to modify and verify code.
"""
    instructions = load_project_instructions()
    return f"{base_prompt}\n\n{instructions}" if instructions else base_prompt


def get_skill_directories() -> list[str]:
    """返回项目中实际存在的 Skill 虚拟路径。"""

    return [
        f"/{directory}"
        for directory in SKILL_DIRECTORY_CANDIDATES
        if (PROJECT_ROOT / directory).is_dir()
    ]


async def build_agent(
    code_index: CodebaseMemoryManager | None = None,
):
    """创建带文件工具、代码索引和会话检查点的 Agent。"""

    backend = FilesystemBackend(root_dir=PROJECT_ROOT, virtual_mode=True)
    code_index = code_index or CodebaseMemoryManager()
    code_index_tools = await code_index.initialize()

    # Agent 只能直接调用只读索引工具，索引更新由 CLI 生命周期显式控制。
    return create_deep_agent(
        model=load_model(),
        tools=[*DEEP_AGENT_TOOLS, *code_index_tools],
        middleware=[ToolTimeoutMiddleware()],
        system_prompt=build_system_prompt(),
        skills=get_skill_directories() or None,
        backend=backend,
        checkpointer=InMemorySaver(),
        name="CodingAgent111",
    )
