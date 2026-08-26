import asyncio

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


async def _stop_process(
    process: asyncio.subprocess.Process
):
    """Stop an asynchronous subprocess and wait for cleanup."""

    if process.returncode is not None:
        return


    process.terminate()


    try:

        await asyncio.wait_for(
            process.wait(),
            timeout=3
        )


    except asyncio.TimeoutError:

        process.kill()
        await process.wait()


@tool(args_schema=BashInput)
async def bash(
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

    process = None


    try:

        # ----------------------------------------------------
        # asyncio.create_subprocess_shell()
        #
        # 异步启动一个新的系统进程来执行命令。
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
        # stdout / stderr = PIPE
        #
        # 捕获：
        #
        # stdout
        # stderr
        #
        #
        # communicate() 返回 bytes，完成后统一按 UTF-8
        # 解码，并使用替代字符处理无法解析的内容。
        # ----------------------------------------------------

        process = await asyncio.create_subprocess_shell(
            command,
            cwd=PROJECT_ROOT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )


        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            process.communicate(),
            timeout=timeout
        )


        stdout = stdout_bytes.decode(
            "utf-8",
            errors="replace"
        )

        stderr = stderr_bytes.decode(
            "utf-8",
            errors="replace"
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
{process.returncode}

STDOUT:
{stdout}

STDERR:
{stderr}
""".strip()


        return output


    # --------------------------------------------------------
    # 命令超时
    # --------------------------------------------------------

    except asyncio.TimeoutError:

        if process is not None:
            await _stop_process(process)

        return (
            f"Command timed out after "
            f"{timeout} seconds:\n"
            f"{command}"
        )


    # --------------------------------------------------------
    # Agent 当前 turn 被取消时，终止仍在运行的子进程。
    # --------------------------------------------------------

    except asyncio.CancelledError:

        if process is not None:
            await _stop_process(process)


        raise


    # --------------------------------------------------------
    # 其他异常
    # --------------------------------------------------------

    except Exception as e:

        return (
            f"Command execution failed:\n"
            f"{command}\n\n"
            f"Error: {e}"
        )
