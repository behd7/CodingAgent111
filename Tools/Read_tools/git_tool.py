"""项目 Git 状态和差异查看工具。"""

import subprocess

from langchain.tools import tool
from pydantic import BaseModel, Field

from Tools.Read_tools._common import PROJECT_ROOT, resolve_project_path


MAX_OUTPUT_CHARACTERS = 30_000
GIT_TIMEOUT_SECONDS = 30


class GitStatusInput(BaseModel):
    include_untracked: bool = Field(
        default=True,
        description="是否包含未跟踪文件。",
    )


class GitDiffInput(BaseModel):
    path: str | None = Field(
        default=None,
        description="可选的项目内文件或目录路径；为空时查看全部改动。",
    )
    staged: bool = Field(
        default=False,
        description="是否查看已暂存改动，而不是工作区改动。",
    )


def _truncate_output(output: str) -> str:
    """限制 Git 输出长度，避免大量差异占满 Agent 上下文。"""

    if len(output) <= MAX_OUTPUT_CHARACTERS:
        return output
    return (
        output[:MAX_OUTPUT_CHARACTERS]
        + f"\n\nOutput truncated at {MAX_OUTPUT_CHARACTERS} characters."
    )


def _run_git(arguments: list[str]) -> str:
    """在项目根目录执行固定参数的 Git 命令，不经过 Shell。"""

    try:
        result = subprocess.run(
            ["git", *arguments],
            shell=False,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return f"Git command timed out after {GIT_TIMEOUT_SECONDS} seconds."
    except OSError as error:
        return f"Git command execution failed.\nError: {error}"

    output = result.stdout
    # 只有失败时附加 stderr，避免环境警告污染正常的 status/diff 结果。
    if result.returncode != 0 and result.stderr:
        output = f"{output}\nSTDERR:\n{result.stderr}" if output else f"STDERR:\n{result.stderr}"

    output = _truncate_output(output.strip())
    if result.returncode != 0:
        return f"Git command failed with exit code {result.returncode}.\n{output}".strip()
    return output


@tool(args_schema=GitStatusInput)
def git_status(include_untracked: bool = True) -> str:
    """查看项目当前 Git 工作区状态。"""

    arguments = ["status", "--short"]
    if not include_untracked:
        arguments.append("--untracked-files=no")

    output = _run_git(arguments)
    return output or "Working tree is clean."


@tool(args_schema=GitDiffInput)
def git_diff(path: str | None = None, staged: bool = False) -> str:
    """查看项目改动，可选已暂存状态和项目内路径。"""

    arguments = ["diff"]
    if staged:
        arguments.append("--cached")
    arguments.extend(["--no-ext-diff", "--"])

    if path is not None:
        target = resolve_project_path(path)
        if target is None:
            return f"Access denied: {path}"
        arguments.append(str(target.relative_to(PROJECT_ROOT)))

    output = _run_git(arguments)
    if output:
        return output
    return "No staged changes found." if staged else "No unstaged changes found."
