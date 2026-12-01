"declarative client registry and pure explode planning"

from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from llm_ide_rules.backends import (
    CLAUDE_DIALECT,
    CURSOR_DIALECT,
    GITHUB_DIALECT,
    GROK_DIALECT,
    AgentsMdBackend,
    RuleDirBackend,
)
from llm_ide_rules.constants import EXPLODE_AGENTS, ensure_agents_adapter
from llm_ide_rules.models import ExplodePlan, FileArtifact, InstructionDoc
from llm_ide_rules.utils import modify_json_file

VSCODE_AGENTS_MD_SETTINGS: dict[str, object] = {
    "chat.useAgentsMdFile": True,
    "chat.useNestedAgentsMdFiles": True,
}


class ClientSpec(BaseModel):
    """
    Declarative specification of an IDE/agent client and its storage backend.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    name: str
    backend: RuleDirBackend | AgentsMdBackend
    detect_paths: tuple[str, ...]
    managed_dirs: tuple[str, ...] = ()
    managed_files: tuple[str, ...] = ()
    recursive_files: tuple[str, ...] = ()
    vscode_settings: dict[str, object] | None = None
    supports_agents_md_natively: bool = False

    def detect(self, base_dir: Path) -> bool:
        "return true when any of this client's on-disk markers exist"

        return any((base_dir / rel).exists() for rel in self.detect_paths)

    def configure_agents_md(self, base_dir: Path) -> bool:
        "configure this client to read AGENTS.md when needed"

        if self.vscode_settings is not None:
            settings_path = base_dir / ".vscode" / "settings.json"
            return modify_json_file(settings_path, self.vscode_settings)

        return self.supports_agents_md_natively


_AGENTS_MD_BACKEND = AgentsMdBackend()

CLIENTS: dict[str, ClientSpec] = {
    "cursor": ClientSpec(
        name="cursor",
        backend=RuleDirBackend(CURSOR_DIALECT),
        detect_paths=(".cursor", ".cursorrules"),
        managed_dirs=(".cursor/rules",),
    ),
    "github": ClientSpec(
        name="github",
        backend=RuleDirBackend(GITHUB_DIALECT),
        detect_paths=(".github/copilot-instructions.md", ".github/instructions"),
        managed_dirs=(".github/instructions",),
        managed_files=(".github/copilot-instructions.md",),
        vscode_settings=VSCODE_AGENTS_MD_SETTINGS,
    ),
    "claude": ClientSpec(
        name="claude",
        backend=RuleDirBackend(CLAUDE_DIALECT),
        detect_paths=(".claude", "CLAUDE.md", ".claude.json"),
        managed_dirs=(".claude/rules",),
    ),
    "opencode": ClientSpec(
        name="opencode",
        backend=_AGENTS_MD_BACKEND,
        detect_paths=(".opencode", "opencode.json"),
        supports_agents_md_natively=True,
    ),
    "agents": ClientSpec(
        name="agents",
        backend=_AGENTS_MD_BACKEND,
        detect_paths=("AGENTS.md",),
        recursive_files=("AGENTS.md",),
        supports_agents_md_natively=True,
    ),
    "antigravity": ClientSpec(
        name="antigravity",
        backend=_AGENTS_MD_BACKEND,
        detect_paths=(".gemini", ".antigravity"),
        supports_agents_md_natively=True,
    ),
    "grok": ClientSpec(
        name="grok",
        backend=RuleDirBackend(GROK_DIALECT),
        detect_paths=(".grok", ".agents/rules"),
        managed_dirs=(".agents/rules",),
    ),
    "codex": ClientSpec(
        name="codex",
        backend=_AGENTS_MD_BACKEND,
        detect_paths=(".codex",),
        supports_agents_md_natively=True,
    ),
}


def get_client(name: str) -> ClientSpec:
    "look up a registered ClientSpec by name"

    if name not in CLIENTS:
        raise ValueError(f"Unknown agent: {name}. Available: {list(CLIENTS.keys())}")

    return CLIENTS[name]


def configure_client(name: str, base_dir: Path) -> bool:
    "configure a client (including the vscode alias) to use AGENTS.md"

    if name == "vscode":
        return modify_json_file(
            base_dir / ".vscode" / "settings.json", VSCODE_AGENTS_MD_SETTINGS
        )

    return get_client(name).configure_agents_md(base_dir)


def plan_explode(
    doc: InstructionDoc,
    client_names: Sequence[str],
    working_dir: Path,
    agents_filename: str = "AGENTS.md",
) -> ExplodePlan:
    "build a pure ExplodePlan of FileArtifacts for the requested clients"

    if not client_names or "all" in client_names:
        resolved_names = list(EXPLODE_AGENTS)
    else:
        resolved_names = ensure_agents_adapter(list(client_names))

    artifacts_by_path: dict[Path, FileArtifact] = {}
    warnings: list[str] = []
    created_dirs: list[str] = []
    rendered_agents_md = False

    for name in resolved_names:
        client = get_client(name)
        if isinstance(client.backend, AgentsMdBackend):
            if rendered_agents_md:
                continue
            rendered_agents_md = True
            rendered, backend_warnings = client.backend.render(
                doc, working_dir, filename=agents_filename
            )
        else:
            rendered, backend_warnings = client.backend.render(doc, working_dir)
            if client.managed_dirs:
                top_dir = Path(client.managed_dirs[0]).parts[0]
                created_dirs.append(f"{top_dir}/")

        warnings.extend(backend_warnings)
        for artifact in rendered:
            artifacts_by_path[artifact.rel_path] = artifact

    rules_count = len(doc.sections) + (1 if doc.preamble.strip() else 0)
    return ExplodePlan(
        artifacts=tuple(artifacts_by_path.values()),
        warnings=tuple(warnings),
        rules_count=rules_count,
        created_dirs=tuple(dict.fromkeys(created_dirs)),
    )
