"pure storage backends for rendering and collecting IDE instruction bundles"

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from llm_ide_rules.constants import filename_to_header, header_to_filename
from llm_ide_rules.frontmatter import format_yaml_scalar, parse_frontmatter
from llm_ide_rules.markdown_parser import (
    parse_instruction_doc,
    split_globs,
)
from llm_ide_rules.models import (
    ApplyMode,
    FileArtifact,
    InstructionDoc,
    RuleSection,
)
from llm_ide_rules.utils import find_recursive_files, resolve_target_dir

DialectName = Literal["cursor", "claude", "github", "grok"]


class RuleDirDialect(BaseModel):
    """
    Configuration describing how a rule-directory IDE stores rules on disk.
    """

    model_config = ConfigDict(frozen=True)

    name: DialectName
    rules_dir: str
    extension: str
    preamble_path: str
    recursive_collect: bool = False
    include_description_on_collect: bool = False


CURSOR_DIALECT = RuleDirDialect(
    name="cursor",
    rules_dir=".cursor/rules",
    extension=".mdc",
    preamble_path=".cursor/rules/general.mdc",
)

CLAUDE_DIALECT = RuleDirDialect(
    name="claude",
    rules_dir=".claude/rules",
    extension=".md",
    preamble_path=".claude/rules/general.md",
    recursive_collect=True,
)

GITHUB_DIALECT = RuleDirDialect(
    name="github",
    rules_dir=".github/instructions",
    extension=".instructions.md",
    preamble_path=".github/copilot-instructions.md",
)

GROK_DIALECT = RuleDirDialect(
    name="grok",
    rules_dir=".agents/rules",
    extension=".md",
    preamble_path=".agents/rules/general.md",
    include_description_on_collect=True,
)


def _resolve_header_from_stem(stem: str, section_order: Sequence[str] | None) -> str:
    "resolve canonical header title from filename stem, preserving original acronym casing"

    if section_order:
        for title in section_order:
            if header_to_filename(title) == stem:
                return title

    return filename_to_header(stem)


def _order_rule_files(
    files: list[Path],
    extension: str,
    section_order: Sequence[str] | None,
) -> list[Path]:
    "order rule files according to existing section_order, then alphabetically"

    if not section_order:
        return sorted(files, key=lambda path: path.name)

    by_stem = {path.name.removesuffix(extension): path for path in files}
    ordered: list[Path] = []

    for title in section_order:
        stem = header_to_filename(title)
        match = by_stem.pop(stem, None)
        if match is not None:
            ordered.append(match)

    remaining = sorted(by_stem.values(), key=lambda path: path.name)
    ordered.extend(remaining)
    return ordered


def _extract_leading_h2(body: str) -> tuple[str | None, str]:
    "extract leading ## header from rule body if present and return remaining body"

    lines = body.splitlines()
    if not lines or not lines[0].startswith("## "):
        return None, body.strip()

    header = lines[0][3:].strip()
    remaining = "\n".join(lines[1:]).strip()
    return header, remaining


class RuleDirBackend:
    """
    Pure codec for clients storing per-section rule files inside a directory.
    """

    def __init__(self, dialect: RuleDirDialect) -> None:
        self.dialect = dialect

    def render(
        self, doc: InstructionDoc, root: Path
    ) -> tuple[list[FileArtifact], list[str]]:
        "render an InstructionDoc into rule FileArtifacts without touching disk"

        artifacts: list[FileArtifact] = []
        preamble = doc.preamble.strip()

        if preamble:
            artifacts.append(
                FileArtifact(
                    rel_path=Path(self.dialect.preamble_path),
                    content=self._format_preamble(preamble),
                )
            )

        rules_dir = Path(self.dialect.rules_dir)
        for section in doc.sections:
            rel_path = rules_dir / f"{section.slug}{self.dialect.extension}"
            artifacts.append(
                FileArtifact(
                    rel_path=rel_path,
                    content=self._format_section(section),
                )
            )

        return artifacts, []

    def has_source(self, root: Path, filename: str = "AGENTS.md") -> bool:
        "return true when this backend's rules directory or preamble exists"

        if (root / self.dialect.rules_dir).exists():
            return True

        return (
            self.dialect.name == "github"
            and (root / self.dialect.preamble_path).exists()
        )

    def collect(
        self,
        root: Path,
        section_order: Sequence[str] | None = None,
        filename: str = "AGENTS.md",
    ) -> InstructionDoc:
        "read on-disk rule files into an InstructionDoc"

        preamble = ""
        preamble_file = root / self.dialect.preamble_path
        if preamble_file.is_file():
            raw_preamble = preamble_file.read_text(encoding="utf-8").strip()
            if raw_preamble:
                _, body = parse_frontmatter(raw_preamble)
                preamble = body.strip()

        rules_path = root / self.dialect.rules_dir
        if not rules_path.exists():
            return InstructionDoc(preamble=preamble)

        glob_pattern = f"*{self.dialect.extension}"
        discovered = (
            list(rules_path.rglob(glob_pattern))
            if self.dialect.recursive_collect
            else list(rules_path.glob(glob_pattern))
        )

        preamble_resolved = preamble_file.resolve()
        rule_files = [
            path
            for path in discovered
            if path.is_file() and path.resolve() != preamble_resolved
        ]

        ordered_files = _order_rule_files(
            rule_files, self.dialect.extension, section_order
        )

        sections: list[RuleSection] = []
        for rule_file in ordered_files:
            raw_content = rule_file.read_text(encoding="utf-8").strip()
            if not raw_content:
                continue

            meta, body_after_fm = parse_frontmatter(raw_content)
            extracted_title, body = _extract_leading_h2(body_after_fm)

            stem = rule_file.name.removesuffix(self.dialect.extension)
            title = extracted_title or _resolve_header_from_stem(stem, section_order)
            apply_mode, globs, description = self._extract_rule_metadata(
                meta, title, stem
            )

            sections.append(
                RuleSection(
                    title=title,
                    slug=header_to_filename(title),
                    body=body,
                    globs=globs,
                    apply_mode=apply_mode,
                    description=description,
                )
            )

        return InstructionDoc(preamble=preamble, sections=tuple(sections))

    def _format_preamble(self, preamble: str) -> str:
        "format preamble content according to dialect conventions"

        if self.dialect.name == "cursor":
            return (
                "---\n"
                "description: General Instructions\n"
                "globs: \n"
                "alwaysApply: true\n"
                "---\n"
                f"{preamble}\n"
            )

        if self.dialect.name == "grok":
            return (
                "---\n"
                "description: General Instructions\n"
                "globs: []\n"
                "alwaysApply: true\n"
                "---\n\n"
                f"{preamble}\n"
            )

        return f"{preamble}\n"

    def _format_section(self, section: RuleSection) -> str:
        "format a RuleSection into file text with dialect-specific frontmatter"

        body = (
            f"## {section.title}\n\n{section.body}\n"
            if section.body
            else f"## {section.title}\n"
        )

        if self.dialect.name == "cursor":
            desc = format_yaml_scalar(section.description or section.title)
            globs_val = (
                ", ".join(section.globs)
                if section.apply_mode == "glob" and section.globs
                else ""
            )
            always_apply = "true" if section.apply_mode == "always" else "false"
            return (
                "---\n"
                f"description: {desc}\n"
                f"globs: {globs_val}\n"
                f"alwaysApply: {always_apply}\n"
                "---\n"
                f"{body}"
            )

        if self.dialect.name == "claude":
            if section.apply_mode == "glob" and section.globs:
                paths_yaml = "".join(
                    f"  - {json.dumps(pattern)}\n" for pattern in section.globs
                )
                return f"---\npaths:\n{paths_yaml}---\n\n{body}"
            return body

        if self.dialect.name == "github":
            if section.apply_mode == "glob" and section.globs:
                apply_to = json.dumps(", ".join(section.globs))
                return f"---\napplyTo: {apply_to}\n---\n{body}"
            return body

        desc = format_yaml_scalar(section.description or section.title)
        globs_json = (
            json.dumps(list(section.globs))
            if section.apply_mode == "glob" and section.globs
            else "[]"
        )
        always_apply = "true" if section.apply_mode == "always" else "false"
        return (
            "---\n"
            f"description: {desc}\n"
            f"globs: {globs_json}\n"
            f"alwaysApply: {always_apply}\n"
            "---\n\n"
            f"{body}"
        )

    def _extract_rule_metadata(
        self,
        meta: dict[str, str | bool | list[str] | None],
        title: str,
        stem: str,
    ) -> tuple[ApplyMode, tuple[str, ...], str | None]:
        "decode apply_mode, globs, and optional description from parsed frontmatter"

        globs: tuple[str, ...] = ()
        apply_mode: ApplyMode = "always"

        if self.dialect.name == "claude":
            raw_paths = meta.get("paths")
            if isinstance(raw_paths, list):
                globs = tuple(item for item in raw_paths if item)
            elif isinstance(raw_paths, str) and raw_paths.strip():
                globs = split_globs(raw_paths)
            apply_mode = "glob" if globs else "always"
        elif self.dialect.name == "github":
            raw_apply_to = meta.get("applyTo")
            if isinstance(raw_apply_to, str) and raw_apply_to.strip():
                globs = split_globs(raw_apply_to)
            apply_mode = "glob" if globs else "always"
        else:
            raw_globs = meta.get("globs")
            if isinstance(raw_globs, list):
                globs = tuple(item for item in raw_globs if item)
            elif isinstance(raw_globs, str) and raw_globs.strip():
                globs = split_globs(raw_globs)

            if globs:
                apply_mode = "glob"
            elif meta.get("alwaysApply") is False:
                apply_mode = "manual"
            else:
                apply_mode = "always"

        description: str | None = None
        if self.dialect.include_description_on_collect:
            raw_desc = meta.get("description")
            if isinstance(raw_desc, str):
                cleaned = raw_desc.strip()
                if cleaned and cleaned.lower() not in {
                    title.lower(),
                    filename_to_header(stem).lower(),
                }:
                    description = cleaned

        return apply_mode, globs, description


class AgentsMdBackend:
    """
    Pure codec for clients reading root and directory-scoped AGENTS.md files.
    """

    def render(
        self,
        doc: InstructionDoc,
        root: Path,
        filename: str = "AGENTS.md",
    ) -> tuple[list[FileArtifact], list[str]]:
        "render an InstructionDoc into root and subdirectory AGENTS.md artifacts"

        sections_by_dir: dict[Path, list[RuleSection]] = {root: []}
        warnings: list[str] = []

        for section in doc.sections:
            first_glob = section.globs[0] if section.globs else None
            target_dir = resolve_target_dir(root, first_glob)

            if target_dir != root and first_glob and "**" in first_glob:
                prefix = first_glob.split("**")[0].strip("/")
                potential_dir = root / prefix
                if target_dir != potential_dir:
                    rel_potential = potential_dir.relative_to(root)
                    rel_actual = target_dir.relative_to(root)
                    warnings.append(
                        f"Warning: Directory '{rel_potential}' for section '{section.title}' "
                        f"does not exist. Placing in '{rel_actual}' instead."
                    )

            sections_by_dir.setdefault(target_dir, []).append(section)

        artifacts: list[FileArtifact] = []
        for target_dir, dir_sections in sections_by_dir.items():
            preamble = doc.preamble.strip() if target_dir == root else ""
            if not preamble and not dir_sections:
                continue

            parts: list[str] = []
            if preamble:
                parts.append(preamble)
                parts.append("\n\n")

            for section in dir_sections:
                if section.body:
                    parts.append(f"## {section.title}\n\n{section.body}\n\n")
                else:
                    parts.append(f"## {section.title}\n\n")

            rendered = "".join(parts).strip()
            if not rendered:
                continue

            rel_dir = target_dir.relative_to(root)
            rel_path = Path(filename) if rel_dir == Path(".") else rel_dir / filename
            artifacts.append(FileArtifact(rel_path=rel_path, content=f"{rendered}\n"))

        return artifacts, warnings

    def has_source(self, root: Path, filename: str = "AGENTS.md") -> bool:
        "return true when at least one non-ignored AGENTS.md file exists"

        return bool(find_recursive_files(root, filename))

    def collect(
        self,
        root: Path,
        section_order: Sequence[str] | None = None,
        filename: str = "AGENTS.md",
    ) -> InstructionDoc:
        "bundle root and subdirectory AGENTS.md files into an InstructionDoc"

        agents_files = find_recursive_files(root, filename)
        if not agents_files:
            return InstructionDoc()

        root_resolved = root.resolve()
        root_files = [
            path for path in agents_files if path.parent.resolve() == root_resolved
        ]
        subdir_files = sorted(
            [path for path in agents_files if path.parent.resolve() != root_resolved],
            key=lambda path: path.as_posix(),
        )

        preamble = ""
        sections: list[RuleSection] = []
        seen_titles: set[str] = set()

        for agents_file in [*root_files, *subdir_files]:
            text = agents_file.read_text(encoding="utf-8").strip()
            if not text:
                continue

            parsed = parse_instruction_doc(text)
            is_root = agents_file.parent.resolve() == root_resolved
            if is_root and parsed.preamble and not preamble:
                preamble = parsed.preamble

            rel_dir = (
                None
                if is_root
                else agents_file.parent.resolve().relative_to(root_resolved)
            )
            for section in parsed.sections:
                if section.title in seen_titles:
                    continue

                seen_titles.add(section.title)
                if rel_dir is not None and section.apply_mode == "always":
                    sections.append(
                        RuleSection(
                            title=section.title,
                            slug=section.slug,
                            body=section.body,
                            globs=(f"{rel_dir.as_posix()}/**/*",),
                            apply_mode="glob",
                            description=section.description,
                        )
                    )
                else:
                    sections.append(section)

        if section_order:
            by_slug = {section.slug: section for section in sections}
            ordered_sections: list[RuleSection] = []
            for title in section_order:
                match = by_slug.pop(header_to_filename(title), None)
                if match is not None:
                    ordered_sections.append(match)
            ordered_sections.extend(by_slug.values())
            sections = ordered_sections

        return InstructionDoc(preamble=preamble, sections=tuple(sections))
