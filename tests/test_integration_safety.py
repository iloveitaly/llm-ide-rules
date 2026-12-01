"""Integration safety test verifying delete preserves user-owned .github files."""

from pathlib import Path
from unittest.mock import Mock, patch

from typer.testing import CliRunner

from llm_ide_rules import app

from tests.utils import make_repo_zip


@patch("llm_ide_rules.commands.download.requests.get")
def test_integration_delete_safety_with_legacy_repo(mock_get: Mock, tmp_path: Path):
    """Download legacy pre-exploded files, run delete --everything, verify user files remain."""
    runner = CliRunner()

    github_dir = tmp_path / ".github"
    workflows_dir = github_dir / "workflows"
    workflows_dir.mkdir(parents=True)

    dependabot_file = github_dir / "dependabot.yml"
    dependabot_file.write_text(
        "version: 2\nupdates:\n  - package-ecosystem: pip", encoding="utf-8"
    )

    workflow_file = workflows_dir / "ci.yml"
    workflow_file.write_text("name: CI\non: [push]", encoding="utf-8")

    response = Mock()
    response.content = make_repo_zip(
        {
            ".cursor/rules/python.mdc": "---\ndescription: Python\n---\n## Python\nRule",
            ".github/instructions/python.instructions.md": "---\napplyTo: '*.py'\n---\n## Python\nRule",
            ".github/copilot-instructions.md": "General",
        }
    )
    response.raise_for_status = Mock()
    mock_get.return_value = response

    download_result = runner.invoke(
        app,
        [
            "download",
            "--repo",
            "iloveitaly/python-package-prompts",
            "--target",
            str(tmp_path),
        ],
    )
    assert download_result.exit_code == 0
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert (github_dir / "instructions/python.instructions.md").exists()

    delete_result = runner.invoke(
        app, ["delete", "--everything", "--target", str(tmp_path), "--yes"]
    )
    assert delete_result.exit_code == 0

    assert dependabot_file.exists()
    assert workflow_file.exists()
    assert workflows_dir.exists()
    assert github_dir.exists()
    assert not (github_dir / "instructions").exists()
    assert not (tmp_path / ".cursor/rules").exists()
