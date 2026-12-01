"LLM Rules CLI package for managing IDE prompts and rules"

import os

if "LOG_LEVEL" not in os.environ:
    os.environ["LOG_LEVEL"] = "WARNING"

from typing import Annotated

import typer

from llm_ide_rules.commands.config import config_main
from llm_ide_rules.commands.delete import delete_main
from llm_ide_rules.commands.download import download_main
from llm_ide_rules.commands.explode import explode_main
from llm_ide_rules.commands.exploded import exploded_main
from llm_ide_rules.commands.ignores import ignores_main
from llm_ide_rules.commands.implode import implode_main
from llm_ide_rules.version import __version__


def version_callback(value: bool):
    "callback to display the version and exit"

    if value:
        print(f"llm-ide-rules version {__version__}")
        raise typer.Exit()


app = typer.Typer(
    name="llm-ide-rules",
    help="CLI tool for managing LLM IDE prompts and rules",
    no_args_is_help=True,
)


@app.callback()
def main_callback(
    ctx: typer.Context,
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose", "-v", help="Enable verbose logging (sets LOG_LEVEL=DEBUG)"
        ),
    ] = False,
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            help="Show the version and exit",
            callback=version_callback,
            is_eager=True,
        ),
    ] = None,
):
    "global CLI options"

    if verbose:
        import structlog_config

        previous_level = os.environ.get("LOG_LEVEL")
        os.environ["LOG_LEVEL"] = "DEBUG"
        structlog_config.configure_logger()

        def restore_log_level() -> None:
            if previous_level is None:
                os.environ.pop("LOG_LEVEL", None)
            else:
                os.environ["LOG_LEVEL"] = previous_level
            structlog_config.configure_logger()

        ctx.call_on_close(restore_log_level)


app.command("explode", help="Convert instruction file to separate rule files")(
    explode_main
)
app.command("implode", help="Bundle rule files into a single instruction file")(
    implode_main
)
app.command("exploded", help="List clients that were exploded")(exploded_main)
app.command("ignores", help="Generate list of files to ignore based on instructions")(
    ignores_main
)
app.command("download", help="Download LLM instruction files from GitHub repositories")(
    download_main
)
app.command("delete", help="Remove downloaded LLM instruction files")(delete_main)
app.command("config", help="Configure agents to use AGENTS.md")(config_main)


def main():
    "main entry point for the CLI"

    app()


if __name__ == "__main__":
    main()
