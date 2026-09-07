"""项目文件移动工具。"""

from langchain.tools import tool
from pydantic import BaseModel, Field

from Tools.Read_tools._common import resolve_project_path


class MoveFileInput(BaseModel):
    source: str = Field(description="项目内待移动文件的路径。")
    destination: str = Field(description="项目内目标文件路径。")


@tool(args_schema=MoveFileInput)
def move_file(source: str, destination: str) -> str:
    """在项目内安全移动或重命名单个文件，不覆盖已有目标。"""

    source_path = resolve_project_path(source)
    if source_path is None:
        return f"Access denied: {source}"

    destination_path = resolve_project_path(destination)
    if destination_path is None:
        return f"Access denied: {destination}"

    if not source_path.exists():
        return f"File does not exist: {source}"
    if not source_path.is_file():
        return f"Path is not a file: {source}"
    if destination_path.exists():
        return f"Move failed: destination already exists: {destination}"

    try:
        # 移动前创建目标目录；先检查目标存在性，避免覆盖用户文件。
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.replace(destination_path)
    except OSError as error:
        return f"Failed to move file: {source}\nError: {error}"

    return f"Successfully moved file: {source} -> {destination}"
