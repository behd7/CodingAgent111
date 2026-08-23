import fnmatch

from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class GlobFilesInput(BaseModel):

    pattern: str = Field(
        description=(
            "File name pattern to match. "
            "Examples: '**/*.py', '**/*test*', "
            "'src/**/Controller.java'."
        )
    )

    path: str = Field(
        default=".",
        description=(
            "Directory to search, relative to project root. "
            "Use '.' for the project root."
        )
    )

    max_results: int = Field(
        default=200,
        ge=1,
        le=1000,
        description=(
            "Maximum number of matching paths to return."
        )
    )


@tool(args_schema=GlobFilesInput)
def glob_files(
    pattern: str,
    path: str = ".",
    max_results: int = 200
) -> str:
    """
    Find project files by file name pattern.

    Use this tool when you know the file name or extension,
    but do not yet know its exact location.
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
        return f"Search path does not exist: {path}"


    if not root.is_dir():
        return f"Path is not a directory: {path}"


    if not pattern.strip():
        return "Invalid pattern: pattern cannot be empty."


    # --------------------------------------------------------
    # 3. 忽略依赖、构建产物和版本控制目录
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


    matches = []
    normalized_pattern = pattern.replace("\\", "/")


    # --------------------------------------------------------
    # 4. 递归查找并匹配相对路径
    # --------------------------------------------------------

    try:

        for file_path in root.rglob("*"):

            if not file_path.is_file():
                continue


            relative_to_root = file_path.relative_to(root)


            if any(
                part in ignored_dirs
                for part in relative_to_root.parts
            ):
                continue


            candidate = relative_to_root.as_posix()


            # Python 的 fnmatch 中，**/*.py 不会匹配根目录的
            # main.py，所以额外尝试去掉开头的 **/。
            matched = fnmatch.fnmatchcase(
                candidate,
                normalized_pattern
            )


            if (
                not matched
                and normalized_pattern.startswith("**/")
            ):
                matched = fnmatch.fnmatchcase(
                    candidate,
                    normalized_pattern[3:]
                )


            if not matched:
                continue


            relative = file_path.relative_to(PROJECT_ROOT)
            matches.append(str(relative))


        matches.sort(key=str.lower)


    except Exception as e:

        return (
            f"Failed to search files: {path}\n"
            f"Error: {e}"
        )


    if not matches:
        return f"No files matched pattern: {pattern}"


    if len(matches) > max_results:

        selected = matches[:max_results]

        return (
            "\n".join(selected)
            + "\n\n"
            + f"Result limit reached: {max_results}"
        )


    return "\n".join(matches)
