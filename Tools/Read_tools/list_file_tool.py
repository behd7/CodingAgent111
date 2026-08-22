from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


# ============================================================
# Coding Agent 的工作目录
#
# Path.cwd()
# 表示当前 Python 程序启动时所在的目录。
#
# 比如：
#
# D:/projects/my-agent
#
# 那么 Agent 只能查看这个目录下面的文件。
# ============================================================

PROJECT_ROOT = Path.cwd().resolve()


# ============================================================
# 定义工具参数
# ============================================================

class ListFilesInput(BaseModel):

    path: str = Field(
        default=".",
        description=(
            "Directory path relative to the project root. "
            "Use '.' for the project root. "
            "Examples: '.', 'src', 'src/main/java'."
        )
    )


# ============================================================
# list_files 工具
# ============================================================

@tool(args_schema=ListFilesInput)
def list_files(path: str = ".") -> str:
    """
    List files and directories inside a project directory.

    Use this tool when you need to inspect the repository structure
    or discover what files exist before reading them.
    """

    # --------------------------------------------------------
    # 1. 根据用户输入构造真正的文件路径
    #
    # 比如：
    #
    # PROJECT_ROOT = /project
    # path = src
    #
    # 最终：
    #
    # /project/src
    # --------------------------------------------------------

    target = (PROJECT_ROOT / path).resolve()


    # --------------------------------------------------------
    # 2. 防止路径逃逸
    #
    # 例如模型传：
    #
    # ../../Windows
    #
    # resolve() 后可能跑到项目目录之外。
    #
    # 这里要求最终路径必须仍然属于 PROJECT_ROOT。
    # --------------------------------------------------------

    try:
        target.relative_to(PROJECT_ROOT)
    except ValueError:
        return (
            f"Access denied: '{path}' is outside "
            f"the project root."
        )


    # --------------------------------------------------------
    # 3. 检查路径是否存在
    # --------------------------------------------------------

    if not target.exists():
        return f"Directory does not exist: {path}"


    # --------------------------------------------------------
    # 4. 必须是目录
    # --------------------------------------------------------

    if not target.is_dir():
        return f"Path is not a directory: {path}"


    # --------------------------------------------------------
    # 5. 获取目录里的所有直接子项
    #
    # iterdir()：
    #
    # 只遍历当前这一层
    #
    # 不会递归遍历整个项目。
    #
    # 这是故意的，因为大型项目如果一次性递归，
    # 输出可能非常大。
    # --------------------------------------------------------

    entries = sorted(
        target.iterdir(),
        key=lambda p: (
            not p.is_dir(),
            p.name.lower()
        )
    )


    # --------------------------------------------------------
    # 6. 构造返回结果
    #
    # 目录：
    #
    # [DIR] src
    #
    # 文件：
    #
    # [FILE] main.py
    # --------------------------------------------------------

    result = []

    for entry in entries:

        relative_path = entry.relative_to(PROJECT_ROOT)

        if entry.is_dir():

            result.append(
                f"[DIR]  {relative_path}"
            )

        else:

            result.append(
                f"[FILE] {relative_path}"
            )


    # --------------------------------------------------------
    # 7. 如果目录为空
    # --------------------------------------------------------

    if not result:
        return f"Directory is empty: {path}"


    # --------------------------------------------------------
    # 8. 返回字符串
    #
    # Tool 最终结果会作为 ToolMessage
    # 重新发送给 LLM。
    # --------------------------------------------------------

    return "\n".join(result)