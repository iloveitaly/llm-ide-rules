"""Test CLI integration and general functionality."""

from typer.testing import CliRunner

from llm_ide_rules import app


def test_cli_help():
    """Test that main CLI shows help."""
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "CLI tool for managing LLM IDE prompts and rules" in result.stdout
    assert "explode" in result.stdout
    assert "exploded" in result.stdout
    assert "implode" in result.stdout
    assert "download" in result.stdout


def test_cli_version():
    """Test that CLI shows version."""
    runner = CliRunner()
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "llm-ide-rules version" in result.stdout


def test_cli_version_eager():
    """Test that CLI shows version and exits even with other commands."""
    runner = CliRunner()
    result = runner.invoke(app, ["--version", "explode"])
    assert result.exit_code == 0
    assert "llm-ide-rules version" in result.stdout


def test_cli_no_args():
    """Test that CLI with no arguments shows help."""
    runner = CliRunner()
    result = runner.invoke(app, [])
    assert result.exit_code == 2
    assert "Usage:" in result.stdout


def test_cli_invalid_command():
    """Test that CLI with invalid command shows error."""
    runner = CliRunner()
    result = runner.invoke(app, ["invalid-command"])
    assert result.exit_code == 2


def test_all_commands_accessible():
    """Test that all main commands are accessible."""
    runner = CliRunner()

    for cmd in (
        "explode",
        "implode",
        "download",
        "exploded",
        "ignores",
        "delete",
        "config",
    ):
        result = runner.invoke(app, [cmd, "--help"])
        assert result.exit_code == 0


def test_cli_completion():
    """Test that CLI supports completion."""
    runner = CliRunner()

    result = runner.invoke(app, ["--show-completion"])
    assert result.exit_code in [0, 1]

    result = runner.invoke(app, ["--install-completion", "--help"])
    assert result.exit_code == 0
