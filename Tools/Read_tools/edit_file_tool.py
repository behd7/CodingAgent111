from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class EditFileInput(BaseModel):

    path: str = Field(
        description=(
            "File path relative to project root."
        )
    )

    old_text: str = Field(
        description=(
            "Exact existing text to replace. "
            "The text must appear exactly once in the file."
        )
    )

    new_text: str = Field(
        description=(
            "Replacement text."
        )
    )


@tool(args_schema=EditFileInput)
def edit_file(
    path: str,
    old_text: str,
    new_text: str
) -> str:
    """
    Replace one exact block of text inside an existing file.

    Use this tool for small and targeted code modifications.

    The old_text must match exactly and must appear exactly once.
    """

    target = (PROJECT_ROOT / path).resolve()


    # --------------------------------------------------------
    # 路径安全
    # --------------------------------------------------------

    try:
        target.relative_to(PROJECT_ROOT)
    except ValueError:
        return f"Access denied: {path}"


    if not target.exists():
        return f"File does not exist: {path}"


    if not target.is_file():
        return f"Path is not a file: {path}"


    try:

        # ----------------------------------------------------
        # 1. 先读取原文件
        # ----------------------------------------------------

        content = target.read_text(
            encoding="utf-8",
            errors="replace"
        )


        # ----------------------------------------------------
        # 2. old_text 出现了几次？
        #
        # 为什么要求必须恰好一次？
        #
        # 假设文件里有：
        #
        # return null;
        #
        # 出现了 10 次。
        #
        # 如果直接 replace，
        # Agent 很可能改错位置。
        #
        # 所以第一版 Coding Agent 中，
        # 最安全的方案就是：
        #
        # 必须唯一匹配。
        # ----------------------------------------------------

        count = content.count(old_text)


        if count == 0:

            return (
                "Edit failed: old_text was not found "
                f"in {path}.\n"
                "Read the file again and provide the "
                "exact existing text."
            )


        if count > 1:

            return (
                f"Edit failed: old_text appears "
                f"{count} times in {path}.\n"
                "Provide a larger and more unique "
                "code block."
            )


        # ----------------------------------------------------
        # 3. 执行替换
        #
        # count=1
        #
        # 表示最多只替换一次。
        # ----------------------------------------------------

        new_content = content.replace(
            old_text,
            new_text,
            1
        )


        # ----------------------------------------------------
        # 4. 写回文件
        # ----------------------------------------------------

        target.write_text(
            new_content,
            encoding="utf-8"
        )


        return (
            f"Successfully edited file: {path}"
        )


    except Exception as e:

        return (
            f"Failed to edit file: {path}\n"
            f"Error: {e}"
        )