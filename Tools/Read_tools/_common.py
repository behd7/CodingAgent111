"""文件工具共用的路径校验和遍历逻辑。"""

from collections.abc import Iterator
from pathlib import Path


# 所有文件工具都限制在启动目录内，避免 Agent 误读或修改外部文件。
PROJECT_ROOT = Path.cwd().resolve()

# 搜索时跳过依赖、构建产物和版本控制目录，减少无效扫描和上下文噪声。
IGNORED_DIRECTORIES = frozenset(
    {
        ".git",
        ".idea",
        ".vscode",
        "__pycache__",
        "build",
        "dist",
        "node_modules",
        "target",
        ".venv",
        "venv",
    }
)


def resolve_project_path(path: str | Path) -> Path | None:
    """解析项目内路径；路径逃逸项目根目录时返回 ``None``。"""

    target = (PROJECT_ROOT / path).resolve()
    try:
        target.relative_to(PROJECT_ROOT)
    except ValueError:
        return None
    return target


def iter_project_files(root: Path) -> Iterator[Path]:
    """遍历目录中的文件，并统一过滤不参与业务搜索的目录。"""

    for file_path in root.rglob("*"):
        if not file_path.is_file():
            continue

        relative_parts = file_path.relative_to(root).parts
        if any(part in IGNORED_DIRECTORIES for part in relative_parts):
            continue

        yield file_path
