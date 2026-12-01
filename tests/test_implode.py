"""Test implode command functionality."""

from pathlib import Path

from typer.testing import CliRunner

from llm_ide_rules import app


def test_implode_help():
    """Test that implode command shows help."""
    runner = CliRunner()
    result = runner.invoke(app, ["implode", "--help"])
    assert result.exit_code == 0
    assert "Bundle rule files into a single instruction file" in result.stdout


def test_implode_preserves_custom_instructions(tmp_path: Path):
    """Test that implode preserves custom instructions after the marker."""
    runner = CliRunner()

    output_file = tmp_path / "instructions.md"
    output_file.write_text(
        "Old rules\n<!-- END CLONED INSTRUCTIONS -->\nMy Custom Rules",
        encoding="utf-8",
    )

    cursor_rules_dir = tmp_path / ".cursor/rules"
    cursor_rules_dir.mkdir(parents=True)
    (cursor_rules_dir / "python.mdc").write_text(
        "---\ndescription: Python\n---\n## Python\n\nNew remote rules",
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["implode", "cursor", "--output", str(output_file), "--target", str(tmp_path)],
    )

    assert result.exit_code == 0
    content = output_file.read_text(encoding="utf-8")
    assert "New remote rules" in content
    assert "<!-- END CLONED INSTRUCTIONS -->" in content
    assert "My Custom Rules" in content
    assert "Old rules" not in content


def test_implode_does_not_accumulate_newlines_on_repeated_runs(tmp_path: Path):
    runner = CliRunner()
    output_file = tmp_path / "instructions.md"

    cursor_rules_dir = tmp_path / ".cursor/rules"
    cursor_rules_dir.mkdir(parents=True)
    (cursor_rules_dir / "python.mdc").write_text(
        "---\ndescription: Python\n---\n## Python\n\nRule content",
        encoding="utf-8",
    )

    for _ in range(3):
        result = runner.invoke(
            app,
            [
                "implode",
                "cursor",
                "--output",
                str(output_file),
                "--target",
                str(tmp_path),
            ],
        )
        assert result.exit_code == 0

    content1 = output_file.read_text(encoding="utf-8")
    assert content1.endswith("<!-- END CLONED INSTRUCTIONS -->\n")
    assert not content1.endswith("<!-- END CLONED INSTRUCTIONS -->\n\n")

    output_file.write_text(f"{content1}\n# My Custom Rules\n", encoding="utf-8")

    for _ in range(3):
        result = runner.invoke(
            app,
            [
                "implode",
                "cursor",
                "--output",
                str(output_file),
                "--target",
                str(tmp_path),
            ],
        )
        assert result.exit_code == 0

    content2 = output_file.read_text(encoding="utf-8")
    assert "<!-- END CLONED INSTRUCTIONS -->\n\n# My Custom Rules\n" in content2
    assert "<!-- END CLONED INSTRUCTIONS -->\n\n\n" not in content2


def test_implode_excludes_local_sections_after_marker(tmp_path: Path):
    """Custom local sections exploded to disk are excluded when imploding upstream."""
    runner = CliRunner()
    instructions_path = tmp_path / "instructions.md"
    instructions_path.write_text(
        """# Upstream Preamble

## Python
globs: *.py

Upstream python rule.

<!-- END CLONED INSTRUCTIONS -->

Local preamble rule.

## Local Only Section

Custom repo rule.
""",
        encoding="utf-8",
    )

    explode_result = runner.invoke(
        app, ["explode", "cursor", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0
    assert (tmp_path / ".cursor/rules/local-only-section.mdc").exists()

    # Edit upstream rule on disk
    py_rule = tmp_path / ".cursor/rules/python.mdc"
    py_rule.write_text(
        py_rule.read_text(encoding="utf-8").replace(
            "Upstream python rule.", "Updated python rule."
        ),
        encoding="utf-8",
    )

    for _ in range(2):
        implode_result = runner.invoke(
            app, ["implode", "cursor", "--target", str(tmp_path)]
        )
        assert implode_result.exit_code == 0

    bundled = instructions_path.read_text(encoding="utf-8")
    upstream_part, local_part = bundled.split("<!-- END CLONED INSTRUCTIONS -->", 1)
    assert "Updated python rule." in upstream_part
    assert "Local preamble rule." not in upstream_part
    assert "Local Only Section" not in upstream_part
    assert "Local preamble rule." in local_part
    assert "## Local Only Section" in local_part


def test_implode_cursor_basic_functionality(tmp_path: Path):
    """Test basic implode cursor functionality."""
    runner = CliRunner()

    cursor_rules_dir = tmp_path / ".cursor/rules"
    cursor_rules_dir.mkdir(parents=True)

    (cursor_rules_dir / "python.mdc").write_text(
        """---
name: Python
description: Python development rules
globs: **/*.py
alwaysApply: false
---

## Python

Here are Python rules for development.""",
        encoding="utf-8",
    )

    (cursor_rules_dir / "react.mdc").write_text(
        """---
name: React
description: React development rules
globs: **/*.tsx
alwaysApply: false
---

## React

Here are React rules for frontend development.""",
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["implode", "cursor", "-o", "bundled.md", "-t", str(tmp_path)],
    )

    assert result.exit_code == 0
    assert "Bundled cursor rules into bundled.md" in result.stdout

    content = (tmp_path / "bundled.md").read_text(encoding="utf-8")
    assert "## Python" in content
    assert "## React" in content
    assert "Here are Python rules for development." in content
    assert "Here are React rules for frontend development." in content


def test_implode_github_basic_functionality(tmp_path: Path):
    """Test basic implode github functionality."""
    runner = CliRunner()

    github_instructions_dir = tmp_path / ".github/instructions"
    github_instructions_dir.mkdir(parents=True)

    (github_instructions_dir / "python.instructions.md").write_text(
        """---
applyTo: "**/*.py"
---

## Python

Here are Python instructions for development.""",
        encoding="utf-8",
    )

    (github_instructions_dir / "react.instructions.md").write_text(
        """---
applyTo: "**/*.tsx"
---

## React

Here are React instructions for frontend development.""",
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["implode", "github", "-o", "bundled-github.md", "-t", str(tmp_path)],
    )

    assert result.exit_code == 0
    assert "Bundled github rules into bundled-github.md" in result.stdout

    content = (tmp_path / "bundled-github.md").read_text(encoding="utf-8")
    assert "## Python" in content
    assert "## React" in content
    assert "Here are Python instructions for development." in content
    assert "Here are React instructions for frontend development." in content


def test_implode_cursor_missing_directory(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(
        app, ["implode", "cursor", "-o", "bundled.md", "-t", str(tmp_path)]
    )
    assert result.exit_code == 1


def test_implode_github_missing_directory(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(
        app, ["implode", "github", "-o", "bundled.md", "-t", str(tmp_path)]
    )
    assert result.exit_code == 1


def test_implode_no_args_auto_detects_or_errors(tmp_path: Path):
    """Test implode with no agent argument detects on disk or fails cleanly when empty."""
    runner = CliRunner()

    empty_result = runner.invoke(app, ["implode", "--target", str(tmp_path)])
    assert empty_result.exit_code == 1
    assert "No agent rule files found" in empty_result.stderr

    rules_dir = tmp_path / ".cursor" / "rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / "python.mdc").write_text("## Python\n\nPython rules.\n")

    detected_result = runner.invoke(app, ["implode", "--target", str(tmp_path)])
    assert detected_result.exit_code == 0
    assert "Detected active agents: cursor" in detected_result.stdout
    assert (tmp_path / "instructions.md").exists()


def test_implode_claude_basic_functionality(tmp_path: Path):
    runner = CliRunner()

    claude_rules_dir = tmp_path / ".claude/rules"
    claude_rules_dir.mkdir(parents=True)
    (claude_rules_dir / "python.md").write_text(
        """---
paths:
  - "**/*.py"
---

## Python

Here are Python rules for development.""",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["implode", "claude", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Bundled claude rules into instructions.md" in result.stdout

    content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert "## Python" in content
    assert "globs: **/*.py" in content
    assert "Here are Python rules for development." in content


def test_implode_opencode_basic_functionality(tmp_path: Path):
    runner = CliRunner()

    (tmp_path / "AGENTS.md").write_text(
        "# General\n\n## Python\n\nHere are Python rules.\n",
        encoding="utf-8",
    )

    result = runner.invoke(app, ["implode", "opencode", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Bundled opencode rules into instructions.md" in result.stdout
    content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert "## Python" in content
    assert "Here are Python rules." in content


def test_implode_codex_basic_functionality(tmp_path: Path):
    runner = CliRunner()

    (tmp_path / "AGENTS.md").write_text("General Codex rules.\n", encoding="utf-8")

    result = runner.invoke(app, ["implode", "codex", "--target", str(tmp_path)])

    assert result.exit_code == 0
    assert "Bundled codex rules into instructions.md" in result.stdout
    assert "General Codex rules." in (tmp_path / "instructions.md").read_text(
        encoding="utf-8"
    )


def test_implode_codex_missing_agents_md(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(
        app, ["implode", "codex", "-o", "bundled.md", "-t", str(tmp_path)]
    )
    assert result.exit_code == 1


def test_implode_opencode_missing_agents_md(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(
        app, ["implode", "opencode", "-o", "bundled.md", "-t", str(tmp_path)]
    )
    assert result.exit_code == 1


def test_implode_claude_from_subdirectory(tmp_path: Path, monkeypatch):
    """Test that implode claude works when run from within the .claude directory."""
    runner = CliRunner()

    claude_rules_dir = tmp_path / ".claude" / "rules"
    claude_rules_dir.mkdir(parents=True)
    (claude_rules_dir / "python.md").write_text(
        "## Python\n\nHere are Python rules for development.",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path / ".claude")
    result = runner.invoke(app, ["implode", "claude"])

    assert result.exit_code == 0
    assert "Bundled claude rules into instructions.md" in result.stdout

    instructions_file = tmp_path / "instructions.md"
    assert instructions_file.exists()
    content = instructions_file.read_text(encoding="utf-8")
    assert "## Python" in content
    assert "Here are Python rules for development." in content


def test_implode_claude_missing_rules_directory(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(
        app, ["implode", "claude", "-o", "bundled.md", "-t", str(tmp_path)]
    )
    assert result.exit_code == 1


def test_implode_cursor_preserves_globs(tmp_path: Path):
    runner = CliRunner()

    cursor_rules_dir = tmp_path / ".cursor/rules"
    cursor_rules_dir.mkdir(parents=True)

    (cursor_rules_dir / "python.mdc").write_text(
        """---
description: Python rules
globs: "**/*.py"
alwaysApply: false
---

## Python

Here are Python rules for development.""",
        encoding="utf-8",
    )

    (cursor_rules_dir / "typescript.mdc").write_text(
        """---
description: TypeScript rules
globs: "**/*.ts"
alwaysApply: false
---

## TypeScript

Here are TypeScript rules for development.""",
        encoding="utf-8",
    )

    result = runner.invoke(
        app, ["implode", "cursor", "-o", "bundled.md", "-t", str(tmp_path)]
    )

    assert result.exit_code == 0
    content = (tmp_path / "bundled.md").read_text(encoding="utf-8")
    assert "## Python" in content
    assert "globs: **/*.py" in content
    assert "## TypeScript" in content
    assert "globs: **/*.ts" in content


def test_implode_github_preserves_globs_and_header_casing(tmp_path: Path):
    """Test that implode github preserves applyTo globs and header casing like JavaScript."""
    runner = CliRunner()

    github_instructions_dir = tmp_path / ".github/instructions"
    github_instructions_dir.mkdir(parents=True)

    (github_instructions_dir / "python.instructions.md").write_text(
        """---
applyTo: "**/*.py"
---

## Python

Here are Python instructions for development.""",
        encoding="utf-8",
    )

    (github_instructions_dir / "javascript.instructions.md").write_text(
        """---
applyTo: "**/*.js"
---

## JavaScript

Here are JavaScript instructions for development.""",
        encoding="utf-8",
    )

    result = runner.invoke(
        app, ["implode", "github", "-o", "bundled-github.md", "-t", str(tmp_path)]
    )

    assert result.exit_code == 0
    content = (tmp_path / "bundled-github.md").read_text(encoding="utf-8")
    assert "## Python" in content
    assert "globs: **/*.py" in content
    assert "## JavaScript" in content
    assert "globs: **/*.js" in content


def test_implode_preserves_existing_file_when_empty_rules_dir(tmp_path: Path):
    """An empty rules directory must not delete an existing instructions.md."""
    runner = CliRunner()
    (tmp_path / ".cursor" / "rules").mkdir(parents=True)
    instructions_path = tmp_path / "instructions.md"
    instructions_path.write_text("# Important local file\n", encoding="utf-8")

    result = runner.invoke(app, ["implode", "cursor", "--target", str(tmp_path)])
    assert result.exit_code == 0
    assert instructions_path.read_text(encoding="utf-8") == "# Important local file\n"


def test_implode_agents_ignores_node_modules_and_venv(tmp_path: Path):
    """Imploding AGENTS.md ignores AGENTS.md files inside node_modules and .venv."""
    runner = CliRunner()
    (tmp_path / "AGENTS.md").write_text("## Root Rule\n\nKeep me.\n", encoding="utf-8")

    nm = tmp_path / "node_modules" / "some-pkg"
    nm.mkdir(parents=True)
    (nm / "AGENTS.md").write_text("## ThirdParty\n\nIgnore me.\n", encoding="utf-8")

    venv = tmp_path / ".venv" / "lib"
    venv.mkdir(parents=True)
    (venv / "AGENTS.md").write_text("## VenvPkg\n\nIgnore venv.\n", encoding="utf-8")

    result = runner.invoke(app, ["implode", "agents", "--target", str(tmp_path)])
    assert result.exit_code == 0
    content = (tmp_path / "instructions.md").read_text(encoding="utf-8")
    assert "## Root Rule" in content
    assert "ThirdParty" not in content
    assert "VenvPkg" not in content


def test_explode_implode_roundtrip_preserves_globs(tmp_path: Path):
    runner = CliRunner()

    original_content = """## Python

globs: **/*.py

Here are Python rules for development.

## TypeScript

globs: **/*.ts

Here are TypeScript rules for development."""
    (tmp_path / "instructions.md").write_text(original_content, encoding="utf-8")

    explode_result = runner.invoke(
        app, ["explode", "cursor", "--target", str(tmp_path)]
    )
    assert explode_result.exit_code == 0

    implode_result = runner.invoke(
        app, ["implode", "cursor", "-o", "bundled.md", "-t", str(tmp_path)]
    )
    assert implode_result.exit_code == 0

    bundled_content = (tmp_path / "bundled.md").read_text(encoding="utf-8")
    assert "## Python" in bundled_content
    assert "globs: **/*.py" in bundled_content
    assert "## TypeScript" in bundled_content
    assert "globs: **/*.ts" in bundled_content
