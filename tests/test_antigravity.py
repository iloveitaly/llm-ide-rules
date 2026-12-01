"""Tests for Antigravity CLI client integration."""

from pathlib import Path

from typer.testing import CliRunner

from llm_ide_rules import app
from llm_ide_rules.clients import CLIENTS, get_client
from llm_ide_rules.constants import ensure_agents_adapter
from llm_ide_rules.frontmatter import parse_frontmatter


def test_antigravity_does_not_manage_rules_dir():
    client = get_client("antigravity")

    assert client.managed_dirs == ()


def test_explode_antigravity_writes_agents_md_not_rules(tmp_path: Path):
    runner = CliRunner()
    (tmp_path / "instructions.md").write_text(
        """# Sample Instructions

These are general Antigravity rules.

## Python

globs: *.py
Description: Python rule description

Here are Python rules for development.
""",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["explode", "antigravity", "--target", str(tmp_path)])

    assert result.exit_code == 0
    agents_md = tmp_path / "AGENTS.md"
    assert agents_md.exists()
    content = agents_md.read_text(encoding="utf-8")
    assert "These are general Antigravity rules." in content
    assert "## Python" in content
    assert not (tmp_path / ".agents/rules").exists()


def test_roundtrip_antigravity_instructions(tmp_path: Path):
    """Test explode -> implode antigravity produces equivalent instructions.md."""
    runner = CliRunner()
    original_content = """# Sample Instructions

## Python

globs: *.py
Description: Python rule description

Here are Python rules for development.

Use Python 3.13 and prefer Pathlib.

## React

globs: manual
Description: React rule description

Here are React rules for frontend development.

Use functional components and hooks.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "antigravity", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0
    assert (tmp_path / "AGENTS.md").exists()
    assert not (tmp_path / ".agents/rules").exists()

    implode_result = runner.invoke(
        app,
        [
            "implode",
            "antigravity",
            "--output",
            "roundtrip.md",
            "--target",
            str(tmp_path),
        ],
    )
    assert implode_result.exit_code == 0

    roundtrip_content = (tmp_path / "roundtrip.md").read_text(encoding="utf-8")
    assert "## Python" in roundtrip_content
    assert "Here are Python rules for development." in roundtrip_content
    assert "Use Python 3.13 and prefer Pathlib." in roundtrip_content
    assert "## React" in roundtrip_content
    assert "Here are React rules for frontend development." in roundtrip_content
    assert "Use functional components and hooks." in roundtrip_content


def test_explode_antigravity_runtime_when_disk_empty(tmp_path: Path, monkeypatch):
    runner = CliRunner()
    monkeypatch.setenv("ANTIGRAVITY_AGENT", "true")
    (tmp_path / "instructions.md").write_text("## Python\n\nPython rules\n")

    result = runner.invoke(app, ["explode", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Detected runtime environment: antigravity" in result.stdout
    assert (tmp_path / "AGENTS.md").exists()
    assert not (tmp_path / ".agents/rules").exists()
    assert not (tmp_path / ".cursor").exists()


def test_antigravity_detect_markers(tmp_path: Path):
    client = CLIENTS["antigravity"]
    assert not client.detect(tmp_path)

    (tmp_path / ".agents" / "rules").mkdir(parents=True)
    assert not client.detect(tmp_path)

    (tmp_path / ".gemini").mkdir()
    assert client.detect(tmp_path)


def test_ensure_agents_adapter_appends_for_antigravity():
    assert ensure_agents_adapter(["antigravity"]) == ["antigravity", "agents"]
    assert ensure_agents_adapter(["antigravity", "agents"]) == ["antigravity", "agents"]


def test_parse_frontmatter_multiline_description():
    """Test extracting single-line and multiline frontmatter descriptions."""
    meta_single, _ = parse_frontmatter(
        "---\nname: test-skill\ndescription: Simple description\n---\n"
    )
    assert meta_single["description"] == "Simple description"

    meta_folded, _ = parse_frontmatter(
        "---\nname: copier-sync\ndescription: >-\n  First line of description,\n  second line of description.\n---\n"
    )
    assert (
        meta_folded["description"]
        == "First line of description, second line of description."
    )

    meta_literal, _ = parse_frontmatter(
        "---\nname: multiline-skill\ndescription: |\n  Line 1\n  Line 2\n---\n"
    )
    assert meta_literal["description"] == "Line 1\nLine 2"

    assert parse_frontmatter("not frontmatter")[0] == {}
