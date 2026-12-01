"""Test config command."""

import json
from pathlib import Path

from typer.testing import CliRunner

from llm_ide_rules import app


def test_config_github(tmp_path: Path):
    """Test that the config command correctly configures GitHub / VSCode."""
    runner = CliRunner()
    result = runner.invoke(app, ["config", "github", "--target", str(tmp_path)])
    assert result.exit_code == 0
    assert "Configured github" in result.stdout

    settings_path = tmp_path / ".vscode/settings.json"
    assert settings_path.exists()
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    assert data.get("chat.useAgentsMdFile") is True
    assert data.get("chat.useNestedAgentsMdFiles") is True


def test_config_vscode(tmp_path: Path):
    """Test that config vscode edits .vscode/settings.json."""
    runner = CliRunner()
    result = runner.invoke(app, ["config", "vscode", "--target", str(tmp_path)])
    assert result.exit_code == 0
    assert "Configured vscode" in result.stdout

    settings_path = tmp_path / ".vscode/settings.json"
    assert settings_path.exists()
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    assert data.get("chat.useAgentsMdFile") is True
    assert data.get("chat.useNestedAgentsMdFiles") is True


def test_config_all_agents(tmp_path: Path):
    """Test that the config command correctly configures all agents when none is specified."""
    runner = CliRunner()
    result = runner.invoke(app, ["config", "--target", str(tmp_path)])
    assert result.exit_code == 0
    assert "Configured github" in result.stdout
    assert (tmp_path / ".vscode/settings.json").exists()
