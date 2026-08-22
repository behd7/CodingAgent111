from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class ReadFileInput(BaseModel):

    path: str = Field(
        description=(
            "File path relative to the project root. "
            "Example: 'src/main.py'."
        )
    )

    start_line: int = Field(
        default=1,
        ge=1,
        description=(
            "First line to read. "
            "Line numbers start from 1."
        )
    )

    end_line: int = Field(
        default=200,
        ge=1,
        description=(
            "Last line to read, inclusive. "
            "Use a reasonable range to avoid reading "
            "very large files into context."
        )
    )


@tool(args_schema=ReadFileInput)
def read_file(
    path: str,
    start_line: int = 1,
    end_line: int = 200
) -> str:
    """
    Read part of a text file from the project.

    Use this tool after locating a relevant file.
    Prefer reading only the necessary line range instead of
    loading a very large file entirely.
    """

    # --------------------------------------------------------
    # 1. 构造绝对路径
    # --------------------------------------------------------

    target = (PROJECT_ROOT / path).resolve()


    # --------------------------------------------------------
    # 2. 防止读取项目目录外的文件
    # --------------------------------------------------------

    try:
        target.relative_to(PROJECT_ROOT)
    except ValueError:
        return f"Access denied: {path}"


    # --------------------------------------------------------
    # 3. 文件必须存在
    # --------------------------------------------------------

    if not target.exists():
        return f"File does not exist: {path}"


    # --------------------------------------------------------
    # 4. 不能是目录
    # --------------------------------------------------------

    if not target.is_file():
        return f"Path is not a file: {path}"


    # --------------------------------------------------------
    # 5. start_line 不能大于 end_line
    # --------------------------------------------------------

    if start_line > end_line:
        return (
            "Invalid line range: "
            "start_line must be <= end_line."
        )


    try:

        # ----------------------------------------------------
        # 6. 读取文本
        #
        # errors="replace"
        #
        # 表示遇到无法解析的字符时，
        # 不直接抛异常，而是使用替代字符。
        #
        # 对 Coding Agent 来说更稳定。
        # ----------------------------------------------------

        content = target.read_text(
            encoding="utf-8",
            errors="replace"
        )

    except Exception as e:

        return (
            f"Failed to read file: {path}\n"
            f"Error: {e}"
        )


    # --------------------------------------------------------
    # 7. splitlines()
    #
    # 把：
    #
    # hello
    # world
    #
    # 转换为：
    #
    # ["hello", "world"]
    # --------------------------------------------------------

    lines = content.splitlines()


    # --------------------------------------------------------
    # 8. 防止请求超出文件范围
    # --------------------------------------------------------

    if start_line > len(lines):

        return (
            f"start_line {start_line} exceeds "
            f"file length {len(lines)}."
        )


    # Python list 下标从 0 开始
    #
    # 用户的行号从 1 开始
    #
    # 所以：
    #
    # start_line - 1

    selected_lines = lines[
        start_line - 1:end_line
    ]


    # --------------------------------------------------------
    # 9. 给代码添加行号
    #
    # 返回：
    #
    # 10 | public void test() {
    # 11 |     ...
    #
    # 这样 LLM 后续修改代码时更容易定位。
    # --------------------------------------------------------

    output = []

    for line_number, line in enumerate(
        selected_lines,
        start=start_line
    ):

        output.append(
            f"{line_number:4} | {line}"
        )


    return "\n".join(output)