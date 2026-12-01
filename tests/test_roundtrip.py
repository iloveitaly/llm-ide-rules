"""Test round-trip functionality: explode -> implode produces equivalent content."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from llm_ide_rules import app
from llm_ide_rules.constants import EXPLODE_AGENTS
from llm_ide_rules.markdown_parser import parse_instruction_doc, parse_source_document

REPO_ROOT = Path(__file__).resolve().parents[1]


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


def test_roundtrip_cursor_instructions(tmp_path: Path):
    """Test explode -> implode cursor produces equivalent instructions.md."""
    runner = CliRunner()

    original_content = """# Sample Instructions

## Python

Here are Python rules for development.

Use Python 3.13 and prefer Pathlib.

## React

Here are React rules for frontend development.

Use functional components and hooks.

## TypeScript

Here are TypeScript rules.

Use strict mode.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "cursor", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0

    assert (tmp_path / ".cursor/rules/python.mdc").exists()
    assert (tmp_path / ".cursor/rules/react.mdc").exists()
    assert (tmp_path / ".cursor/rules/typescript.mdc").exists()

    implode_result = runner.invoke(
        app, ["implode", "cursor", "-o", "roundtrip.md", "-t", str(tmp_path)]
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


def test_roundtrip_github_instructions(tmp_path: Path):
    """Test explode -> implode github produces equivalent instructions.md."""
    runner = CliRunner()

    original_content = """# Sample Instructions

## Python

Here are Python instructions for development.

Follow PEP 8.

## React

Here are React instructions for frontend development.

Use JSX syntax.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "github", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0
    assert (tmp_path / ".github/instructions/python.instructions.md").exists()
    assert (tmp_path / ".github/instructions/react.instructions.md").exists()

    implode_result = runner.invoke(
        app, ["implode", "github", "-o", "roundtrip.md", "-t", str(tmp_path)]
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


def test_roundtrip_preserves_section_order(tmp_path: Path):
    """Test that round-trip preserves instructions.md section order."""
    runner = CliRunner()

    original_content = """# Sample Instructions

## Python

Python rules.

## React

React rules.

## TypeScript

TypeScript rules.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "cursor", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0

    implode_result = runner.invoke(
        app, ["implode", "cursor", "--target", str(tmp_path)]
    )
    assert implode_result.exit_code == 0

    roundtrip_content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    python_pos = roundtrip_content.find("## Python")
    react_pos = roundtrip_content.find("## React")
    typescript_pos = roundtrip_content.find("## TypeScript")

    assert python_pos != -1
    assert react_pos != -1
    assert typescript_pos != -1
    assert python_pos < react_pos < typescript_pos


def test_roundtrip_with_unmapped_sections(tmp_path: Path):
    """Test round-trip with sections without globs (always-apply rules)."""
    runner = CliRunner()

    original_content = """# Sample Instructions

## Python

Python rules.

## Custom Unmapped Section

This section is not in sections.json.

It should be treated as always-apply.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "cursor", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0

    rule_file = tmp_path / ".cursor/rules/custom-unmapped-section.mdc"
    assert rule_file.exists()
    assert "alwaysApply: true" in rule_file.read_text(encoding="utf-8")

    implode_result = runner.invoke(
        app, ["implode", "cursor", "-o", "roundtrip.md", "-t", str(tmp_path)]
    )
    assert implode_result.exit_code == 0

    roundtrip_content = (tmp_path / "roundtrip.md").read_text(encoding="utf-8")
    orig_sections = extract_sections(original_content)
    roundtrip_sections = extract_sections(roundtrip_content)

    assert "Custom Unmapped Section" in roundtrip_sections
    assert normalize_whitespace(
        orig_sections["Custom Unmapped Section"]
    ) == normalize_whitespace(roundtrip_sections["Custom Unmapped Section"])


def test_roundtrip_preserves_multiline_content(tmp_path: Path):
    """Test that round-trip preserves multi-line and formatted content."""
    runner = CliRunner()

    original_content = """# Sample Instructions

## Python

Here are Python rules:

1. Use type hints
2. Follow PEP 8
3. Write docstrings

Example:

```python
def hello(name: str) -> str:
    return f"Hello, {name}"
```

That's all.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "cursor", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0

    implode_result = runner.invoke(
        app, ["implode", "cursor", "-o", "roundtrip.md", "-t", str(tmp_path)]
    )
    assert implode_result.exit_code == 0

    roundtrip_content = (tmp_path / "roundtrip.md").read_text(encoding="utf-8")
    roundtrip_sections = extract_sections(roundtrip_content)

    assert "```python" in roundtrip_sections["Python"]
    assert "def hello(name: str)" in roundtrip_sections["Python"]
    assert "1. Use type hints" in roundtrip_sections["Python"]


def test_roundtrip_claude_preserves_globs(tmp_path: Path):
    """Test explode -> implode claude preserves scoped rule globs."""
    runner = CliRunner()

    original_content = """# Sample Instructions

## TypeScript
globs: web/**/*.ts

Here are TypeScript rules.

## Python

Here are Python rules.
"""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "claude", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0
    assert (tmp_path / ".claude/rules/typescript.md").exists()

    implode_result = runner.invoke(
        app, ["implode", "claude", "-o", "roundtrip.md", "-t", str(tmp_path)]
    )
    assert implode_result.exit_code == 0

    roundtrip_content = (tmp_path / "roundtrip.md").read_text(encoding="utf-8")
    roundtrip_sections = extract_sections(roundtrip_content)

    assert "globs: web/**/*.ts" in roundtrip_sections["TypeScript"]
    assert "Here are TypeScript rules." in roundtrip_sections["TypeScript"]
    assert "Here are Python rules." in roundtrip_sections["Python"]


@pytest.mark.parametrize("agent", EXPLODE_AGENTS)
def test_roundtrip_full_repo_instructions_matrix(tmp_path: Path, agent: str):
    """Every supported client round-trips the repository's real instructions.md."""
    runner = CliRunner()
    real_instructions = (REPO_ROOT / "instructions.md").read_text(encoding="utf-8")
    (tmp_path / "instructions.md").write_text(real_instructions, encoding="utf-8")

    # Create directories referenced by glob prefixes for AGENTS.md splitting
    for subdir in ("migrations/versions", "app/routes", "tests", "web/app/routes"):
        (tmp_path / subdir).mkdir(parents=True, exist_ok=True)

    explode_result = runner.invoke(app, ["explode", agent, "--target", str(tmp_path)])
    assert explode_result.exit_code == 0

    implode_result = runner.invoke(
        app,
        ["implode", agent, "-o", "instructions.md", "--target", str(tmp_path)],
    )
    assert implode_result.exit_code == 0

    original_doc = parse_instruction_doc(real_instructions)
    roundtrip_doc = parse_instruction_doc(
        (tmp_path / "instructions.md").read_text(encoding="utf-8")
    )

    assert roundtrip_doc.preamble == original_doc.preamble
    assert [s.title for s in roundtrip_doc.sections] == [
        s.title for s in original_doc.sections
    ]
    for orig_sec, rt_sec in zip(
        original_doc.sections, roundtrip_doc.sections, strict=True
    ):
        assert rt_sec.body == orig_sec.body
        if agent in {"cursor", "claude", "github", "grok"}:
            assert rt_sec.globs == orig_sec.globs


@pytest.mark.parametrize("agent", ["cursor", "claude", "github", "grok"])
def test_roundtrip_adversarial_inputs(tmp_path: Path, agent: str):
    """Preserve acronyms, slashes, dots, special descriptions, fences, and HRs."""
    runner = CliRunner()
    adversarial = """---

Rule body starting with a horizontal rule.

---

## FastAPI & CI/CD

globs: **/*.ts, **/*.tsx
Description: API: don't break *rules*

Paragraph one.

```python
def sample():
    x = \"\"\"


    ## Inside Code Fence
    \"\"\"
```

## Node.js

Body for dotted section.
"""
    (tmp_path / "instructions.md").write_text(adversarial, encoding="utf-8")

    explode_result = runner.invoke(app, ["explode", agent, "--target", str(tmp_path)])
    assert explode_result.exit_code == 0

    implode_result = runner.invoke(
        app, ["implode", agent, "-o", "roundtrip.md", "--target", str(tmp_path)]
    )
    assert implode_result.exit_code == 0

    roundtrip = (tmp_path / "roundtrip.md").read_text(encoding="utf-8")
    orig_doc = parse_instruction_doc(adversarial)
    rt_doc = parse_source_document(roundtrip).upstream

    assert rt_doc.preamble == orig_doc.preamble
    assert [s.title for s in rt_doc.sections] == ["FastAPI & CI/CD", "Node.js"]
    assert rt_doc.sections[0].globs == ("**/*.ts", "**/*.tsx")
    assert "## Inside Code Fence" in rt_doc.sections[0].body
    assert "\n\n\n    ## Inside Code Fence" in rt_doc.sections[0].body
    assert rt_doc.sections[1].body == "Body for dotted section."
    if agent == "grok":
        assert rt_doc.sections[0].description == "API: don't break *rules*"
