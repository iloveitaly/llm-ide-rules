"""End-to-end lifecycle test using the repository's real instructions.md offline."""

from pathlib import Path
from unittest.mock import Mock, patch

from typer.testing import CliRunner

from llm_ide_rules import app

from tests.utils import make_repo_zip

REPO_ROOT = Path(__file__).resolve().parents[1]


@patch("llm_ide_rules.commands.download.requests.get")
def test_integration_full_lifecycle(mock_get: Mock, tmp_path: Path, monkeypatch):
    runner = CliRunner()
    monkeypatch.chdir(tmp_path)

    real_instructions = (REPO_ROOT / "instructions.md").read_text(encoding="utf-8")
    response = Mock()
    response.content = make_repo_zip({"instructions.md": real_instructions})
    response.raise_for_status = Mock()
    mock_get.return_value = response

    # 1. Download
    download_result = runner.invoke(
        app,
        [
            "download",
            "--repo",
            "iloveitaly/llm-ide-prompts",
            "--target",
            str(tmp_path),
        ],
    )
    assert download_result.exit_code == 0
    assert (tmp_path / "instructions.md").exists()
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert (tmp_path / ".agents/rules/python.md").exists()
    assert (tmp_path / "AGENTS.md").exists()

    # 2. Safe Delete
    delete_result = runner.invoke(app, ["delete", "--target", str(tmp_path), "--yes"])
    assert delete_result.exit_code == 0
    assert not (tmp_path / ".cursor/rules/python.mdc").exists()
    assert not (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "instructions.md").exists()

    # 3. Explode
    explode_result = runner.invoke(app, ["explode", "all", "--target", str(tmp_path)])
    assert explode_result.exit_code == 0
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert (tmp_path / "AGENTS.md").exists()

    # 4. Implode
    implode_result = runner.invoke(
        app,
        ["implode", "cursor", "--output", "imploded.md", "--target", str(tmp_path)],
    )
    assert implode_result.exit_code == 0
    imploded_file = tmp_path / "imploded.md"
    assert imploded_file.exists()
    assert "## Python" in imploded_file.read_text(encoding="utf-8")

    # 5. Delete Everything
    delete_all_result = runner.invoke(
        app, ["delete", "--everything", "--target", str(tmp_path), "--yes"]
    )
    assert delete_all_result.exit_code == 0
    assert not (tmp_path / ".cursor/rules").exists()
    assert not (tmp_path / ".github/instructions").exists()
    assert not (tmp_path / "AGENTS.md").exists()
    assert not (tmp_path / ".claude/rules").exists()
    assert not (tmp_path / ".agents/rules").exists()
