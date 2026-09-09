"""项目内 Shell 命令执行工具。"""

import asyncio

from langchain.tools import tool
from pydantic import BaseModel, Field

from Tools.Read_tools._common import PROJECT_ROOT
from Tools.tool_runtime import DEFAULT_TOOL_TIMEOUT


class BashInput(BaseModel):
    command: str = Field(description="要在项目根目录执行的 Shell 命令。")
    timeout: int = Field(
        default=DEFAULT_TOOL_TIMEOUT,
        ge=1,
        le=300,
        description="命令最长执行时间（秒）。",
    )


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    """停止子进程并等待清理，避免超时任务残留。"""

    if process.returncode is not None:
        return

    try:
        process.terminate()
        await asyncio.wait_for(process.wait(), timeout=3)
    except ProcessLookupError:
        return
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()


def _decode_output(value: bytes) -> str:
    """使用 UTF-8 解码命令输出，并容忍异常字节。"""

    return value.decode("utf-8", errors="replace")


def _format_result(command: str, returncode: int | None, stdout: str, stderr: str) -> str:
    """统一格式化命令执行结果，便于 Agent 判断命令是否成功。"""

    return (
        f"COMMAND:\n{command}\n\n"
        f"EXIT CODE:\n{returncode}\n\n"
        f"STDOUT:\n{stdout}\n\n"
        f"STDERR:\n{stderr}"
    ).strip()


@tool(args_schema=BashInput)
async def bash(command: str, timeout: int = DEFAULT_TOOL_TIMEOUT) -> str:
    """在项目根目录执行命令并返回退出码、标准输出和错误输出。"""

    process: asyncio.subprocess.Process | None = None
    try:
        # 固定工作目录，确保测试、编译和脚本都作用于当前项目。
        process = await asyncio.create_subprocess_shell(
            command,
            cwd=PROJECT_ROOT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            process.communicate(),
            timeout=timeout,
        )

        stdout = _decode_output(stdout_bytes)
        stderr = _decode_output(stderr_bytes)
        return _format_result(command, process.returncode, stdout, stderr)
    except asyncio.TimeoutError:
        if process is not None:
            await _stop_process(process)
        return f"Command timed out after {timeout} seconds:\n{command}"
    except asyncio.CancelledError:
        if process is not None:
            await _stop_process(process)
        raise
    except Exception as error:
        return f"Command execution failed:\n{command}\n\nError: {error}"
