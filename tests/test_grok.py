"""Tests for Grok CLI client integration."""

from pathlib import Path

from typer.testing import CliRunner

from llm_ide_rules import app
from llm_ide_rules.clients import get_client
from llm_ide_rules.markdown_parser import render_instruction_doc
from llm_ide_rules.models import InstructionDoc, RuleSection


def normalize_whitespace(text: str) -> str:
    """Normalize whitespace for comparison."""
    lines = text.strip().split("\n")
    normalized_lines = [line.rstrip() for line in lines]
    while normalized_lines and not normalized_lines[-1]:
        normalized_lines.pop()
    return "\n".join(normalized_lines)


def extract_sections(text: str) -> dict[str, str]:
    """Extract sections from markdown text for easier comparison."""
    marker = "<!-- END CLONED INSTRUCTIONS -->"
    if marker in text:
        text = text.split(marker, 1)[0]

    sections: dict[str, str] = {}
    current_section: str | None = None
    current_content: list[str] = []

    for line in text.split("\n"):
        if line.startswith("## "):
            if current_section:
                sections[current_section] = "\n".join(current_content).strip()
            current_section = line[3:].strip()
            current_content = []
        else:
            current_content.append(line)

    if current_section:
        sections[current_section] = "\n".join(current_content).strip()

    return sections


def test_grok_write_rule(tmp_path: Path):
    """Test that Grok backend renders rules with correct YAML frontmatter."""
    client = get_client("grok")
    doc = InstructionDoc(
        preamble="General rules.",
        sections=(
            RuleSection(
                title="Python",
                slug="python",
                body="Python rules here.",
                globs=("*.py",),
                apply_mode="glob",
                description="Python development rules",
            ),
            RuleSection(
                title="React",
                slug="react",
                body="React rules.",
                apply_mode="manual",
                description="React frontend rules",
            ),
        ),
    )

    artifacts, _ = client.backend.render(doc, tmp_path)
    by_path = {a.rel_path.as_posix(): a.content for a in artifacts}

    python_content = by_path[".agents/rules/python.md"]
    assert "description: Python development rules" in python_content
    assert 'globs: ["*.py"]' in python_content
    assert "alwaysApply: false" in python_content
    assert "Python rules here." in python_content

    react_content = by_path[".agents/rules/react.md"]
    assert "description: React frontend rules" in react_content
    assert "globs: []" in react_content
    assert "alwaysApply: false" in react_content

    general_content = by_path[".agents/rules/general.md"]
    assert "description: General Instructions" in general_content
    assert "globs: []" in general_content
    assert "alwaysApply: true" in general_content


def test_grok_detected_from_agents_rules_dir(tmp_path: Path):
    """Exploding grok creates .agents/rules and subsequent detection recognizes grok."""
    runner = CliRunner()
    (tmp_path / "instructions.md").write_text("## Python\n\nPython rules.\n")

    explode_result = runner.invoke(app, ["explode", "grok", "--target", str(tmp_path)])
    assert explode_result.exit_code == 0

    exploded_result = runner.invoke(app, ["exploded", "--target", str(tmp_path)])
    assert exploded_result.exit_code == 0
    assert exploded_result.stdout.strip().splitlines() == ["grok"]


def test_roundtrip_grok_instructions(tmp_path: Path):
    """Test explode -> implode grok produces equivalent instructions.md."""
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

    explode_result = runner.invoke(app, ["explode", "grok", "--target", str(tmp_path)])
    assert explode_result.exit_code == 0
    assert (tmp_path / ".agents/rules/python.md").exists()
    assert (tmp_path / ".agents/rules/react.md").exists()

    implode_result = runner.invoke(
        app,
        ["implode", "grok", "--output", "roundtrip.md", "--target", str(tmp_path)],
    )
    assert implode_result.exit_code == 0

    roundtrip_content = (tmp_path / "roundtrip.md").read_text(encoding="utf-8")
    original_sections = extract_sections(original_content)
    roundtrip_sections = extract_sections(roundtrip_content)

    assert set(original_sections.keys()) == set(roundtrip_sections.keys())
    for section_name in original_sections:
        assert normalize_whitespace(
            original_sections[section_name]
        ) == normalize_whitespace(roundtrip_sections[section_name])


def test_bundle_rules_skips_title_description(tmp_path: Path):
    """Test collect skips Description when it matches the title, preserving distinct ones."""
    client = get_client("grok")
    rules_dir = tmp_path / ".agents/rules"
    rules_dir.mkdir(parents=True)

    (rules_dir / "react.md").write_text(
        "---\ndescription: React\nglobs: []\nalwaysApply: true\n---\n\n## React\n\nReact instructions.\n"
    )
    (rules_dir / "python.md").write_text(
        "---\ndescription: Python coding style\nglobs: []\nalwaysApply: true\n---\n\n## Python\n\nPython instructions.\n"
    )

    doc = client.backend.collect(tmp_path)
    bundled = render_instruction_doc(doc)
    assert "## React" in bundled
    assert "Description: React" not in bundled
    assert "## Python" in bundled
    assert "Description: Python coding style" in bundled
