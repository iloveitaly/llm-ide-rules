"implode command: bundle rule files into a single instruction file"

from pathlib import Path
from typing import Annotated

import typer

from llm_ide_rules.clients import CLIENTS, get_client
from llm_ide_rules.constants import INSTRUCTIONS_MARKER, parse_client_names
from llm_ide_rules.detect import detect_active_agents, detect_runtime_agent
from llm_ide_rules.log import log
from llm_ide_rules.markdown_parser import (
    parse_source_document,
    render_instruction_doc,
    strip_local_from_collected,
)
from llm_ide_rules.utils import find_project_root, preserve_custom_content


def _resolve_implode_client(
    agent: str | None,
    base_dir: Path,
    filename: str,
) -> str:
    "resolve the single client to implode, validating explicit input or auto-detecting"

    if agent is not None:
        parsed = parse_client_names(agent)
        if len(parsed) != 1 or parsed[0] not in CLIENTS:
            valid = ", ".join(CLIENTS.keys())
            typer.echo(
                typer.style(
                    f"Invalid agent '{agent}'. Must be one of: {valid}",
                    fg=typer.colors.RED,
                ),
                err=True,
            )
            raise typer.Exit(1)
        return parsed[0]

    for candidate in detect_active_agents(base_dir):
        if CLIENTS[candidate].backend.has_source(base_dir, filename=filename):
            typer.echo(f"Detected active agents: {candidate}")
            return candidate

    runtime = detect_runtime_agent()
    if (
        runtime
        and runtime in CLIENTS
        and CLIENTS[runtime].backend.has_source(base_dir, filename=filename)
    ):
        typer.echo(f"Detected runtime environment: {runtime}")
        return runtime

    typer.echo(
        typer.style("No agent rule files found to implode.", fg=typer.colors.RED),
        err=True,
    )
    raise typer.Exit(1)


def implode_main(
    agent: Annotated[
        str | None,
        typer.Argument(
            help=(
                "Agent to bundle rules from (cursor, github, claude, grok, "
                "agents, opencode, codex, antigravity). Defaults to detected "
                "agent on disk, then current runtime environment."
            )
        ),
    ] = None,
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output markdown file"),
    ] = "instructions.md",
    target_dir: Annotated[
        str | None,
        typer.Option("--target", "-t", help="Target project directory"),
    ] = None,
    filename: Annotated[
        str,
        typer.Option("--filename", "-f", help="Markdown filename when bundling agents"),
    ] = "AGENTS.md",
) -> None:
    "bundle rule files from an agent into a single instruction file"

    base_dir = Path(target_dir).resolve() if target_dir else find_project_root()
    selected_name = _resolve_implode_client(agent, base_dir, filename)
    client = get_client(selected_name)

    if not client.backend.has_source(base_dir, filename=filename):
        log.error("source rules not found for client", client=selected_name)
        typer.echo(
            typer.style(
                f"No {selected_name} rules found in {base_dir}",
                fg=typer.colors.RED,
            ),
            err=True,
        )
        raise typer.Exit(1)

    output_arg = Path(output)
    output_path = output_arg if output_arg.is_absolute() else base_dir / output_arg

    existing_text = (
        output_path.read_text(encoding="utf-8") if output_path.is_file() else ""
    )
    existing_source = parse_source_document(existing_text) if existing_text else None
    section_order = (
        [sec.title for sec in existing_source.merged_for_explode().sections]
        if existing_source
        else None
    )

    collected = client.backend.collect(
        base_dir, section_order=section_order, filename=filename
    )
    if existing_source and INSTRUCTIONS_MARKER in existing_text:
        collected = strip_local_from_collected(collected, existing_source)

    if collected.is_empty():
        log.info("no rules to bundle", client=selected_name)
        typer.echo(f"No {selected_name} rules found to bundle.")
        return

    rendered = render_instruction_doc(collected)
    final_content = preserve_custom_content(rendered, existing_text)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(final_content, encoding="utf-8")

    label = filename if selected_name == "agents" else f"{selected_name} rules"
    typer.echo(typer.style(f"Bundled {label} into {output}", fg=typer.colors.GREEN))
