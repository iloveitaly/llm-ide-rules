"utility functions for LLM IDE rules"

import json
from collections.abc import Mapping
from pathlib import Path

from llm_ide_rules.constants import IGNORED_WALK_DIRS, INSTRUCTIONS_MARKER
from llm_ide_rules.jsonc import update_jsonc_top_level


def modify_json_file(file_path: Path, updates: Mapping[str, object]) -> bool:
    """Update top-level keys in a JSON or JSONC file while preserving comments.

    Returns:
        bool: True if changes were written to the file, False otherwise.
    """

    if not file_path.exists():
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(
            json.dumps(dict(updates), indent=2) + "\n", encoding="utf-8"
        )
        return True

    original_content = file_path.read_text(encoding="utf-8")
    updated_content = update_jsonc_top_level(original_content, updates)

    if updated_content != original_content:
        file_path.write_text(updated_content, encoding="utf-8")
        return True

    return False


def find_recursive_files(target_dir: Path, file_pattern: str) -> list[Path]:
    "find files matching pattern while pruning dependency and cache directories"

    if not target_dir.is_dir():
        return []

    matching_files: list[Path] = []
    for root, dirs, files in target_dir.walk(top_down=True):
        # prune ignored directories so walk does not descend into them
        dirs[:] = [d for d in dirs if d not in IGNORED_WALK_DIRS]

        for file_name in files:
            file_path = root / file_name
            if not file_path.is_file():
                continue

            if not file_path.match(file_pattern):
                continue

            matching_files.append(file_path)

    return matching_files


def resolve_target_dir(base_dir: Path, glob_pattern: str | None) -> Path:
    "resolve the target directory for a glob pattern by finding the deepest existing directory"

    if not glob_pattern or "**" not in glob_pattern:
        return base_dir

    prefix = glob_pattern.split("**")[0].strip("/")
    potential_dir = base_dir / prefix

    check_dir = potential_dir
    while not check_dir.exists() and check_dir != base_dir:
        check_dir = check_dir.parent

    return check_dir


def find_project_root(start_path: Path | None = None) -> Path:
    "find the project root by looking for common markers"

    if start_path is None:
        start_path = Path.cwd()

    path = start_path.resolve()
    for parent in [path, *path.parents]:
        if (parent / ".git").exists():
            return parent
        if (parent / "pyproject.toml").exists():
            return parent
        if (parent / ".cursor").exists():
            return parent
        if (parent / ".claude").exists():
            return parent
        if (parent / ".github").exists():
            return parent

    return start_path


def preserve_custom_content(
    base_content: str,
    existing_content: str,
    default_marker: str = INSTRUCTIONS_MARKER,
) -> str:
    "combine base content with preserved custom content from existing file"

    marker = default_marker

    local_custom_content = ""
    if marker in existing_content:
        local_custom_content = existing_content.split(marker, 1)[1]

    if marker in base_content:
        base_content = base_content.split(marker, 1)[0]

    cleaned_base = base_content.rstrip()
    custom_content = local_custom_content.strip()

    base_part = f"{cleaned_base}\n\n{marker}\n" if cleaned_base else f"{marker}\n"
    if custom_content:
        return f"{base_part}\n{custom_content}\n"

    return base_part
