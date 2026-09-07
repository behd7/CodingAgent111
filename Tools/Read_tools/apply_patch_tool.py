"""支持多文件校验和原子写入的定向补丁工具。"""

import os
import re
import tempfile
from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field

from Tools.Read_tools._common import resolve_project_path


class ApplyPatchInput(BaseModel):
    patch: str = Field(
        description=(
            "自定义补丁文本，包含 Begin Patch、Update File、@@ 区块和 End Patch。"
        )
    )


PatchSections = list[tuple[str, list[list[str]]]]


def _parse_patch(patch: str) -> tuple[PatchSections, str | None]:
    """解析补丁文件和 hunk，并在写盘前校验基本结构。"""

    lines = patch.splitlines()
    if lines and lines[0] == "*** Begin Patch":
        lines = lines[1:]
    if lines and lines[-1] == "*** End Patch":
        lines = lines[:-1]

    sections: PatchSections = []
    current_path: str | None = None
    current_hunks: list[list[str]] = []
    current_hunk: list[str] | None = None

    def finish_section() -> None:
        nonlocal current_hunk, current_hunks
        if current_hunk is not None:
            current_hunks.append(current_hunk)
        if current_path is not None:
            sections.append((current_path, current_hunks))
        current_hunk = None
        current_hunks = []

    for line in lines:
        if line.startswith("*** Update File: "):
            finish_section()
            current_path = line.removeprefix("*** Update File: ")
            continue
        if line.startswith("*** "):
            return [], f"Unsupported patch directive: {line}"
        if current_path is None:
            if not line.strip():
                continue
            return [], "Invalid patch: expected an Update File section."
        if line.startswith("@@"):
            if current_hunk is not None:
                current_hunks.append(current_hunk)
            current_hunk = []
            continue
        if current_hunk is None:
            return (
                [],
                f"Invalid patch for {current_path}: expected an @@ hunk header.",
            )
        if not line or line[0] not in {" ", "+", "-"}:
            return [], f"Invalid patch line in {current_path}: {line}"
        current_hunk.append(line)

    finish_section()
    if not sections:
        return [], "Invalid patch: no files to update."

    for path, hunks in sections:
        if not path.strip():
            return [], "Invalid patch: file path cannot be empty."
        if not hunks:
            return [], f"Invalid patch: no hunks found for {path}."
    return sections, None


def _find_unique_block(
    content: list[str],
    block: list[str],
    start: int,
) -> tuple[int | None, str | None]:
    """从指定位置查找唯一匹配的原文区块。"""

    if not block:
        return start, None
    last_start = len(content) - len(block)
    positions = [
        index
        for index in range(start, last_start + 1)
        if content[index:index + len(block)] == block
    ]
    if not positions:
        return None, "the original text was not found"
    if len(positions) > 1:
        return None, "the original text matched more than once"
    return positions[0], None


def _apply_hunks(
    content: list[str],
    hunks: list[list[str]],
    path: str,
) -> tuple[list[str] | None, str | None]:
    """在内存中应用 hunk，避免部分补丁先写入文件。"""

    result = content[:]
    search_start = 0
    for hunk_number, hunk in enumerate(hunks, start=1):
        old_block = [line[1:] for line in hunk if line[0] in {" ", "-"}]
        new_block = [line[1:] for line in hunk if line[0] in {" ", "+"}]
        position, error = _find_unique_block(result, old_block, search_start)
        if error is not None:
            return None, f"Patch failed for {path}, hunk {hunk_number}: {error}."
        assert position is not None
        result[position:position + len(old_block)] = new_block
        search_start = position + len(new_block)
    return result, None


def _read_patched_content(target: Path, hunks: list[list[str]], path: str) -> str:
    """读取文件并生成补丁后的文本，保留原文件换行风格。"""

    original = target.read_text(encoding="utf-8", errors="strict")
    newline_match = re.search(r"\r\n|\n|\r", original)
    newline = newline_match.group(0) if newline_match else os.linesep
    new_lines, error = _apply_hunks(original.splitlines(), hunks, path)
    if error is not None:
        raise ValueError(error)
    assert new_lines is not None

    content = newline.join(new_lines)
    if original.endswith(("\r", "\n")) and new_lines:
        content += newline
    return content


def _atomic_write(target: Path, content: str) -> None:
    """通过同目录临时文件替换目标，避免写入半截内容。"""

    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as file:
            file.write(content)
        os.replace(temporary_name, target)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


@tool(args_schema=ApplyPatchInput)
def apply_patch(patch: str) -> str:
    """应用一个或多个定向修改；全部验证通过后才开始写入文件。"""

    sections, parse_error = _parse_patch(patch)
    if parse_error is not None:
        return parse_error

    pending_changes: list[tuple[Path, str, str]] = []
    seen_paths: set[Path] = set()
    for path, hunks in sections:
        target = resolve_project_path(path)
        if target is None:
            return f"Access denied: {path}"
        if target in seen_paths:
            return f"Invalid patch: each file may only have one Update File section: {path}"
        seen_paths.add(target)
        if not target.exists():
            return f"File does not exist: {path}"
        if not target.is_file():
            return f"Path is not a file: {path}"

        try:
            new_content = _read_patched_content(target, hunks, path)
        except UnicodeError as error:
            return f"Failed to read file: {path}\nError: {error}"
        except ValueError as error:
            return str(error)
        except OSError as error:
            return f"Failed to read file: {path}\nError: {error}"
        pending_changes.append((target, new_content, path))

    changed_paths: list[str] = []
    try:
        for target, content, path in pending_changes:
            _atomic_write(target, content)
            changed_paths.append(path)
    except Exception as error:
        return (
            "Failed to write patched files.\n"
            f"Files already changed: {changed_paths}\n"
            f"Error: {error}"
        )

    return (
        f"Successfully applied patch to {len(changed_paths)} file(s):\n"
        + "\n".join(changed_paths)
    )
