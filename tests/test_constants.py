"""Test constants module functionality."""

from llm_ide_rules.constants import (
    filename_to_header,
    header_to_filename,
    parse_client_names,
)


def test_parse_client_names():
    assert parse_client_names(None) == []
    assert parse_client_names("cursor") == ["cursor"]
    assert parse_client_names("cursor,claude") == ["cursor", "claude"]
    assert parse_client_names("cursor, claude") == ["cursor", "claude"]
    assert parse_client_names("cursor,claude,cursor") == ["cursor", "claude"]
    assert parse_client_names(["cursor", "github,claude"]) == [
        "cursor",
        "github",
        "claude",
    ]
    assert parse_client_names(["cursor,github", "claude"]) == [
        "cursor",
        "github",
        "claude",
    ]
    assert parse_client_names("cursor,") == ["cursor"]


def test_header_to_filename_simple():
    """Test converting simple headers to filenames."""
    assert header_to_filename("Python") == "python"
    assert header_to_filename("React") == "react"
    assert header_to_filename("FastAPI") == "fastapi"


def test_header_to_filename_multi_word():
    """Test converting multi-word headers to filenames."""
    assert header_to_filename("React Router") == "react-router"
    assert header_to_filename("Python App") == "python-app"
    assert header_to_filename("Pytest Integration Tests") == "pytest-integration-tests"


def test_header_to_filename_already_lowercase():
    """Test converting already lowercase headers."""
    assert header_to_filename("typescript") == "typescript"
    assert header_to_filename("shell") == "shell"


def test_filename_to_header_simple():
    """Test converting simple filenames to headers."""
    assert filename_to_header("python") == "Python"
    assert filename_to_header("react") == "React"
    assert filename_to_header("fastapi") == "Fastapi"


def test_filename_to_header_multi_word():
    """Test converting multi-word filenames to headers."""
    assert filename_to_header("react-router") == "React Router"
    assert filename_to_header("python-app") == "Python App"
    assert filename_to_header("pytest-integration-tests") == "Pytest Integration Tests"


def test_filename_to_header_already_capitalized():
    """Test converting already capitalized filenames."""
    assert filename_to_header("Python") == "Python"
    assert filename_to_header("FastAPI") == "Fastapi"


def test_header_to_filename_roundtrip():
    """Test that header_to_filename and filename_to_header are symmetric for simple cases."""
    headers = ["Python", "React", "TypeScript", "FastAPI"]

    for header in headers:
        filename = header_to_filename(header)
        # Note: roundtrip won't preserve original casing for acronyms
        # This is expected behavior - filename_to_header uses title()
        result = filename_to_header(filename)
        assert result.lower() == header.lower()


def test_header_to_filename_special_characters():
    """Test that header_to_filename handles spaces and unsafe path chars."""
    assert header_to_filename("My Special Rule") == "my-special-rule"
    assert (
        header_to_filename("Rule With  Multiple  Spaces")
        == "rule-with--multiple--spaces"
    )
    assert header_to_filename("CI/CD") == "ci-cd"
    assert header_to_filename("Node.js") == "node.js"


def test_filename_to_header_special_characters():
    """Test that filename_to_header handles dashes correctly."""
    assert filename_to_header("my-special-rule") == "My Special Rule"
    assert (
        filename_to_header("rule-with--multiple--dashes")
        == "Rule With  Multiple  Dashes"
    )
