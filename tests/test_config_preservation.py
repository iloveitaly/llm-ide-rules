"""Test JSON/JSONC preservation during configuration updates."""

from pathlib import Path
from textwrap import dedent

import json5

from llm_ide_rules.utils import modify_json_file


def test_modify_json_file_preserves_comments(tmp_path: Path):
    """Test that modifying settings.json preserves comments and structure."""
    settings_file = tmp_path / "settings.json"

    original_content = dedent("""
    {
        // This is a comment
        "editor.fontSize": 14,
        /* Another comment */
        "workbench.colorTheme": "Default Dark+",
        "chat.useAgentsMdFile": false // We will change this
    }
    """).strip()

    settings_file.write_text(original_content, encoding="utf-8")

    updates: dict[str, object] = {
        "chat.useAgentsMdFile": True,
        "chat.useNestedAgentsMdFiles": True,
    }

    changed = modify_json_file(settings_file, updates)
    assert changed is True

    new_content = settings_file.read_text(encoding="utf-8")
    assert "// This is a comment" in new_content
    assert "/* Another comment */" in new_content
    assert '"editor.fontSize": 14' in new_content
    assert '"chat.useAgentsMdFile": true' in new_content
    assert "// We will change this" in new_content
    assert '"chat.useNestedAgentsMdFiles": true' in new_content

    parsed = json5.loads(new_content)
    assert isinstance(parsed, dict)
    assert parsed["chat.useAgentsMdFile"] is True
    assert parsed["chat.useNestedAgentsMdFiles"] is True


def test_modify_json_file_edge_cases(tmp_path: Path):
    """Handle URLs containing //, escaped quotes, trailing commas, and empty objects."""
    # Case 1: URL value containing // + inline comment after trailing comma
    url_file = tmp_path / "urls.json"
    url_file.write_text(
        '{\n  "schema": "https://example.com/a//b",\n  "note": "say \\"hi\\"", // trailing\n}\n',
        encoding="utf-8",
    )
    modify_json_file(
        url_file,
        {"schema": "https://updated.example.com", "chat.useAgentsMdFile": True},
    )
    url_text = url_file.read_text(encoding="utf-8")
    assert "// trailing" in url_text
    assert url_text.count(",,") == 0
    parsed = json5.loads(url_text)
    assert parsed["schema"] == "https://updated.example.com"
    assert parsed["note"] == 'say "hi"'
    assert parsed["chat.useAgentsMdFile"] is True

    # Case 2: Empty JSONC object
    empty_file = tmp_path / "empty.json"
    empty_file.write_text("{\n  // empty\n}\n", encoding="utf-8")
    modify_json_file(empty_file, {"chat.useAgentsMdFile": True})
    empty_text = empty_file.read_text(encoding="utf-8")
    assert "// empty" in empty_text
    assert json5.loads(empty_text)["chat.useAgentsMdFile"] is True

    # Case 3: No-op when values already match
    assert modify_json_file(empty_file, {"chat.useAgentsMdFile": True}) is False
