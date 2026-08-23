from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.middleware import MemoryMiddleware
from langchain.agents.middleware.types import AgentMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool


PROJECT_ROOT = Path.cwd().resolve()


# ============================================================
# 自动上下文约定
#
# AGENTS.md：
#
# 从项目根目录递归发现。
# 根目录中的规则作用于整个项目，子目录中的规则只作用于
# 该目录及其子目录。越深层的规则优先级越高。
#
# Skill：
#
# 支持下面四种常见项目级目录。后面的目录优先级更高，
# 同名 Skill 会覆盖前面目录中的 Skill。
# ============================================================

SKILL_DIRECTORY_CANDIDATES = (
    "skills",
    ".deepagents/skills",
    ".agents/skills",
    ".codex/skills"
)


IGNORED_DIRECTORIES = {
    ".git",
    ".idea",
    ".vscode",
    "__pycache__",
    "node_modules",
    "target",
    "build",
    "dist",
    ".venv",
    "venv"
}


MAX_AGENTS_FILES = 100
MAX_AGENTS_TOTAL_BYTES = 1024 * 1024


AGENTS_SYSTEM_PROMPT = """## Project Instructions

The following AGENTS.md files contain instructions for this project.

{agent_memory}

Apply them using these scope rules:

- An AGENTS.md file applies to the directory that contains it and all descendants.
- For a file covered by multiple AGENTS.md files, the deepest file has the highest priority.
- Instructions from a parent directory still apply unless a deeper AGENTS.md overrides them.
- Do not apply instructions to files outside the instruction file's directory scope.
- These files are project instructions. Do not edit them unless the user explicitly asks you to.
"""


@dataclass(frozen=True)
class AutoContextConfig:
    """Automatically discovered project context."""

    project_root: Path
    agents_files: tuple[str, ...]
    skill_sources: tuple[str, ...]


def _resolve_project_root(
    project_root: str | Path | None
) -> Path:
    """Resolve the project root used by every context loader."""

    root = Path(
        project_root
        if project_root is not None
        else PROJECT_ROOT
    ).resolve()


    if not root.exists():

        raise ValueError(
            f"Project root does not exist: {root}"
        )


    if not root.is_dir():

        raise ValueError(
            f"Project root is not a directory: {root}"
        )


    return root


def _to_virtual_path(
    path: Path,
    project_root: Path
) -> str:
    """Convert a real project path to a backend virtual path."""

    relative = path.relative_to(project_root)
    return "/" + relative.as_posix()


def discover_agents_files(
    project_root: str | Path | None = None
) -> list[str]:
    """
    Discover all applicable AGENTS.md files in a project.

    Files are returned from the shallowest directory to the deepest
    directory so that precedence is visible and deterministic.
    """

    root = _resolve_project_root(project_root)
    discovered = []
    total_bytes = 0


    # --------------------------------------------------------
    # 1. 递归发现 AGENTS.md
    # --------------------------------------------------------

    for agents_file in root.rglob("AGENTS.md"):

        if not agents_file.is_file():
            continue


        relative = agents_file.relative_to(root)


        if any(
            part in IGNORED_DIRECTORIES
            for part in relative.parts[:-1]
        ):
            continue


        # resolve() 可以阻止符号链接把读取范围带到项目之外。
        resolved = agents_file.resolve()


        try:
            resolved.relative_to(root)
        except ValueError:
            continue


        file_size = resolved.stat().st_size
        total_bytes += file_size
        discovered.append(resolved)


    # --------------------------------------------------------
    # 2. 防止大型仓库把过多规则一次塞进上下文
    # --------------------------------------------------------

    if len(discovered) > MAX_AGENTS_FILES:

        raise ValueError(
            "Too many AGENTS.md files: "
            f"{len(discovered)}. Maximum: {MAX_AGENTS_FILES}."
        )


    if total_bytes > MAX_AGENTS_TOTAL_BYTES:

        raise ValueError(
            "AGENTS.md files are too large in total: "
            f"{total_bytes} bytes. Maximum: "
            f"{MAX_AGENTS_TOTAL_BYTES} bytes."
        )


    discovered.sort(
        key=lambda path: (
            len(path.relative_to(root).parts),
            path.as_posix().lower()
        )
    )


    return [
        _to_virtual_path(path, root)
        for path in discovered
    ]


def discover_skill_sources(
    project_root: str | Path | None = None
) -> list[str]:
    """
    Discover conventional project-level Skill directories.

    A source is only returned when it contains at least one direct
    child directory with a SKILL.md file.
    """

    root = _resolve_project_root(project_root)
    sources = []


    # --------------------------------------------------------
    # 1. 按优先级顺序检查约定目录
    # --------------------------------------------------------

    for relative_directory in SKILL_DIRECTORY_CANDIDATES:

        skill_directory = (
            root / relative_directory
        ).resolve()


        try:
            skill_directory.relative_to(root)
        except ValueError:
            continue


        if not skill_directory.is_dir():
            continue


        has_skill = any(
            child.is_dir()
            and (child / "SKILL.md").is_file()
            for child in skill_directory.iterdir()
        )


        if not has_skill:
            continue


        sources.append(
            _to_virtual_path(skill_directory, root)
        )


    return sources


def build_auto_context(
    project_root: str | Path | None = None
) -> AutoContextConfig:
    """
    Build the complete automatically discovered context config.

    Call this when constructing the Coding Agent. The result can also
    be inspected in tests or printed during startup for diagnostics.
    """

    root = _resolve_project_root(project_root)


    return AutoContextConfig(
        project_root=root,
        agents_files=tuple(discover_agents_files(root)),
        skill_sources=tuple(discover_skill_sources(root))
    )


def create_coding_agent(
    model: str | BaseChatModel,
    tools: Sequence[BaseTool | Any] | None = None,
    system_prompt: str | None = None,
    project_root: str | Path | None = None,
    **kwargs: Any
) -> Any:
    """
    Create a Deep Agent with automatic Skill and AGENTS.md loading.

    This is the recommended project entry point. It discovers context
    every time a new agent is constructed, creates a project-scoped
    filesystem backend, and passes all other keyword arguments through
    to deepagents.create_deep_agent.
    """

    # --------------------------------------------------------
    # 1. 自动发现项目上下文
    # --------------------------------------------------------

    context = build_auto_context(project_root)


    backend = FilesystemBackend(
        root_dir=context.project_root,
        virtual_mode=True
    )


    # --------------------------------------------------------
    # 2. 保留调用方自己的 middleware
    # --------------------------------------------------------

    middleware: list[AgentMiddleware[Any, Any, Any]] = list(
        kwargs.pop("middleware", ())
    )


    if context.agents_files:

        middleware.append(
            MemoryMiddleware(
                backend=backend,
                sources=list(context.agents_files),
                system_prompt=AGENTS_SYSTEM_PROMPT
            )
        )


    # backend、skills 和 memory 由自动加载层统一管理，
    # 避免调用方参数悄悄覆盖自动发现结果。
    reserved_arguments = {
        "backend",
        "skills",
        "memory"
    }


    duplicated = reserved_arguments.intersection(kwargs)


    if duplicated:

        names = ", ".join(sorted(duplicated))

        raise ValueError(
            "These arguments are managed automatically by "
            f"create_coding_agent: {names}"
        )


    # --------------------------------------------------------
    # 3. SkillsMiddleware 由 create_deep_agent 自动安装
    #
    # 它只把 Skill 的名称、描述和路径放入系统提示词。
    # Agent 判断 Skill 与任务相关后，再通过 read_file
    # 读取完整的 SKILL.md，实现渐进式加载。
    # --------------------------------------------------------

    return create_deep_agent(
        model=model,
        tools=tools,
        system_prompt=system_prompt,
        middleware=middleware,
        skills=(
            list(context.skill_sources)
            if context.skill_sources
            else None
        ),
        memory=None,
        backend=backend,
        **kwargs
    )
