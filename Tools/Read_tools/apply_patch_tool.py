import os
import re
import tempfile

from pathlib import Path

from langchain.tools import tool
from pydantic import BaseModel, Field


PROJECT_ROOT = Path.cwd().resolve()


class ApplyPatchInput(BaseModel):

    patch: str = Field(
        description=(
            "Patch in the custom format: "
            "'*** Begin Patch', one or more "
            "'*** Update File: path' sections containing "
            "'@@' hunks, and '*** End Patch'. "
            "Lines beginning with space are context, '-' lines "
            "are removed, and '+' lines are added."
        )
    )


def _resolve_project_path(path: str) -> Path | None:
    """Resolve a patch path inside the project root."""

    target = (PROJECT_ROOT / path).resolve()


    try:
        target.relative_to(PROJECT_ROOT)
    except ValueError:
        return None


    return target


def _parse_patch(
    patch: str
) -> tuple[list[tuple[str, list[list[str]]]], str | None]:
    """Parse update sections and their hunks."""

    lines = patch.splitlines()


    if lines and lines[0] == "*** Begin Patch":
        lines = lines[1:]


    if lines and lines[-1] == "*** End Patch":
        lines = lines[:-1]


    sections = []
    current_path = None
    current_hunks = []
    current_hunk = None


    for line in lines:

        if line.startswith("*** Update File: "):

            if current_path is not None:

                if current_hunk is not None:
                    current_hunks.append(current_hunk)

                sections.append(
                    (current_path, current_hunks)
                )


            current_path = line[len("*** Update File: "):]
            current_hunks = []
            current_hunk = None
            continue


        if line.startswith("*** "):

            return (
                [],
                f"Unsupported patch directive: {line}"
            )


        if current_path is None:

            if not line.strip():
                continue

            return (
                [],
                "Invalid patch: expected an Update File section."
            )


        if line.startswith("@@"):

            if current_hunk is not None:
                current_hunks.append(current_hunk)

            current_hunk = []
            continue


        if current_hunk is None:

            return (
                [],
                f"Invalid patch for {current_path}: "
                "expected an @@ hunk header."
            )


        if not line or line[0] not in {" ", "+", "-"}:

            return (
                [],
                f"Invalid patch line in {current_path}: {line}"
            )


        current_hunk.append(line)


    if current_path is not None:

        if current_hunk is not None:
            current_hunks.append(current_hunk)

        sections.append((current_path, current_hunks))


    if not sections:
        return [], "Invalid patch: no files to update."


    for path, hunks in sections:

        if not path.strip():
            return [], "Invalid patch: file path cannot be empty."


        if not hunks:

            return (
                [],
                f"Invalid patch: no hunks found for {path}."
            )


    return sections, None


def _find_unique_block(
    content: list[str],
    block: list[str],
    start: int
) -> tuple[int | None, str | None]:
    """Find one unambiguous block at or after start."""

    if not block:
        return start, None


    positions = []
    last_start = len(content) - len(block)


    for index in range(start, last_start + 1):

        if content[index:index + len(block)] == block:
            positions.append(index)


    if not positions:
        return None, "the original text was not found"


    if len(positions) > 1:
        return None, "the original text matched more than once"


    return positions[0], None


def _apply_hunks(
    content: list[str],
    hunks: list[list[str]],
    path: str
) -> tuple[list[str] | None, str | None]:
    """Apply validated hunks to one file in memory."""

    result = content[:]
    search_start = 0


    for hunk_number, hunk in enumerate(hunks, start=1):

        old_block = [
            line[1:]
            for line in hunk
            if line[0] in {" ", "-"}
        ]

        new_block = [
            line[1:]
            for line in hunk
            if line[0] in {" ", "+"}
        ]


        position, error = _find_unique_block(
            result,
            old_block,
            search_start
        )


        if error is not None:

            return (
                None,
                f"Patch failed for {path}, hunk "
                f"{hunk_number}: {error}."
            )


        assert position is not None


        result[
            position:position + len(old_block)
        ] = new_block


        search_start = position + len(new_block)


    return result, None


@tool(args_schema=ApplyPatchInput)
def apply_patch(patch: str) -> str:
    """
    Apply one or more targeted changes to existing project files.

    All patch sections are validated in memory before any file is
    changed. Use write_file to create new files and delete_file to
    remove files.
    """

    # --------------------------------------------------------
    # 1. 解析补丁结构
    # --------------------------------------------------------

    sections, parse_error = _parse_patch(patch)


    if parse_error is not None:
        return parse_error


    pending_changes = []
    seen_paths = set()


    # --------------------------------------------------------
    # 2. 在内存中验证所有文件和所有 hunk
    # --------------------------------------------------------

    for path, hunks in sections:

        target = _resolve_project_path(path)


        if target is None:
            return f"Access denied: {path}"


        if target in seen_paths:

            return (
                "Invalid patch: each file may only have one "
                f"Update File section: {path}"
            )


        seen_paths.add(target)


        if not target.exists():
            return f"File does not exist: {path}"


        if not target.is_file():
            return f"Path is not a file: {path}"


        try:

            original = target.read_text(
                encoding="utf-8",
                errors="strict"
            )


        except Exception as e:

            return (
                f"Failed to read file: {path}\n"
                f"Error: {e}"
            )


        newline_match = re.search(r"\r\n|\n|\r", original)
        newline = newline_match.group(0) if newline_match else os.linesep
        ends_with_newline = original.endswith(("\r", "\n"))
        original_lines = original.splitlines()


        new_lines, apply_error = _apply_hunks(
            original_lines,
            hunks,
            path
        )


        if apply_error is not None:
            return apply_error


        assert new_lines is not None
        new_content = newline.join(new_lines)


        if ends_with_newline and new_lines:
            new_content += newline


        pending_changes.append(
            (target, new_content, path)
        )


    # --------------------------------------------------------
    # 3. 验证全部成功后，逐个原子替换文件
    # --------------------------------------------------------

    changed_paths = []


    try:

        for target, new_content, path in pending_changes:

            file_descriptor, temporary_name = tempfile.mkstemp(
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=target.parent
            )


            try:

                with os.fdopen(
                    file_descriptor,
                    "w",
                    encoding="utf-8",
                    newline=""
                ) as temporary_file:
                    temporary_file.write(new_content)


                os.replace(temporary_name, target)


            except Exception:

                try:
                    os.unlink(temporary_name)
                except OSError:
                    pass

                raise


            changed_paths.append(path)


    except Exception as e:

        return (
            "Failed to write patched files.\n"
            f"Files already changed: {changed_paths}\n"
            f"Error: {e}"
        )


    return (
        "Successfully applied patch to "
        f"{len(changed_paths)} file(s):\n"
        + "\n".join(changed_paths)
    )
