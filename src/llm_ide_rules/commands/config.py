"command to configure agents to use AGENTS.md"

from pathlib import Path
from typing import Annotated

import typer

from llm_ide_rules.clients import CLIENTS, configure_client


def config_main(
    agent: Annotated[
        str | None,
        typer.Argument(
            help="Specific agent to configure (cursor, github, vscode, etc.)"
        ),
    ] = None,
    target_dir: Annotated[
        str,
        typer.Option("--target", "-t", help="Target project directory"),
    ] = ".",
):
    "configure agents to use AGENTS.md as their context source"

    base_dir = Path(target_dir).resolve()

    if agent:
        if agent != "vscode" and agent not in CLIENTS:
            valid = ", ".join([*CLIENTS.keys(), "vscode"])
            typer.echo(f"Error: Unknown agent: {agent}. Available: {valid}", err=True)
            raise typer.Exit(code=1)
        names_to_configure = [agent]
    else:
        names_to_configure = [name for name in CLIENTS if name != "agents"]

    for name in names_to_configure:
        try:
            configured = configure_client(name, base_dir)
            if configured:
                typer.echo(typer.style(f"Configured {name}", fg=typer.colors.GREEN))
                continue

            msg = f"Skipped {name} (no changes needed or not applicable)"
            typer.echo(typer.style(msg, fg=typer.colors.YELLOW))
        except (OSError, ValueError, KeyError, TypeError) as e:
            typer.echo(f"Failed to configure {name}: {e}", err=True)
