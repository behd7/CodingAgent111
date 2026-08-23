import subprocess

from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()
MAX_OUTPUT_CHARACTERS = 30000


class GitStatusInput(BaseModel):

    include_untracked: bool = Field(
        default=True,
        description=(
            "Whether untracked files should be included."
        )
    )


class GitDiffInput(BaseModel):

    path: str | None = Field(
        default=None,
        description=(
            "Optional file or directory path relative to "
            "project root. Use null to inspect all changes."
        )
    )

    staged: bool = Field(
        default=False,
        description=(
            "Whether to show staged changes instead of "
            "unstaged changes."
        )
    )


def _run_git(arguments: list[str]) -> str:
    """Run one fixed Git command without a shell."""

    try:

        result = subprocess.run(
            ["git", *arguments],
            shell=False,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=30
        )


    except subprocess.TimeoutExpired:
        return "Git command timed out after 30 seconds."


    except Exception as e:

        return (
            "Git command execution failed.\n"
            f"Error: {e}"
        )


    output = result.stdout


    # 成功命令只返回标准输出，避免 Git 的环境警告
    # 混入 status 或 diff 结果，干扰 Agent 判断。
    if result.returncode != 0 and result.stderr:

        if output:
            output += "\n"

        output += f"STDERR:\n{result.stderr}"


    output = output.strip()


    if len(output) > MAX_OUTPUT_CHARACTERS:

        output = (
            output[:MAX_OUTPUT_CHARACTERS]
            + "\n\nOutput truncated at "
            + f"{MAX_OUTPUT_CHARACTERS} characters."
        )


    if result.returncode != 0:

        return (
            f"Git command failed with exit code "
            f"{result.returncode}.\n{output}"
        ).strip()


    return output


@tool(args_schema=GitStatusInput)
def git_status(include_untracked: bool = True) -> str:
    """
    Show the current Git working tree status.

    Use this tool before and after editing files to understand
    which changes belong to the current task.
    """

    arguments = ["status", "--short"]


    if not include_untracked:
        arguments.append("--untracked-files=no")


    output = _run_git(arguments)


    if not output:
        return "Working tree is clean."


    return output


@tool(args_schema=GitDiffInput)
def git_diff(
    path: str | None = None,
    staged: bool = False
) -> str:
    """
    Show Git changes in the project or in one project path.

    Use this tool after editing code to review the exact changes
    before running tests or reporting completion.
    """

    arguments = ["diff", "--no-ext-diff", "--"]


    if staged:
        arguments.insert(1, "--cached")


    if path is not None:

        target = (PROJECT_ROOT / path).resolve()


        try:
            relative = target.relative_to(PROJECT_ROOT)
        except ValueError:
            return f"Access denied: {path}"


        arguments.append(str(relative))


    output = _run_git(arguments)


    if not output:

        if staged:
            return "No staged changes found."

        return "No unstaged changes found."


    return output
