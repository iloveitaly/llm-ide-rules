"download command: download LLM instruction files from GitHub repositories"

import io
import os
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import Annotated

import requests
import typer

from llm_ide_rules.clients import CLIENTS, plan_explode
from llm_ide_rules.constants import (
    EXPLODE_AGENTS,
    ensure_agents_adapter,
    parse_client_names,
)
from llm_ide_rules.detect import describe_resolved_agents, resolve_target_agents
from llm_ide_rules.log import log
from llm_ide_rules.markdown_parser import (
    filter_markdown_by_globs,
    parse_instruction_doc,
    parse_source_document,
)
from llm_ide_rules.models import InstructionDoc
from llm_ide_rules.utils import preserve_custom_content

DEFAULT_REPO = "iloveitaly/llm-ide-rules"
DEFAULT_BRANCH = "HEAD"

_GITHUB_URL_RE = re.compile(
    r"""
    https?://github\.com/   # match scheme and domain
    ([^/]+/[^/]+)           # capture group 1: user/repo path
    /?.*                    # optional trailing slash and rest of URL
    """,
    re.VERBOSE,
)


def normalize_repo(repo: str) -> str:
    "normalize repository input (user/repo or GitHub URL) to owner/repo"

    cleaned = repo.strip()
    match = _GITHUB_URL_RE.match(cleaned)
    if match:
        cleaned = match.group(1)

    cleaned = cleaned.rstrip("/").removesuffix(".git")

    return cleaned


class ZipRepo:
    """
    In-memory reader over a downloaded GitHub archive ZIP without disk extraction.
    """

    def __init__(self, raw_bytes: bytes) -> None:
        self._files: dict[PurePosixPath, bytes] = {}
        raw_entries: list[tuple[PurePosixPath, bytes]] = []

        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                posix_path = PurePosixPath(info.filename)
                if posix_path.is_absolute() or ".." in posix_path.parts:
                    raise ValueError(f"Unsafe path in archive: {info.filename}")
                raw_entries.append((posix_path, archive.read(info.filename)))

        if not raw_entries:
            raise ValueError("Archive contains no files")

        first_parts = {
            entry[0].parts[0] for entry in raw_entries if len(entry[0].parts) > 1
        }
        strip_prefix = len(first_parts) == 1 and all(
            len(entry[0].parts) > 1 for entry in raw_entries
        )

        for entry_path, data in raw_entries:
            rel_path = (
                PurePosixPath(*entry_path.parts[1:]) if strip_prefix else entry_path
            )
            self._files[rel_path] = data

    def has_file(self, rel_path: str) -> bool:
        "return true if rel_path exists inside the archive"

        return PurePosixPath(rel_path) in self._files

    def read_text(self, rel_path: str) -> str:
        "read UTF-8 text for rel_path from the archive"

        return self._files[PurePosixPath(rel_path)].decode("utf-8")

    def iter_files(self) -> Iterator[tuple[PurePosixPath, bytes]]:
        "yield (relative_path, bytes) pairs for all files in the archive"

        yield from self._files.items()


def fetch_repo_zip(repo: str, branch: str = DEFAULT_BRANCH) -> ZipRepo:
    "download a GitHub repository archive ZIP into memory"

    normalized_repo = normalize_repo(repo)
    zip_url = f"https://github.com/{normalized_repo}/archive/{branch}.zip"

    log.info(
        "downloading repository",
        repo=repo,
        normalized_repo=normalized_repo,
        branch=branch,
        url=zip_url,
    )

    headers: dict[str, str] = {}
    github_token = os.environ.get("GITHUB_TOKEN")
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"
        log.debug("using GITHUB_TOKEN for authentication")

    try:
        response = requests.get(zip_url, headers=headers, timeout=30)
        response.raise_for_status()
        return ZipRepo(response.content)
    except (requests.RequestException, zipfile.BadZipFile, ValueError) as e:
        log.error("failed to download repository", error=str(e), url=zip_url)
        typer.echo(
            typer.style(f"Failed to download repository: {e}", fg=typer.colors.RED),
            err=True,
        )
        raise typer.Exit(1) from e


def _copy_legacy_files(
    zip_repo: ZipRepo,
    instruction_types: list[str],
    target_path: Path,
) -> list[str]:
    "copy pre-exploded files when upstream repository lacks instructions.md"

    copied_items: list[str] = []
    all_entries = list(zip_repo.iter_files())

    for inst_type in instruction_types:
        client = CLIENTS.get(inst_type)
        if client is None:
            continue

        for dir_name in client.managed_dirs:
            dir_prefix = PurePosixPath(dir_name)
            dir_copied = False
            for rel_path, data in all_entries:
                try:
                    sub_rel = rel_path.relative_to(dir_prefix)
                except ValueError:
                    continue
                dest = target_path / dir_name / Path(sub_rel.as_posix())
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                dir_copied = True

            if dir_copied:
                copied_items.append(f"Downloaded: {dir_name}/")

        for file_name in client.managed_files:
            if not zip_repo.has_file(file_name):
                continue
            dest = target_path / file_name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zip_repo._files[PurePosixPath(file_name)])
            copied_items.append(f"Downloaded: {file_name}")

        for file_pattern in client.recursive_files:
            for rel_path, data in all_entries:
                if rel_path.name != file_pattern:
                    continue
                dest = target_path / Path(rel_path.as_posix())
                if not dest.parent.exists():
                    log.warning(
                        "target directory does not exist, skipping file copy",
                        target_directory=dest.parent,
                        file=rel_path.as_posix(),
                    )
                    continue
                dest.write_bytes(data)
                copied_items.append(f"Downloaded: {rel_path.as_posix()}")

    return copied_items


def _remove_stale_omitted_files(
    remote_content: str,
    omitted_headers: list[str],
    instruction_types: list[str],
    target_path: Path,
    written_rel_paths: set[Path],
) -> None:
    "remove previously exploded files belonging to sections omitted by filters"

    if not omitted_headers:
        return

    omitted_set = set(omitted_headers)
    remote_doc = parse_instruction_doc(remote_content)
    omitted_sections = tuple(
        sec for sec in remote_doc.sections if sec.title in omitted_set
    )
    if not omitted_sections:
        return

    stale_plan = plan_explode(
        InstructionDoc(sections=omitted_sections),
        instruction_types,
        target_path,
    )
    for artifact in stale_plan.artifacts:
        if artifact.rel_path in written_rel_paths:
            continue
        stale_file = target_path / artifact.rel_path
        if stale_file.is_file():
            stale_file.unlink()


def download_main(
    instruction_types: Annotated[
        list[str] | None,
        typer.Argument(
            help="Types of instructions to download. Space- or comma-separated (cursor,github,claude). Defaults to already-exploded agents on disk, then the current runtime environment, then all."
        ),
    ] = None,
    repo: Annotated[
        str, typer.Option("--repo", "-r", help="GitHub repository to download from")
    ] = DEFAULT_REPO,
    branch: Annotated[
        str, typer.Option("--branch", "-b", help="Branch to download from")
    ] = DEFAULT_BRANCH,
    target_dir: Annotated[
        str, typer.Option("--target", "-t", help="Target directory to download to")
    ] = ".",
    exclude_glob: Annotated[
        list[str] | None,
        typer.Option(
            "--exclude-glob",
            help="Exclude sections matching glob patterns (comma-separated or multiple flags).",
        ),
    ] = None,
    include_glob: Annotated[
        list[str] | None,
        typer.Option(
            "--include-glob",
            help="Include only sections matching glob patterns (comma-separated or multiple flags).",
        ),
    ] = None,
    exclude_regex: Annotated[
        str | None,
        typer.Option(
            "--exclude-regex",
            help="Exclude sections with headers matching a regex pattern.",
        ),
    ] = None,
    inline: Annotated[
        bool,
        typer.Option(
            "--inline",
            help="Explode instruction files directly without persisting instructions.md to disk.",
        ),
    ] = False,
):
    "download LLM instruction files from a GitHub repository and explode them"

    target_path = Path(target_dir).resolve()
    target_path.mkdir(parents=True, exist_ok=True)

    resolved_types = parse_client_names(instruction_types)
    if not resolved_types:
        resolved_types, source = resolve_target_agents(
            target_path, fallback=list(EXPLODE_AGENTS)
        )
        if message := describe_resolved_agents(source, resolved_types):
            typer.echo(message)

    resolved_types = ensure_agents_adapter(resolved_types)

    invalid_types = [t for t in resolved_types if t not in CLIENTS]
    if invalid_types:
        log.error(
            "invalid instruction types",
            invalid_types=invalid_types,
            valid_types=list(CLIENTS.keys()),
        )
        error_msg = f"Invalid instruction types: {', '.join(invalid_types)}"
        typer.echo(typer.style(error_msg, fg=typer.colors.RED), err=True)
        raise typer.Exit(1)

    log.info(
        "starting download",
        repo=repo,
        branch=branch,
        instruction_types=resolved_types,
        target_dir=target_path,
    )

    zip_repo = fetch_repo_zip(repo, branch)
    copied_items: list[str] = []

    if zip_repo.has_file("instructions.md"):
        raw_remote = zip_repo.read_text("instructions.md")
        exclude_glob_list = list(exclude_glob or [])
        include_glob_list = list(include_glob or [])
        exclude_regex_pattern = exclude_regex or None

        filtered_remote, omitted_headers = filter_markdown_by_globs(
            raw_remote,
            exclude_globs=exclude_glob_list,
            include_globs=include_glob_list,
            exclude_regex=exclude_regex_pattern,
        )
        if omitted_headers:
            log.info(
                "omitted sections matching filters",
                omitted=omitted_headers,
            )

        dst = target_path / "instructions.md"
        local_content = dst.read_text(encoding="utf-8") if dst.is_file() else ""
        merged_content = preserve_custom_content(filtered_remote, local_content)

        if not inline:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(merged_content, encoding="utf-8")
            copied_items.append("Downloaded: instructions.md")

        doc = parse_source_document(merged_content).merged_for_explode()
        plan = plan_explode(doc, resolved_types, target_path)

        for warning in plan.warnings:
            typer.secho(warning, fg=typer.colors.YELLOW, err=True)

        written_rel_paths: set[Path] = set()
        for artifact in plan.artifacts:
            dest = target_path / artifact.rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(artifact.content, encoding="utf-8")
            written_rel_paths.add(artifact.rel_path)

        for agent in resolved_types:
            copied_items.append(f"Generated: {agent} rules")

        _remove_stale_omitted_files(
            raw_remote,
            omitted_headers,
            resolved_types,
            target_path,
            written_rel_paths,
        )
    else:
        copied_items = _copy_legacy_files(zip_repo, resolved_types, target_path)

    if copied_items:
        success_msg = f"Downloaded/Generated items in {target_path}:"
        typer.echo(typer.style(success_msg, fg=typer.colors.GREEN))
        for item in copied_items:
            typer.echo(f"  - {item}")
        return

    log.info("no files were copied or generated")
    typer.echo(
        typer.style(
            "No matching instruction files found in the repository.",
            fg=typer.colors.RED,
        ),
        err=True,
    )
    raise typer.Exit(1)
