"YAML frontmatter parser and serializer for IDE rule files"

import json
import re
import textwrap

FrontmatterValue = str | bool | list[str] | None

_TOP_LEVEL_KEY_RE = re.compile(
    r"""
    ^                       # start of line
    (?P<key>[A-Za-z0-9_-]+) # frontmatter key name
    \s*:\s*                 # colon separator
    (?P<value>.*)           # rest of line as raw value
    $                       # end of line
    """,
    re.VERBOSE,
)


def _is_valid_frontmatter_block(lines: list[str]) -> bool:
    "verify that lines look like YAML key/value metadata rather than markdown prose"

    has_key = False
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if _TOP_LEVEL_KEY_RE.match(line):
            has_key = True
            continue

        if line[0].isspace() or stripped.startswith("-"):
            continue

        return False

    return has_key


def _unquote_scalar(raw: str) -> str:
    "unquote single- or double-quoted YAML scalars when syntactically wrapped"

    if len(raw) >= 2 and raw.startswith('"') and raw.endswith('"'):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, str):
                return loaded
        except ValueError:
            return raw[1:-1]

    if len(raw) >= 2 and raw.startswith("'") and raw.endswith("'"):
        return raw[1:-1].replace("''", "'")

    return raw


def _parse_inline_list(raw: str) -> list[str]:
    'parse an inline YAML list like ["*.py", "*.pyi"]'

    inner = raw[1:-1].strip()
    if not inner:
        return []

    items: list[str] = []
    current: list[str] = []
    in_quote: str | None = None
    brace_depth = 0
    idx = 0

    while idx < len(inner):
        ch = inner[idx]
        if in_quote:
            if ch == "\\" and in_quote == '"' and idx + 1 < len(inner):
                current.append(ch)
                current.append(inner[idx + 1])
                idx += 2
                continue
            if ch == in_quote:
                in_quote = None
            current.append(ch)
        elif ch in ('"', "'"):
            in_quote = ch
            current.append(ch)
        elif ch == "{":
            brace_depth += 1
            current.append(ch)
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
            current.append(ch)
        elif ch == "," and brace_depth == 0:
            item = _unquote_scalar("".join(current).strip())
            if item:
                items.append(item)
            current = []
        else:
            current.append(ch)
        idx += 1

    trailing = _unquote_scalar("".join(current).strip())
    if trailing:
        items.append(trailing)

    return items


def parse_frontmatter(text: str) -> tuple[dict[str, FrontmatterValue], str]:
    """Parse leading YAML frontmatter block and return (metadata, body).

    Handles unquoted glob tokens such as `globs: **/*.py` safely and avoids
    stripping content between markdown horizontal rules (`---`).
    """

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text

    close_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            close_idx = idx
            break

    if close_idx is None:
        return {}, text

    fm_lines = lines[1:close_idx]
    if not _is_valid_frontmatter_block(fm_lines):
        return {}, text

    metadata: dict[str, FrontmatterValue] = {}
    idx = 0
    while idx < len(fm_lines):
        line = fm_lines[idx]
        match = _TOP_LEVEL_KEY_RE.match(line)
        if not match:
            idx += 1
            continue

        key = match.group("key")
        raw_val = match.group("value").strip()

        if raw_val in {"|", "|-", ">", ">-"}:
            block_lines: list[str] = []
            idx += 1
            while idx < len(fm_lines):
                next_line = fm_lines[idx]
                if next_line.strip() and not next_line[0].isspace():
                    break
                block_lines.append(next_line)
                idx += 1

            while block_lines and not block_lines[-1].strip():
                block_lines.pop()

            dedented = textwrap.dedent("\n".join(block_lines))
            if raw_val.startswith("|"):
                metadata[key] = dedented
            else:
                metadata[key] = " ".join(
                    part.strip() for part in dedented.splitlines() if part.strip()
                )
            continue

        if raw_val == "":
            list_items: list[str] = []
            lookahead = idx + 1
            while lookahead < len(fm_lines):
                next_line = fm_lines[lookahead]
                stripped = next_line.strip()
                if not stripped or stripped.startswith("#"):
                    lookahead += 1
                    continue
                if stripped.startswith("- "):
                    list_items.append(_unquote_scalar(stripped[2:].strip()))
                    lookahead += 1
                    continue
                if stripped == "-":
                    lookahead += 1
                    continue
                break

            if list_items:
                metadata[key] = list_items
                idx = lookahead
            else:
                metadata[key] = None
                idx += 1
            continue

        if raw_val.startswith("[") and raw_val.endswith("]"):
            metadata[key] = _parse_inline_list(raw_val)
            idx += 1
            continue

        if raw_val.lower() == "true":
            metadata[key] = True
            idx += 1
            continue

        if raw_val.lower() == "false":
            metadata[key] = False
            idx += 1
            continue

        metadata[key] = _unquote_scalar(raw_val)
        idx += 1

    body = "\n".join(lines[close_idx + 1 :]).lstrip("\n")
    return metadata, body


def format_yaml_scalar(value: str) -> str:
    "format a string scalar for YAML frontmatter, quoting only when syntax requires it"

    if not value:
        return '""'

    needs_quoting = (
        "\n" in value
        or value != value.strip()
        or ": " in value
        or " #" in value
        or value.endswith(":")
        or value[0] in "-?:,[]{}#&*!|>'\"%@`"
        or value.lower() in {"true", "false", "null", "yes", "no", "on", "off", "~"}
    )
    if needs_quoting:
        return json.dumps(value)

    return value
