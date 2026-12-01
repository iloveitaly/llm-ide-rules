"explode command: convert instruction file to separate rule files"

from pathlib import Path
from typing import Annotated

import typer

from llm_ide_rules.clients import plan_explode
from llm_ide_rules.constants import VALID_AGENTS, parse_client_names
from llm_ide_rules.detect import describe_resolved_agents, resolve_target_agents
from llm_ide_rules.log import log
from llm_ide_rules.markdown_parser import parse_source_document


def explode_implementation(
    input_file: str | Path = "instructions.md",
    agent: str | list[str] = "all",
    working_dir: Path | None = None,
    agents_filename: str = "AGENTS.md",
) -> None:
    "core implementation of explode command"

    if working_dir is None:
        working_dir = Path.cwd()

    requested_agents = parse_client_names(agent)
    if not requested_agents:
        requested_agents = ["all"]

    invalid_agents = [name for name in requested_agents if name not in VALID_AGENTS]
    if invalid_agents:
        log.error(
            "invalid agent",
            agent=invalid_agents,
            valid_agents=VALID_AGENTS,
        )
        error_msg = (
            f"Invalid agent '{', '.join(invalid_agents)}'. "
            f"Must be one of: {', '.join(VALID_AGENTS)}"
        )
        typer.echo(typer.style(error_msg, fg=typer.colors.RED), err=True)
        raise typer.Exit(1)

    log.info(
        "starting explode operation",
        input_file=input_file,
        agent=requested_agents,
        working_dir=working_dir,
    )

    input_file_path = Path(input_file)
    input_path = (
        input_file_path if input_file_path.is_absolute() else working_dir / input_file
    )

    try:
        input_text = input_path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        log.error("input file not found", input_file=input_path)
        error_msg = f"Input file not found: {input_path}"
        typer.echo(typer.style(error_msg, fg=typer.colors.RED), err=True)
        raise typer.Exit(1) from e

    doc = parse_source_document(input_text).merged_for_explode()
    plan = plan_explode(
        doc,
        requested_agents,
        working_dir,
        agents_filename=agents_filename,
    )

    for warning in plan.warnings:
        typer.secho(warning, fg=typer.colors.YELLOW, err=True)

    for artifact in plan.artifacts:
        dest = working_dir / artifact.rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(artifact.content, encoding="utf-8")

    if plan.rules_count == 0:
        success_msg = "Created root documentation files"
        typer.echo(typer.style(success_msg, fg=typer.colors.GREEN))
        return

    rules_word = "rule" if plan.rules_count == 1 else "rules"
    counts_msg = f"Created {plan.rules_count} {rules_word}"

    if not plan.created_dirs:
        success_msg = f"{counts_msg} in root documentation files"
        typer.echo(typer.style(success_msg, fg=typer.colors.GREEN))
        return

    if len(plan.created_dirs) == 1:
        success_msg = f"{counts_msg} in {plan.created_dirs[0]} directory"
    else:
        success_msg = f"{counts_msg} across {len(plan.created_dirs)} directories"
    typer.echo(typer.style(success_msg, fg=typer.colors.GREEN))


def explode_main(
    agents: Annotated[
        list[str] | None,
        typer.Argument(
            help=(
                "Agents to explode for (cursor github claude). Defaults to "
                "already-exploded agents on disk, then the current runtime "
                "environment, then all."
            )
        ),
    ] = None,
    input_file: Annotated[
        str,
        typer.Option("--input", "-i", help="Input markdown file"),
    ] = "instructions.md",
    target_dir: Annotated[
        str,
        typer.Option("--target", "-t", help="Target directory to write exploded files"),
    ] = ".",
) -> None:
    "convert instruction file to separate rule files"

    working_dir = Path(target_dir).resolve()
    requested_agents = parse_client_names(agents)

    if not requested_agents:
        requested_agents, source = resolve_target_agents(working_dir)
        if message := describe_resolved_agents(source, requested_agents):
            typer.echo(message)

    explode_implementation(input_file, requested_agents, working_dir)
