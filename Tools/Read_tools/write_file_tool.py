from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class WriteFileInput(BaseModel):

    path: str = Field(
        description=(
            "File path relative to project root. "
            "Example: 'src/utils.py'."
        )
    )

    content: str = Field(
        description=(
            "Complete content that should be written "
            "to the file."
        )
    )


@tool(args_schema=WriteFileInput)
def write_file(
    path: str,
    content: str
) -> str:
    """
    Create or completely overwrite a project file.

    Use this tool when creating a new file or when replacing
    the full contents of an existing file.

    Prefer edit_file for small modifications to existing files.
    """

    # --------------------------------------------------------
    # 1. 构造路径
    # --------------------------------------------------------

    target = (PROJECT_ROOT / path).resolve()


    # --------------------------------------------------------
    # 2. 防止路径逃逸
    # --------------------------------------------------------

    try:
        target.relative_to(PROJECT_ROOT)
    except ValueError:
        return f"Access denied: {path}"


    try:

        # ----------------------------------------------------
        # 3. 如果父目录不存在，自动创建
        #
        # 比如：
        #
        # path =
        # src/utils/helpers.py
        #
        # 但是：
        #
        # src/utils
        #
        # 还不存在。
        #
        # mkdir(parents=True)
        #
        # 会递归创建目录。
        # ----------------------------------------------------

        target.parent.mkdir(
            parents=True,
            exist_ok=True
        )


        # ----------------------------------------------------
        # 4. 写入文件
        #
        # 如果文件不存在：
        # 创建。
        #
        # 如果已经存在：
        # 完全覆盖。
        # ----------------------------------------------------

        target.write_text(
            content,
            encoding="utf-8"
        )


        relative = target.relative_to(
            PROJECT_ROOT
        )


        return (
            f"Successfully wrote file: "
            f"{relative}\n"
            f"Characters written: "
            f"{len(content)}"
        )


    except Exception as e:

        return (
            f"Failed to write file: {path}\n"
            f"Error: {e}"
        )