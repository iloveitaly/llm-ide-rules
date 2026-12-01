"shared constants and naming helpers for explode and implode functionality"

import re

VALID_AGENTS = [
    "cursor",
    "github",
    "claude",
    "opencode",
    "agents",
    "antigravity",
    "grok",
    "codex",
    "all",
]

EXPLODE_AGENTS = [name for name in VALID_AGENTS if name != "all"]

# standing rules live in AGENTS.md rather than a vendor-specific rules dir
AGENTS_MD_CLIENTS = frozenset({"opencode", "codex", "antigravity"})

# persistent marker for user custom instructions
INSTRUCTIONS_MARKER = "<!-- END CLONED INSTRUCTIONS -->"

IGNORED_WALK_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".tox",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        "tmp",
    }
)

_UNSAFE_FILENAME_CHARS_RE = re.compile(
    r"""
    (?:                 # match one or more unsafe path/filename characters
        [/\\]           # forward and back slashes
        | [:*?"<>|\x00] # shell and filesystem reserved characters
    )+
    """,
    re.VERBOSE,
)


def ensure_agents_adapter(agent_names: list[str]) -> list[str]:
    "append the AGENTS.md adapter when a client stores standing rules there"

    if "agents" in agent_names:
        return list(agent_names)

    if any(name in AGENTS_MD_CLIENTS for name in agent_names):
        return [*agent_names, "agents"]

    return list(agent_names)


def parse_client_names(value: str | list[str] | None) -> list[str]:
    "split comma-separated client names, preserving order and dropping empties"

    if value is None:
        return []

    raw_values = [value] if isinstance(value, str) else list(value)
    clients: list[str] = []
    for raw in raw_values:
        for client in raw.split(","):
            client = client.strip()
            if client:
                clients.append(client)

    return list(dict.fromkeys(clients))


def header_to_filename(header: str) -> str:
    "convert a section header to a sanitized filename stem"

    sanitized = _UNSAFE_FILENAME_CHARS_RE.sub("-", header.strip())
    return sanitized.lower().replace(" ", "-").strip(".")


def filename_to_header(filename: str) -> str:
    "convert a filename back to a section header"

    return filename.replace("-", " ").title()
