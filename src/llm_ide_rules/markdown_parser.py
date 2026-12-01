"markdown parsing, filtering, and rendering utilities using markdown-it-py"

import fnmatch
import logging
import re
from collections.abc import Sequence
from typing import NamedTuple

from markdown_it import MarkdownIt

# markdown-it emits per-line debug logs for every block rule
logging.getLogger("markdown_it").setLevel(logging.WARNING)

from llm_ide_rules.constants import (
    INSTRUCTIONS_MARKER,
    filename_to_header,
    header_to_filename,
)
from llm_ide_rules.models import (
    ApplyMode,
    InstructionDoc,
    RuleSection,
    SourceDocument,
)

_GLOB_LINE_RE = re.compile(
    r"""
    ^           # start of stripped line
    globs:      # case-insensitive directive prefix
    \s*         # optional separator whitespace
    (?P<val>.*) # glob value
    $           # end of line
    """,
    re.VERBOSE | re.IGNORECASE,
)

_DESCRIPTION_LINE_RE = re.compile(
    r"""
    ^           # start of stripped line
    Description: # directive prefix
    \s*         # optional separator whitespace
    (?P<val>.*) # description text
    $           # end of line
    """,
    re.VERBOSE,
)

_BRACE_GROUP_RE = re.compile(
    r"""
    \{                  # opening brace
    ([^{}]+)            # inner comma-separated alternatives without nested braces
    \}                  # closing brace
    """,
    re.VERBOSE,
)


class SectionData(NamedTuple):
    "data for a parsed section"

    content: list[str]
    glob_pattern: str | None


def split_globs(glob_raw: str) -> tuple[str, ...]:
    "split comma-separated glob patterns while keeping {a,b} brace groups intact"

    patterns: list[str] = []
    current: list[str] = []
    brace_depth = 0

    for ch in glob_raw:
        if ch == "{":
            brace_depth += 1
            current.append(ch)
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
            current.append(ch)
        elif ch == "," and brace_depth == 0:
            part = "".join(current).strip()
            if part:
                patterns.append(part)
            current = []
        else:
            current.append(ch)

    trailing = "".join(current).strip()
    if trailing:
        patterns.append(trailing)

    return tuple(patterns)


def expand_glob_braces(pattern: str) -> list[str]:
    "expand {a,b} brace groups into concrete fnmatch patterns"

    match = _BRACE_GROUP_RE.search(pattern)
    if not match:
        return [pattern]

    prefix = pattern[: match.start()]
    suffix = pattern[match.end() :]
    options = [opt.strip() for opt in match.group(1).split(",")]

    expanded: list[str] = []
    for option in options:
        expanded.extend(expand_glob_braces(f"{prefix}{option}{suffix}"))

    return expanded


def _split_h2_sections(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    "split markdown text once into preamble lines and (header, section_lines) tuples"

    md = MarkdownIt()
    tokens = md.parse(text)
    lines = text.splitlines(keepends=True)

    section_starts: list[tuple[int, str]] = []
    for i, token in enumerate(tokens):
        if (
            token.type == "heading_open"
            and token.tag == "h2"
            and i + 1 < len(tokens)
            and tokens[i + 1].type == "inline"
            and token.map
        ):
            header_content = tokens[i + 1].content.strip()
            section_starts.append((token.map[0], header_content))

    if not section_starts:
        return lines, []

    general_lines = lines[: section_starts[0][0]]
    sections: list[tuple[str, list[str]]] = []

    for i, (start_line, header_name) in enumerate(section_starts):
        end_line = (
            section_starts[i + 1][0] if i + 1 < len(section_starts) else len(lines)
        )
        sections.append((header_name, lines[start_line:end_line]))

    return general_lines, sections


def extract_glob_directive(
    content_lines: list[str],
) -> tuple[list[str], str | None]:
    """Extract glob directive from section content if present.

    Checks the first non-empty line after the header for 'globs: PATTERN'.
    """

    if not content_lines:
        return content_lines, None

    header_idx = None
    for i, line in enumerate(content_lines):
        if line.startswith("## "):
            header_idx = i
            break

    if header_idx is None:
        return content_lines, None

    for i in range(header_idx + 1, len(content_lines)):
        line = content_lines[i].strip()
        if not line:
            continue

        match = _GLOB_LINE_RE.match(line)
        if match:
            glob_value = match.group("val").strip()
            end_idx = i + 1
            while end_idx < len(content_lines) and not content_lines[end_idx].strip():
                end_idx += 1

            has_newlines = any(item.endswith("\n") for item in content_lines)
            blank_line = "\n" if has_newlines else ""
            header_line = content_lines[header_idx]
            if has_newlines and not header_line.endswith("\n"):
                header_line += "\n"

            if end_idx < len(content_lines):
                filtered_content = (
                    content_lines[:header_idx]
                    + [header_line, blank_line]
                    + content_lines[end_idx:]
                )
            else:
                filtered_content = content_lines[:header_idx] + [header_line]
            return filtered_content, glob_value

        break

    return content_lines, None


def parse_sections(text: str) -> tuple[list[str], dict[str, SectionData]]:
    """Parse markdown text into general section and named sections.

    Returns:
        Tuple of (general_lines, sections_dict) where:
        - general_lines: Lines before the first H2 header
        - sections_dict: Dict mapping section names to SectionData (content + glob_pattern)
    """

    general_lines, raw_sections = _split_h2_sections(text)
    if not raw_sections:
        return general_lines, {}

    sections: dict[str, SectionData] = {}
    for header_name, section_content in raw_sections:
        filtered_content, glob_pattern = extract_glob_directive(section_content)
        sections[header_name] = SectionData(
            content=filtered_content,
            glob_pattern=glob_pattern,
        )

    return general_lines, sections


def _parse_section_body_and_metadata(
    title: str, section_lines: list[str]
) -> RuleSection:
    "extract globs, optional description, and clean body from a raw H2 section"

    body_lines = list(section_lines)
    if body_lines and body_lines[0].startswith("## "):
        body_lines = body_lines[1:]

    glob_raw: str | None = None
    description: str | None = None

    idx = 0
    while idx < len(body_lines):
        stripped = body_lines[idx].strip()
        if not stripped:
            idx += 1
            continue

        glob_match = _GLOB_LINE_RE.match(stripped)
        if glob_match and glob_raw is None:
            glob_raw = glob_match.group("val").strip()
            idx += 1
            continue

        desc_match = _DESCRIPTION_LINE_RE.match(stripped)
        if desc_match and description is None:
            description = desc_match.group("val").strip()
            idx += 1
            continue

        break

    body = "".join(body_lines[idx:]).strip()
    slug = header_to_filename(title)

    if glob_raw is None or glob_raw == "":
        apply_mode: ApplyMode = "always"
        globs: tuple[str, ...] = ()
    elif glob_raw.lower() == "manual":
        apply_mode = "manual"
        globs = ()
    else:
        apply_mode = "glob"
        globs = split_globs(glob_raw)

    normalized_desc: str | None = None
    if description and description.lower() not in {
        title.lower(),
        filename_to_header(slug).lower(),
    }:
        normalized_desc = description

    return RuleSection(
        title=title,
        slug=slug,
        body=body,
        globs=globs,
        apply_mode=apply_mode,
        description=normalized_desc,
    )


def parse_instruction_doc(text: str) -> InstructionDoc:
    "parse markdown text into a typed InstructionDoc"

    general_lines, raw_sections = _split_h2_sections(text)
    preamble = "".join(general_lines).strip()
    sections = tuple(
        _parse_section_body_and_metadata(title, lines) for title, lines in raw_sections
    )
    return InstructionDoc(preamble=preamble, sections=sections)


def parse_source_document(text: str) -> SourceDocument:
    "split instructions text at the cloned marker into upstream and local docs"

    if INSTRUCTIONS_MARKER not in text:
        return SourceDocument(upstream=parse_instruction_doc(text))

    upstream_text, raw_local = text.split(INSTRUCTIONS_MARKER, 1)
    upstream_doc = parse_instruction_doc(upstream_text)
    local_stripped = raw_local.strip()
    local_doc = parse_instruction_doc(local_stripped) if local_stripped else None
    return SourceDocument(
        upstream=upstream_doc,
        local=local_doc,
        raw_local_tail=local_stripped,
    )


def strip_local_from_collected(
    collected: InstructionDoc, existing: SourceDocument
) -> InstructionDoc:
    "remove locally appended custom preamble/sections when imploding back upstream"

    if existing.local is None:
        return collected

    preamble = collected.preamble
    local_preamble = existing.local.preamble
    if local_preamble:
        if preamble == local_preamble:
            preamble = ""
        elif preamble.endswith(f"\n\n{local_preamble}"):
            preamble = preamble[: -len(f"\n\n{local_preamble}")].strip()

    upstream_slugs = {sec.slug for sec in existing.upstream.sections}
    local_by_slug = {sec.slug: sec for sec in existing.local.sections}

    filtered_sections: list[RuleSection] = []
    for sec in collected.sections:
        local_match = local_by_slug.get(sec.slug)
        if local_match is None:
            filtered_sections.append(sec)
            continue

        if sec.slug not in upstream_slugs:
            continue

        body = sec.body
        if local_match.body:
            if body == local_match.body:
                body = ""
            elif body.endswith(f"\n\n{local_match.body}"):
                body = body[: -len(f"\n\n{local_match.body}")].strip()

        filtered_sections.append(
            RuleSection(
                title=sec.title,
                slug=sec.slug,
                body=body,
                globs=sec.globs,
                apply_mode=sec.apply_mode,
                description=sec.description,
            )
        )

    return InstructionDoc(preamble=preamble, sections=tuple(filtered_sections))


def render_instruction_doc(doc: InstructionDoc) -> str:
    "render an InstructionDoc back into canonical bundled markdown"

    parts: list[str] = []

    if doc.preamble.strip():
        parts.append(doc.preamble.strip())
        parts.append("\n\n")

    for section in doc.sections:
        parts.append(f"## {section.title}\n\n")

        meta_lines: list[str] = []
        if section.apply_mode == "glob" and section.globs:
            meta_lines.append(f"globs: {', '.join(section.globs)}\n")
        elif section.apply_mode == "manual":
            meta_lines.append("globs: manual\n")

        if section.description:
            meta_lines.append(f"Description: {section.description}\n")

        if meta_lines:
            parts.extend(meta_lines)
            parts.append("\n")

        if section.body.strip():
            parts.append(section.body.strip())
            parts.append("\n\n")

    rendered = "".join(parts).strip()
    return f"{rendered}\n" if rendered else ""


def _globs_match(section_glob: str, filter_pattern: str, bidirectional: bool) -> bool:
    "match a section glob against a filter pattern with brace expansion"

    expanded_sections = expand_glob_braces(section_glob)
    expanded_filters = expand_glob_braces(filter_pattern)

    for sg in expanded_sections:
        for pat in expanded_filters:
            if fnmatch.fnmatch(sg, pat):
                return True
            if bidirectional and fnmatch.fnmatch(pat, sg):
                return True

    return False


def filter_markdown_by_globs(
    text: str,
    exclude_globs: Sequence[str] | None = None,
    include_globs: Sequence[str] | None = None,
    exclude_regex: str | None = None,
) -> tuple[str, list[str]]:
    "filter markdown sections based on exclude/include globs and header regex"

    exclude_patterns = (
        [p.strip() for raw in exclude_globs for p in split_globs(raw) if p.strip()]
        if exclude_globs
        else []
    )
    include_patterns = (
        [p.strip() for raw in include_globs for p in split_globs(raw) if p.strip()]
        if include_globs
        else []
    )

    if not exclude_patterns and not include_patterns and not exclude_regex:
        return text, []

    # re.verbose is omitted because the pattern is user-supplied at runtime
    compiled_exclude_regex = re.compile(exclude_regex) if exclude_regex else None

    include_has_wildcard = any(pat in ("*", "**/*", "**") for pat in include_patterns)
    # bare '*' designates unglobbed sections
    glob_include_patterns = [p for p in include_patterns if p != "*"]

    general_lines, raw_sections = _split_h2_sections(text)
    if not raw_sections:
        return text, []

    result_lines = list(general_lines)
    omitted_headers: list[str] = []

    for header_name, section_content in raw_sections:
        if compiled_exclude_regex and compiled_exclude_regex.search(header_name):
            omitted_headers.append(header_name)
            continue

        _, glob_pattern = extract_glob_directive(section_content)

        if glob_pattern is None or not split_globs(glob_pattern):
            if include_patterns and not include_has_wildcard:
                omitted_headers.append(header_name)
                continue

            result_lines.extend(section_content)
            continue

        section_globs = split_globs(glob_pattern)

        if glob_include_patterns:
            matches_include = any(
                _globs_match(sg, pat, bidirectional=True)
                for pat in glob_include_patterns
                for sg in section_globs
            )
            if not matches_include:
                omitted_headers.append(header_name)
                continue

        if exclude_patterns:
            all_matched = all(
                any(
                    _globs_match(sg, pat, bidirectional=False)
                    for pat in exclude_patterns
                )
                for sg in section_globs
            )
            if all_matched:
                omitted_headers.append(header_name)
                continue

        result_lines.extend(section_content)

    return "".join(result_lines), omitted_headers
