import os

from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class MoveFileInput(BaseModel):

    source: str = Field(
        description=(
            "Existing file path relative to project root."
        )
    )

    destination: str = Field(
        description=(
            "New file path relative to project root."
        )
    )


class DeleteFileInput(BaseModel):

    path: str = Field(
        description=(
            "File path relative to project root. "
            "Directories cannot be deleted by this tool."
        )
    )


def _resolve_project_path(path: str) -> Path | None:
    """Resolve a path and reject paths outside the project."""

    target = (PROJECT_ROOT / path).resolve()


    try:
        target.relative_to(PROJECT_ROOT)
    except ValueError:
        return None


    return target


@tool(args_schema=MoveFileInput)
def move_file(
    source: str,
    destination: str
) -> str:
    """
    Move or rename one project file.

    This tool never overwrites an existing destination file.
    Use it for safe file renames and moves inside the project.
    """

    # --------------------------------------------------------
    # 1. 检查源路径和目标路径
    # --------------------------------------------------------

    source_path = _resolve_project_path(source)
    destination_path = _resolve_project_path(destination)


    if source_path is None:
        return f"Access denied: {source}"


    if destination_path is None:
        return f"Access denied: {destination}"


    if not source_path.exists():
        return f"File does not exist: {source}"


    if not source_path.is_file():
        return f"Path is not a file: {source}"


    if destination_path.exists():

        return (
            "Move failed: destination already exists: "
            f"{destination}"
        )


    try:

        # ----------------------------------------------------
        # 2. 自动创建目标文件的父目录
        # ----------------------------------------------------

        destination_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )


        # ----------------------------------------------------
        # 3. os.replace 在同一个文件系统中完成原子移动
        # ----------------------------------------------------

        os.replace(
            source_path,
            destination_path
        )


        return (
            f"Successfully moved file: "
            f"{source} -> {destination}"
        )


    except Exception as e:

        return (
            f"Failed to move file: {source}\n"
            f"Error: {e}"
        )


@tool(args_schema=DeleteFileInput)
def delete_file(path: str) -> str:
    """
    Delete one project file.

    This tool cannot delete directories and does not support
    recursive deletion.
    """

    target = _resolve_project_path(path)


    # --------------------------------------------------------
    # 1. 路径必须位于项目目录中
    # --------------------------------------------------------

    if target is None:
        return f"Access denied: {path}"


    if not target.exists():
        return f"File does not exist: {path}"


    if not target.is_file():

        return (
            "Delete failed: directories cannot be deleted "
            f"by this tool: {path}"
        )


    try:

        # ----------------------------------------------------
        # 2. 只删除单个普通文件
        # ----------------------------------------------------

        target.unlink()


        return f"Successfully deleted file: {path}"


    except Exception as e:

        return (
            f"Failed to delete file: {path}\n"
            f"Error: {e}"
        )
