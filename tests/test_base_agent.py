"""Tests for frontmatter codec, backend ordering, client detection, and custom markers."""

from pathlib import Path

from llm_ide_rules.backends import _order_rule_files, _resolve_header_from_stem
from llm_ide_rules.clients import CLIENTS
from llm_ide_rules.frontmatter import format_yaml_scalar, parse_frontmatter
from llm_ide_rules.utils import preserve_custom_content


def test_parse_frontmatter_with_valid_block():
    text = "---\ntitle: Test\nauthor: Someone\n---\n\n# Content\n\nBody."
    meta, body = parse_frontmatter(text)
    assert meta["title"] == "Test"
    assert meta["author"] == "Someone"
    assert body == "# Content\n\nBody."


def test_parse_frontmatter_ignores_horizontal_rules():
    """Do not treat markdown horizontal rules (---) as YAML frontmatter."""
    text = "---\n\nThis paragraph is between horizontal rules, not YAML.\n\n---\n\nMore prose."
    meta, body = parse_frontmatter(text)
    assert meta == {}
    assert body == text


def test_parse_frontmatter_malformed():
    text = "---\ntitle: Test\nThis has no closing delimiter\n\n# Content"
    meta, body = parse_frontmatter(text)
    assert meta == {}
    assert body == text


def test_parse_frontmatter_handles_unquoted_globs_and_lists():
    text = "---\ndescription: Python\nglobs: **/*.py\nalwaysApply: false\n---\nBody"
    meta, body = parse_frontmatter(text)
    assert meta["description"] == "Python"
    assert meta["globs"] == "**/*.py"
    assert meta["alwaysApply"] is False
    assert body == "Body"

    claude_text = '---\npaths:\n  - "**/*.ts"\n  - "**/*.tsx"\n---\nBody'
    claude_meta, _ = parse_frontmatter(claude_text)
    assert claude_meta["paths"] == ["**/*.ts", "**/*.tsx"]


def test_format_yaml_scalar_quotes_special_values():
    assert format_yaml_scalar("Python") == "Python"
    assert format_yaml_scalar("API: v2 rules") == '"API: v2 rules"'
    assert format_yaml_scalar("true") == '"true"'
    assert format_yaml_scalar("*wildcard") == '"*wildcard"'


def test_order_rule_files_with_section_order():
    files = [
        Path("react.mdc"),
        Path("python.mdc"),
        Path("typescript.mdc"),
        Path("unmapped.mdc"),
    ]
    result = _order_rule_files(files, ".mdc", ["Python", "TypeScript", "React"])
    assert [p.stem for p in result] == ["python", "typescript", "react", "unmapped"]


def test_order_rule_files_unmapped_sorted():
    files = [
        Path("zebra.instructions.md"),
        Path("python.instructions.md"),
        Path("alpha.instructions.md"),
    ]
    result = _order_rule_files(files, ".instructions.md", ["Python"])
    assert [p.name for p in result] == [
        "python.instructions.md",
        "alpha.instructions.md",
        "zebra.instructions.md",
    ]


def test_resolve_header_from_stem_preserves_acronyms():
    section_order = ["FastAPI", "SQLModel", "TypeScript"]
    assert _resolve_header_from_stem("fastapi", section_order) == "FastAPI"
    assert _resolve_header_from_stem("sqlmodel", section_order) == "SQLModel"
    assert _resolve_header_from_stem("react-router", section_order) == "React Router"


def test_client_detect_methods(tmp_path: Path):
    """Test detect method across all registered clients."""
    for client in CLIENTS.values():
        assert not client.detect(tmp_path)

    (tmp_path / ".cursor").mkdir()
    assert CLIENTS["cursor"].detect(tmp_path)
    (tmp_path / ".cursor").rmdir()
    (tmp_path / ".cursorrules").touch()
    assert CLIENTS["cursor"].detect(tmp_path)

    (tmp_path / "CLAUDE.md").touch()
    assert CLIENTS["claude"].detect(tmp_path)

    gh_dir = tmp_path / ".github"
    gh_dir.mkdir()
    assert not CLIENTS["github"].detect(tmp_path)
    (gh_dir / "copilot-instructions.md").touch()
    assert CLIENTS["github"].detect(tmp_path)

    (tmp_path / ".agents" / "rules").mkdir(parents=True)
    assert CLIENTS["grok"].detect(tmp_path)
    assert not CLIENTS["antigravity"].detect(tmp_path)

    (tmp_path / ".gemini").mkdir()
    assert CLIENTS["antigravity"].detect(tmp_path)

    (tmp_path / ".codex").mkdir()
    assert CLIENTS["codex"].detect(tmp_path)

    (tmp_path / "opencode.json").touch()
    assert CLIENTS["opencode"].detect(tmp_path)

    (tmp_path / "AGENTS.md").touch()
    assert CLIENTS["agents"].detect(tmp_path)


def test_preserve_custom_content_idempotent():
    base = "# Remote Instructions\n\nRule 1\n"
    content_pass1 = preserve_custom_content(base, "")
    assert (
        content_pass1
        == "# Remote Instructions\n\nRule 1\n\n<!-- END CLONED INSTRUCTIONS -->\n"
    )

    assert preserve_custom_content(base, content_pass1) == content_pass1

    custom_rule = "# Custom Rules\n\nMy custom rule"
    with_custom = f"{content_pass1}\n{custom_rule}\n"
    custom_pass1 = preserve_custom_content(base, with_custom)
    assert (
        custom_pass1
        == f"# Remote Instructions\n\nRule 1\n\n<!-- END CLONED INSTRUCTIONS -->\n\n{custom_rule}\n"
    )
    assert preserve_custom_content(base, custom_pass1) == custom_pass1
