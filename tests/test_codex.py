"""Tests for Codex CLI client integration."""

from pathlib import Path

from typer.testing import CliRunner

from llm_ide_rules import app
from llm_ide_rules.clients import get_client
from llm_ide_rules.constants import ensure_agents_adapter


def test_codex_does_not_manage_rules_dir():
    client = get_client("codex")

    assert client.managed_dirs == ()


def test_explode_codex_writes_agents_md_not_rules(tmp_path: Path):
    runner = CliRunner()
    (tmp_path / "instructions.md").write_text(
        """# Sample Instructions

These are general Codex rules.

## Python

globs: *.py
Description: Python rule description

Here are Python rules for development.
""",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["explode", "codex", "--target", str(tmp_path)])

    assert result.exit_code == 0
    agents_md = tmp_path / "AGENTS.md"
    assert agents_md.exists()
    content = agents_md.read_text(encoding="utf-8")
    assert "These are general Codex rules." in content
    assert "## Python" in content
    assert not (tmp_path / ".agents/rules").exists()


def test_roundtrip_codex_instructions(tmp_path: Path):
    runner = CliRunner()
    original_content = """# Sample Instructions

These are general Codex rules.

## Python

globs: *.py
Description: Python rule description

Here are Python rules for development.

Use Python 3.13 and prefer Pathlib.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(app, ["explode", "codex", "--target", str(tmp_path)])
    assert explode_result.exit_code == 0
    assert (tmp_path / "AGENTS.md").exists()
    assert not (tmp_path / ".agents/rules").exists()

    implode_result = runner.invoke(app, ["implode", "codex", "--target", str(tmp_path)])
    assert implode_result.exit_code == 0

    roundtrip_content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert "These are general Codex rules." in roundtrip_content
    assert "## Python" in roundtrip_content
    assert "Here are Python rules for development." in roundtrip_content


def test_explode_codex_runtime_when_disk_empty(tmp_path: Path, monkeypatch):
    runner = CliRunner()
    monkeypatch.setenv("CODEX_THREAD_ID", "thread-1")
    (tmp_path / "instructions.md").write_text("## Python\n\nPython rules\n")

    result = runner.invoke(app, ["explode", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Detected runtime environment: codex" in result.stdout
    assert (tmp_path / "AGENTS.md").exists()
    assert not (tmp_path / ".agents/rules").exists()
    assert not (tmp_path / ".cursor").exists()


def test_ensure_agents_adapter_appends_for_codex():
    assert ensure_agents_adapter(["codex"]) == ["codex", "agents"]
    assert ensure_agents_adapter(["codex", "agents"]) == ["codex", "agents"]
    assert ensure_agents_adapter(["cursor"]) == ["cursor"]
    assert ensure_agents_adapter(["opencode"]) == ["opencode", "agents"]
