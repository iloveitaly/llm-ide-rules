"""Test download command functionality."""

import os
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests
from typer.testing import CliRunner

from llm_ide_rules import app
from llm_ide_rules.commands.download import ZipRepo, fetch_repo_zip, normalize_repo

from tests.utils import make_repo_zip


def _mock_zip_response(
    mock_get: Mock, files: dict[str, str], prefix: str = "repo-HEAD"
) -> None:
    response = Mock()
    response.content = make_repo_zip(files, prefix=prefix)
    response.raise_for_status = Mock()
    mock_get.return_value = response


def test_download_help():
    """Test that download command shows help."""
    runner = CliRunner()
    result = runner.invoke(app, ["download", "--help"])
    assert result.exit_code == 0
    assert "Download LLM instruction files" in result.stdout
    assert "repo" in result.stdout
    assert "target" in result.stdout


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_basic_functionality(mock_get: Mock, tmp_path: Path):
    """Test basic download functionality with instructions.md."""
    runner = CliRunner()
    _mock_zip_response(
        mock_get,
        {
            "instructions.md": "# General\n\n## Python\nglobs: *.py\n\nPython rules.\n",
        },
    )

    result = runner.invoke(app, ["download", "--target", str(tmp_path)])
    assert result.exit_code == 0
    assert (tmp_path / "instructions.md").exists()
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert (tmp_path / ".claude/rules/python.md").exists()
    assert (tmp_path / ".github/instructions/python.instructions.md").exists()
    assert (tmp_path / ".agents/rules/python.md").exists()
    assert (tmp_path / "AGENTS.md").exists()


def test_download_invalid_instruction_type(tmp_path: Path):
    """Test download command with invalid instruction type."""
    runner = CliRunner()
    result = runner.invoke(app, ["download", "invalid-type", "--target", str(tmp_path)])
    assert result.exit_code == 1


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_network_error(mock_get: Mock, tmp_path: Path):
    """Test download command with network error."""
    runner = CliRunner()
    mock_get.side_effect = requests.RequestException("Network error")

    result = runner.invoke(app, ["download", "--target", str(tmp_path)])
    assert result.exit_code == 1


def test_normalize_repo():
    """Test repository normalization functionality including .git suffixes."""
    assert normalize_repo("iloveitaly/llm-ide-rules") == "iloveitaly/llm-ide-rules"
    assert normalize_repo("user/repo.git") == "user/repo"
    assert (
        normalize_repo("https://github.com/iloveitaly/llm-ide-rules")
        == "iloveitaly/llm-ide-rules"
    )
    assert (
        normalize_repo("https://github.com/iloveitaly/llm-ide-rules/")
        == "iloveitaly/llm-ide-rules"
    )
    assert normalize_repo("https://github.com/user/repo.git") == "user/repo"
    assert normalize_repo("http://github.com/user/repo") == "user/repo"
    assert (
        normalize_repo("https://github.com/user/repo/blob/main/README.md")
        == "user/repo"
    )
    assert normalize_repo("https://github.com/user/repo/tree/main") == "user/repo"


@patch("llm_ide_rules.commands.download.requests.get")
def test_fetch_repo_zip_uses_head_and_github_token(mock_get: Mock):
    """Verify HEAD default ref, GitHub URL normalization, and GITHUB_TOKEN header."""
    _mock_zip_response(mock_get, {"instructions.md": "## Python\n\nRules.\n"})

    with patch.dict(os.environ, {}, clear=True):
        zip_repo = fetch_repo_zip("https://github.com/iloveitaly/llm-ide-rules/")
    assert zip_repo.has_file("instructions.md")
    mock_get.assert_called_once_with(
        "https://github.com/iloveitaly/llm-ide-rules/archive/HEAD.zip",
        headers={},
        timeout=30,
    )

    mock_get.reset_mock()
    with patch.dict(os.environ, {"GITHUB_TOKEN": "test-token"}):
        fetch_repo_zip("user/repo", branch="main")
    mock_get.assert_called_once_with(
        "https://github.com/user/repo/archive/main.zip",
        headers={"Authorization": "Bearer test-token"},
        timeout=30,
    )


def test_zip_repo_rejects_path_traversal():
    """Reject archive entries attempting directory traversal."""
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("../evil.txt", "pwned")

    with pytest.raises(ValueError, match="Unsafe path"):
        ZipRepo(buf.getvalue())


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_legacy_repo_recursive_agents_warning(mock_get: Mock, tmp_path: Path):
    """Legacy repo without instructions.md copies pre-exploded files and warns on missing subdirs."""
    runner = CliRunner()
    _mock_zip_response(
        mock_get,
        {
            "AGENTS.md": "Root agents file",
            "missing-in-target/AGENTS.md": "Should skip",
            ".cursor/rules/python.mdc": "Python rule",
        },
    )

    with patch("llm_ide_rules.commands.download.log") as mock_log:
        result = runner.invoke(
            app, ["download", "cursor", "agents", "--target", str(tmp_path)]
        )

    assert result.exit_code == 0
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == "Root agents file"
    assert not (tmp_path / "missing-in-target/AGENTS.md").exists()
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    mock_log.warning.assert_called_once()


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_preserves_and_explodes_custom_instructions(
    mock_get: Mock, tmp_path: Path
):
    """Custom rules below marker are preserved on download and exploded locally."""
    runner = CliRunner()
    (tmp_path / "instructions.md").write_text(
        "Old stuff\n<!-- END CLONED INSTRUCTIONS -->\n## Local Rule\n\nMy Custom Rules\n",
        encoding="utf-8",
    )
    _mock_zip_response(
        mock_get,
        {"instructions.md": "## Remote Rule\n\nNew remote rules\n"},
    )

    result = runner.invoke(app, ["download", "cursor", "--target", str(tmp_path)])
    assert result.exit_code == 0

    content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert "New remote rules" in content
    assert "<!-- END CLONED INSTRUCTIONS -->" in content
    assert "My Custom Rules" in content
    assert "Old stuff" not in content
    assert (tmp_path / ".cursor/rules/remote-rule.mdc").exists()
    assert (tmp_path / ".cursor/rules/local-rule.mdc").exists()


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_does_not_accumulate_newlines_on_repeated_runs(
    mock_get: Mock, tmp_path: Path
):
    runner = CliRunner()
    _mock_zip_response(
        mock_get,
        {"instructions.md": "# Remote Instructions\n\nRule 1\n"},
    )

    for _ in range(3):
        result = runner.invoke(app, ["download", "cursor", "--target", str(tmp_path)])
        assert result.exit_code == 0

    inst_content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert inst_content == (
        "# Remote Instructions\n\nRule 1\n\n<!-- END CLONED INSTRUCTIONS -->\n"
    )

    (tmp_path / "instructions.md").write_text(
        f"{inst_content}\n# Custom Instruction\n", encoding="utf-8"
    )

    for _ in range(3):
        result = runner.invoke(app, ["download", "cursor", "--target", str(tmp_path)])
        assert result.exit_code == 0

    inst_with_custom = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert inst_with_custom == (
        "# Remote Instructions\n\nRule 1\n\n<!-- END CLONED INSTRUCTIONS -->\n\n# Custom Instruction\n"
    )


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_auto_detects_in_use_agents(mock_get: Mock, tmp_path: Path):
    runner = CliRunner()
    _mock_zip_response(mock_get, {"instructions.md": "## Python\n\nPython rules\n"})

    (tmp_path / ".cursor").mkdir()
    result = runner.invoke(app, ["download", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Detected active agents: cursor" in result.stdout
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert not (tmp_path / ".claude").exists()


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_disk_wins_over_cursor_cloud(
    mock_get: Mock, tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("CURSOR_CONVERSATION_ID", "bc-test-id")
    runner = CliRunner()
    _mock_zip_response(mock_get, {"instructions.md": "## Python\n\nPython rules\n"})

    (tmp_path / ".claude").mkdir()
    result = runner.invoke(app, ["download", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Detected active agents: claude" in result.stdout
    assert (tmp_path / ".claude/rules/python.md").exists()
    assert not (tmp_path / ".cursor/rules").exists()


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_cursor_cloud_when_disk_empty(
    mock_get: Mock, tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("CURSOR_CONVERSATION_ID", "bc-test-id")
    runner = CliRunner()
    _mock_zip_response(mock_get, {"instructions.md": "## Python\n\nPython rules\n"})

    result = runner.invoke(app, ["download", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Detected runtime environment: cursor" in result.stdout
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert not (tmp_path / ".claude").exists()


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_explicit_types_bypass_auto_detect(mock_get: Mock, tmp_path: Path):
    runner = CliRunner()
    _mock_zip_response(mock_get, {"instructions.md": "## Python\n\nPython rules\n"})

    (tmp_path / ".cursor").mkdir()
    result = runner.invoke(app, ["download", "claude", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Detected active agents:" not in result.stdout
    assert (tmp_path / ".claude/rules/python.md").exists()
    assert not (tmp_path / ".cursor/rules").exists()


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_comma_separated_types(mock_get: Mock, tmp_path: Path):
    runner = CliRunner()
    _mock_zip_response(mock_get, {"instructions.md": "## Python\n\nPython rules\n"})

    result = runner.invoke(
        app, ["download", "cursor,claude", "--target", str(tmp_path)]
    )

    assert result.exit_code == 0
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert (tmp_path / ".claude/rules/python.md").exists()
    assert not (tmp_path / ".github/instructions").exists()


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_with_exclude_glob_and_stale_cleanup(mock_get: Mock, tmp_path: Path):
    """Test --exclude-glob omits sections, removes stale disk files, and ignores upstream pre-exploded copies."""
    runner = CliRunner()
    (tmp_path / ".cursor/rules").mkdir(parents=True)
    (tmp_path / ".cursor/rules/python.mdc").write_text("stale local file")

    _mock_zip_response(
        mock_get,
        {
            "instructions.md": (
                "# Instructions\nGeneral rules.\n\n"
                "## Python\nglobs: **/*.py\n\nPython rules.\n\n"
                "## React\nglobs: **/*.tsx\n\nReact rules.\n"
            ),
            ".cursor/rules/python.mdc": "upstream stale",
            "tests/AGENTS.md": "unfiltered upstream nested agents",
        },
    )

    (tmp_path / "tests").mkdir()
    result = runner.invoke(
        app,
        [
            "download",
            "cursor",
            "agents",
            "--target",
            str(tmp_path),
            "--exclude-glob",
            "**/*.py",
        ],
    )

    assert result.exit_code == 0
    downloaded = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert "## React" in downloaded
    assert "## Python" not in downloaded
    assert (tmp_path / ".cursor/rules/react.mdc").exists()
    assert not (tmp_path / ".cursor/rules/python.mdc").exists()
    assert not (tmp_path / "tests/AGENTS.md").exists()
    agents_content = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "React rules." in agents_content
    assert "Python rules." not in agents_content


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_with_include_and_exclude_globs(mock_get: Mock, tmp_path: Path):
    runner = CliRunner()
    _mock_zip_response(
        mock_get,
        {
            "instructions.md": (
                "## Alembic Migrations\nglobs: migrations/versions/*.py\n\nMigration rules.\n\n"
                "## Python\nglobs: **/*.py\n\nPython rules.\n\n"
                "## React\nglobs: **/*.tsx\n\nReact rules.\n"
            )
        },
    )

    result = runner.invoke(
        app,
        [
            "download",
            "--target",
            str(tmp_path),
            "--include-glob",
            "**/*.py",
            "--exclude-glob",
            "migrations/versions/*.py",
        ],
    )

    assert result.exit_code == 0
    content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert "## Python" in content
    assert "## Alembic Migrations" not in content
    assert "## React" not in content


@patch("llm_ide_rules.commands.download.requests.get")
def test_download_inline_and_regex_filters(mock_get: Mock, tmp_path: Path):
    """Test --inline does not overwrite existing instructions.md and applies filters."""
    runner = CliRunner()
    _mock_zip_response(
        mock_get,
        {
            "instructions.md": (
                "# General\nAlways write clean code.\n\n"
                "## Python\nglobs: **/*.py\n\nPython rules.\n\n"
                "## React\nglobs: **/*.tsx\n\nReact rules.\n"
            )
        },
    )

    original = "# Original\nDo not overwrite me.\n"
    (tmp_path / "instructions.md").write_text(original, encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "download",
            "cursor",
            "agents",
            "--inline",
            "--target",
            str(tmp_path),
            "--exclude-regex",
            "React",
        ],
    )

    assert result.exit_code == 0
    assert (tmp_path / "instructions.md").read_text(encoding="utf-8") == original
    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert not (tmp_path / ".cursor/rules/react.mdc").exists()
    agents_content = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "Python rules." in agents_content
    assert "React rules." not in agents_content
