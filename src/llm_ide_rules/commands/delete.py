"delete command: remove downloaded LLM instruction files"

import shutil
from pathlib import Path
from typing import Annotated

import typer

from llm_ide_rules.clients import CLIENTS, plan_explode
from llm_ide_rules.constants import (
    EXPLODE_AGENTS,
    ensure_agents_adapter,
    parse_client_names,
)
from llm_ide_rules.log import log
from llm_ide_rules.markdown_parser import parse_source_document
from llm_ide_rules.utils import find_recursive_files


def get_generated_files(target_dir: Path) -> set[Path]:
    "identify files that would be generated from local instructions.md"

    instructions_path = target_dir / "instructions.md"
    if not instructions_path.exists():
        return set()

    try:
        doc = parse_source_document(
            instructions_path.read_text(encoding="utf-8")
        ).merged_for_explode()
        plan = plan_explode(doc, EXPLODE_AGENTS, target_dir)
    except (OSError, ValueError, TypeError, KeyError) as e:
        log.warning("failed to parse instructions.md", error=str(e))
        return set()

    return {(target_dir / artifact.rel_path).resolve() for artifact in plan.artifacts}


def find_files_to_delete(
    instruction_types: list[str], target_dir: Path
) -> tuple[list[Path], list[Path]]:
    """Find all files and directories that would be deleted.

    Returns:
        Tuple of (directories, files) to delete
    """

    dirs_to_delete: list[Path] = []
    files_to_delete: list[Path] = []

    for inst_type in instruction_types:
        client = CLIENTS.get(inst_type)
        if client is None:
            log.warning("unknown instruction type", type=inst_type)
            continue

        for dir_name in client.managed_dirs:
            dir_path = target_dir / dir_name
            if dir_path.exists() and dir_path.is_dir():
                dirs_to_delete.append(dir_path)

        for file_name in client.managed_files:
            file_path = target_dir / file_name
            if file_path.exists() and file_path.is_file():
                files_to_delete.append(file_path)

        for file_pattern in client.recursive_files:
            files_to_delete.extend(find_recursive_files(target_dir, file_pattern))

    return list(dict.fromkeys(dirs_to_delete)), list(dict.fromkeys(files_to_delete))


def delete_main(
    instruction_types: Annotated[
        list[str] | None,
        typer.Argument(
            help="Types of instructions to delete. Space- or comma-separated (cursor,github,claude). Deletes everything by default."
        ),
    ] = None,
    target_dir: Annotated[
        str, typer.Option("--target", "-t", help="Target directory to delete from")
    ] = ".",
    everything: Annotated[
        bool,
        typer.Option(
            "--everything",
            help="Delete all instruction files, not just those generated from local sources.",
        ),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes", "-y", help="Skip confirmation prompt and delete immediately"
        ),
    ] = False,
):
    """Remove downloaded LLM instruction files.

    By default, it ONLY deletes files that correspond to your local 'instructions.md'
    file. Use --everything to delete all standard instruction files and directories.
    """

    if not instruction_types:
        resolved_types = list(EXPLODE_AGENTS)
    else:
        resolved_types = parse_client_names(instruction_types)

    resolved_types = ensure_agents_adapter(resolved_types)

    invalid_types = [t for t in resolved_types if t not in CLIENTS]
    if invalid_types:
        log.error(
            "invalid instruction types",
            invalid_types=invalid_types,
            valid_types=list(CLIENTS.keys()),
        )
        raise typer.Exit(1)

    target_path = Path(target_dir).resolve()

    if not target_path.exists():
        log.error("target directory does not exist", target_dir=target_path)
        error_msg = f"Target directory does not exist: {target_path}"
        typer.echo(typer.style(error_msg, fg=typer.colors.RED), err=True)
        raise typer.Exit(1)

    log.info(
        "finding files to delete",
        instruction_types=resolved_types,
        target_dir=target_path,
    )

    dirs_to_delete, files_to_delete = find_files_to_delete(resolved_types, target_path)

    skipped_files: list[Path] = []

    if not everything:
        log.info("filtering files to delete based on local sources")
        generated_files = get_generated_files(target_path)

        expanded_files: list[Path] = []
        for dir_path in dirs_to_delete:
            expanded_files.extend(find_recursive_files(dir_path, "*"))

        all_candidates = files_to_delete + expanded_files
        files_to_delete = [
            path for path in all_candidates if path.resolve() in generated_files
        ]
        skipped_files = [
            path for path in all_candidates if path.resolve() not in generated_files
        ]
        dirs_to_delete = []

    if not dirs_to_delete and not files_to_delete:
        log.info("no files found to delete")
        typer.echo("No matching instruction files found to delete.")
        if skipped_files:
            typer.echo(
                f"\n{len(skipped_files)} files were skipped because they don't match local instructions."
            )
            typer.echo("Use --everything to delete them.")
        return

    typer.echo("\nThe following files and directories will be deleted:\n")

    if dirs_to_delete:
        typer.echo("Directories:")
        for dir_path in sorted(dirs_to_delete):
            relative_path = dir_path.relative_to(target_path)
            typer.echo(f"  - {relative_path}/")

    if files_to_delete:
        typer.echo("\nFiles:")
        for file_path in sorted(files_to_delete):
            relative_path = file_path.relative_to(target_path)
            typer.echo(f"  - {relative_path}")

    total_items = len(dirs_to_delete) + len(files_to_delete)
    typer.echo(f"\nTotal: {total_items} items")

    if skipped_files:
        typer.echo(
            f"\n(Note: {len(skipped_files)} other files will be preserved. Use --everything to delete them)"
        )

    if not yes:
        typer.echo()
        confirm = typer.confirm("Are you sure you want to delete these files?")
        if not confirm:
            log.info("deletion cancelled by user")
            typer.echo("Deletion cancelled.")
            raise typer.Exit(0)

    deleted_count = 0

    for dir_path in dirs_to_delete:
        try:
            log.info("deleting directory", path=dir_path)
            shutil.rmtree(dir_path)
            deleted_count += 1
        except OSError as e:
            log.error("failed to delete directory", path=dir_path, error=str(e))
            typer.echo(f"Error deleting {dir_path}: {e}", err=True)

    for file_path in files_to_delete:
        try:
            log.info("deleting file", path=file_path)
            file_path.unlink()
            deleted_count += 1
        except OSError as e:
            log.error("failed to delete file", path=file_path, error=str(e))
            typer.echo(f"Error deleting {file_path}: {e}", err=True)

    success_msg = f"Successfully deleted {deleted_count} of {total_items} items."
    typer.echo(typer.style(success_msg, fg=typer.colors.GREEN))
