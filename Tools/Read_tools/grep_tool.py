import re

from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class GrepInput(BaseModel):

    pattern: str = Field(
        description=(
            "Text or regular expression to search for. "
            "Examples: 'UserService', 'login', "
            "'def .*handler'."
        )
    )

    path: str = Field(
        default=".",
        description=(
            "Directory to search, relative to project root. "
            "Example: 'src'."
        )
    )

    max_results: int = Field(
        default=50,
        ge=1,
        le=200,
        description=(
            "Maximum number of matching lines to return."
        )
    )


@tool(args_schema=GrepInput)
def grep(
    pattern: str,
    path: str = ".",
    max_results: int = 50
) -> str:
    """
    Search text recursively through project files.

    Use this tool to locate classes, functions, variables,
    API routes, error messages, configuration keys, or
    other code before reading specific files.
    """

    # --------------------------------------------------------
    # 1. 构造搜索目录
    # --------------------------------------------------------

    root = (PROJECT_ROOT / path).resolve()


    # --------------------------------------------------------
    # 2. 防止搜索项目目录之外
    # --------------------------------------------------------

    try:
        root.relative_to(PROJECT_ROOT)
    except ValueError:
        return f"Access denied: {path}"


    if not root.exists():

        return (
            f"Search path does not exist: {path}"
        )


    # --------------------------------------------------------
    # 3. 把用户 pattern 编译成正则表达式
    #
    # re.compile()
    #
    # 之后就可以：
    #
    # regex.search(line)
    #
    # 判断某一行是否匹配。
    # --------------------------------------------------------

    try:

        regex = re.compile(
            pattern,
            re.IGNORECASE
        )

    except re.error as e:

        return (
            f"Invalid regular expression: {e}"
        )


    matches = []


    # --------------------------------------------------------
    # 4. 忽略这些目录
    #
    # 否则：
    #
    # node_modules
    # .git
    # target
    #
    # 可能产生几十万文件。
    # --------------------------------------------------------

    ignored_dirs = {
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


    # --------------------------------------------------------
    # 5. 递归遍历
    #
    # rglob("*")
    #
    # 相当于：
    #
    # 当前目录及所有子目录中的所有文件。
    # --------------------------------------------------------

    for file_path in root.rglob("*"):

        # 不是文件就跳过
        if not file_path.is_file():
            continue


        # ----------------------------------------------------
        # 判断路径中是否包含应该忽略的目录
        # ----------------------------------------------------

        if any(
            part in ignored_dirs
            for part in file_path.parts
        ):
            continue


        try:

            content = file_path.read_text(
                encoding="utf-8",
                errors="ignore"
            )

        except Exception:

            # 二进制文件、权限异常等
            # 直接跳过
            continue


        # ----------------------------------------------------
        # 6. 一行一行搜索
        # ----------------------------------------------------

        for line_number, line in enumerate(
            content.splitlines(),
            start=1
        ):

            if regex.search(line):

                relative = file_path.relative_to(
                    PROJECT_ROOT
                )

                matches.append(
                    f"{relative}:{line_number}: "
                    f"{line.strip()}"
                )


                # ------------------------------------------------
                # 防止返回结果太多，占满 LLM context
                # ------------------------------------------------

                if len(matches) >= max_results:

                    return (
                        "\n".join(matches)
                        +
                        "\n\n"
                        f"Result limit reached: "
                        f"{max_results}"
                    )


    if not matches:

        return (
            f"No matches found for pattern: "
            f"{pattern}"
        )


    return "\n".join(matches)