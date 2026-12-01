"domain models for intermediate representation of IDE instruction bundles"

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

ApplyMode = Literal["always", "glob", "manual"]


class RuleSection(BaseModel):
    """
    A single named H2 rule section parsed from or rendered to markdown.
    """

    model_config = ConfigDict(frozen=True)

    title: str
    slug: str
    body: str
    globs: tuple[str, ...] = ()
    apply_mode: ApplyMode = "always"
    description: str | None = None


class InstructionDoc(BaseModel):
    """
    Parsed instruction document containing general preamble and ordered sections.
    """

    model_config = ConfigDict(frozen=True)

    preamble: str = ""
    sections: tuple[RuleSection, ...] = ()

    def is_empty(self) -> bool:
        "return true when neither preamble nor sections have content"

        return not self.preamble.strip() and not self.sections


class SourceDocument(BaseModel):
    """
    Source instructions split on the cloned-instructions marker into upstream and local portions.
    """

    model_config = ConfigDict(frozen=True)

    upstream: InstructionDoc
    local: InstructionDoc | None = None
    raw_local_tail: str = ""

    def merged_for_explode(self) -> InstructionDoc:
        "combine upstream and local instructions so custom local rules are exploded too"

        if self.local is None:
            return self.upstream

        preamble_parts = [p for p in (self.upstream.preamble, self.local.preamble) if p]
        merged_preamble = "\n\n".join(preamble_parts)

        merged_sections: list[RuleSection] = list(self.upstream.sections)
        index_by_slug = {sec.slug: idx for idx, sec in enumerate(merged_sections)}

        for local_sec in self.local.sections:
            existing_idx = index_by_slug.get(local_sec.slug)
            if existing_idx is None:
                index_by_slug[local_sec.slug] = len(merged_sections)
                merged_sections.append(local_sec)
                continue

            up_sec = merged_sections[existing_idx]
            combined_body = "\n\n".join(b for b in (up_sec.body, local_sec.body) if b)
            use_local_mode = local_sec.apply_mode != "always"
            merged_sections[existing_idx] = RuleSection(
                title=up_sec.title,
                slug=up_sec.slug,
                body=combined_body,
                globs=local_sec.globs if use_local_mode else up_sec.globs,
                apply_mode=(
                    local_sec.apply_mode if use_local_mode else up_sec.apply_mode
                ),
                description=(
                    local_sec.description
                    if local_sec.description is not None
                    else up_sec.description
                ),
            )

        return InstructionDoc(
            preamble=merged_preamble,
            sections=tuple(merged_sections),
        )


class FileArtifact(BaseModel):
    """
    A single generated output file relative to the project root.
    """

    model_config = ConfigDict(frozen=True)

    rel_path: Path
    content: str


class ExplodePlan(BaseModel):
    """
    Pure output plan produced by rendering an InstructionDoc across clients.
    """

    model_config = ConfigDict(frozen=True)

    artifacts: tuple[FileArtifact, ...]
    warnings: tuple[str, ...] = ()
    rules_count: int = 0
    created_dirs: tuple[str, ...] = ()
