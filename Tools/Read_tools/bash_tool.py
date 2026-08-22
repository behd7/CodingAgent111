import subprocess

from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class BashInput(BaseModel):

    command: str = Field(
        description=(
            "Shell command to execute inside the project root. "
            "Examples: "
            "'git status', "
            "'pytest', "
            "'mvn test', "
            "'python main.py'."
        )
    )

    timeout: int = Field(
        default=60,
        ge=1,
        le=300,
        description=(
            "Maximum command execution time in seconds."
        )
    )


@tool(args_schema=BashInput)
def bash(
    command: str,
    timeout: int = 60
) -> str:
    """
    Execute a shell command inside the project directory.

    Use this tool to:
    - run tests
    - compile code
    - inspect git status
    - inspect git diff
    - execute scripts
    - run project commands

    Returns command exit code, stdout and stderr.
    """

    try:

        # ----------------------------------------------------
        # subprocess.run()
        #
        # 启动一个新的系统进程来执行命令。
        #
        # command：
        #
        # 比如：
        #
        # mvn test
        # pytest
        # git diff
        #
        #
        # cwd=PROJECT_ROOT
        #
        # 表示命令始终在 Coding Agent 项目目录执行。
        #
        #
        # shell=True
        #
        # 表示让系统 Shell 解析命令。
        #
        # Windows：
        # cmd / PowerShell 环境相关
        #
        # Linux：
        # 通常 /bin/sh
        #
        #
        # capture_output=True
        #
        # 捕获：
        #
        # stdout
        # stderr
        #
        #
        # text=True
        #
        # 返回 Python 字符串，
        # 而不是 bytes。
        # ----------------------------------------------------

        result = subprocess.run(
            command,
            shell=True,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=timeout
        )


        # ----------------------------------------------------
        # returncode
        #
        # 一般：
        #
        # 0
        # 表示执行成功
        #
        # 非0
        # 表示执行失败
        # ----------------------------------------------------

        output = f"""
COMMAND:
{command}

EXIT CODE:
{result.returncode}

STDOUT:
{result.stdout}

STDERR:
{result.stderr}
""".strip()


        return output


    # --------------------------------------------------------
    # 命令超时
    # --------------------------------------------------------

    except subprocess.TimeoutExpired:

        return (
            f"Command timed out after "
            f"{timeout} seconds:\n"
            f"{command}"
        )


    # --------------------------------------------------------
    # 其他异常
    # --------------------------------------------------------

    except Exception as e:

        return (
            f"Command execution failed:\n"
            f"{command}\n\n"
            f"Error: {e}"
        )