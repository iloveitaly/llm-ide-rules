"comment-preserving JSONC top-level property editor"

import json
import re
from collections.abc import Mapping

import json5
from pydantic import BaseModel, ConfigDict

_IDENT_CHAR_RE = re.compile(
    r"""
    [A-Za-z0-9_$.-] # unquoted JSON5 identifier characters
    """,
    re.VERBOSE,
)


class _PropertySpan(BaseModel):
    "span of a top-level JSONC property value"

    model_config = ConfigDict(frozen=True)

    key: str
    val_start: int
    val_end: int
    indent: str


def _scan_quoted(content: str, start: int, quote: str) -> int:
    "scan a quoted string starting at quote index and return index after closing quote"

    idx = start + 1
    length = len(content)
    while idx < length:
        ch = content[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == quote:
            return idx + 1
        idx += 1

    return length


def _skip_ws_and_comments(content: str, idx: int) -> int:
    "advance index past whitespace, // line comments, and /* */ block comments"

    length = len(content)
    while idx < length:
        ch = content[idx]
        if ch.isspace():
            idx += 1
            continue

        if content.startswith("//", idx):
            newline_idx = content.find("\n", idx + 2)
            idx = length if newline_idx == -1 else newline_idx + 1
            continue

        if content.startswith("/*", idx):
            end_idx = content.find("*/", idx + 2)
            idx = length if end_idx == -1 else end_idx + 2
            continue

        break

    return idx


def _scan_value_end(content: str, start: int) -> int:
    "find the exclusive end index of a JSONC value starting at start"

    length = len(content)
    if start >= length:
        return start

    first = content[start]
    if first in ('"', "'"):
        return _scan_quoted(content, start, first)

    if first in ("{", "["):
        depth = 0
        idx = start
        while idx < length:
            ch = content[idx]
            if ch in ('"', "'"):
                idx = _scan_quoted(content, idx, ch)
                continue
            if content.startswith("//", idx):
                newline_idx = content.find("\n", idx + 2)
                idx = length if newline_idx == -1 else newline_idx + 1
                continue
            if content.startswith("/*", idx):
                end_idx = content.find("*/", idx + 2)
                idx = length if end_idx == -1 else end_idx + 2
                continue
            if ch in ("{", "["):
                depth += 1
            elif ch in ("}", "]"):
                depth -= 1
                if depth == 0:
                    return idx + 1
            idx += 1
        return length

    idx = start
    while idx < length:
        ch = content[idx]
        if ch in (",", "}", "]") or ch.isspace():
            break
        if content.startswith("//", idx) or content.startswith("/*", idx):
            break
        idx += 1

    return idx


def _line_indent_at(content: str, pos: int) -> str:
    "return leading whitespace on the line containing pos"

    line_start = content.rfind("\n", 0, pos)
    start = 0 if line_start == -1 else line_start + 1
    end = start
    while end < len(content) and content[end] in (" ", "\t"):
        end += 1

    indent = content[start:end]
    return indent if indent else "  "


def _scan_top_level_object(
    content: str,
) -> tuple[list[_PropertySpan], bool, int | None]:
    "collect top-level property spans, trailing-comma flag, and closing brace index"

    idx = _skip_ws_and_comments(content, 0)
    if idx >= len(content) or content[idx] != "{":
        return [], False, None

    idx += 1
    properties: list[_PropertySpan] = []
    has_trailing_comma = False
    length = len(content)

    while idx < length:
        idx = _skip_ws_and_comments(content, idx)
        if idx >= length:
            break

        ch = content[idx]
        if ch == "}":
            return properties, has_trailing_comma, idx

        if ch == ",":
            has_trailing_comma = True
            idx += 1
            continue

        key_start = idx
        if ch == '"':
            key_end = _scan_quoted(content, idx, '"')
            raw_key = content[key_start:key_end]
            loaded_key = json.loads(raw_key)
            key = str(loaded_key)
            idx = key_end
        elif ch == "'":
            key_end = _scan_quoted(content, idx, "'")
            key = content[key_start + 1 : key_end - 1]
            idx = key_end
        else:
            while idx < length and _IDENT_CHAR_RE.match(content[idx]):
                idx += 1
            key = content[key_start:idx]
            if not key:
                break

        idx = _skip_ws_and_comments(content, idx)
        if idx >= length or content[idx] != ":":
            break

        idx = _skip_ws_and_comments(content, idx + 1)
        val_start = idx
        val_end = _scan_value_end(content, val_start)

        properties.append(
            _PropertySpan(
                key=key,
                val_start=val_start,
                val_end=val_end,
                indent=_line_indent_at(content, key_start),
            )
        )
        has_trailing_comma = False
        idx = val_end

    return properties, has_trailing_comma, None


def update_jsonc_top_level(content: str, updates: Mapping[str, object]) -> str:
    "update or append top-level JSONC properties while preserving comments and formatting"

    if not updates:
        return content

    parsed = json5.loads(content)
    if isinstance(parsed, dict) and all(
        k in parsed and parsed[k] == v for k, v in updates.items()
    ):
        return content

    properties, has_trailing_comma, root_close_idx = _scan_top_level_object(content)
    if root_close_idx is None:
        raise ValueError("JSONC content does not contain a valid top-level object")

    prop_by_key = {prop.key: prop for prop in properties}
    # store edits as (pos_start, sort_priority, pos_end, replacement)
    edits: list[tuple[int, int, int, str]] = []

    for key, new_val in updates.items():
        prop = prop_by_key.get(key)
        if prop is None:
            continue

        existing_raw = content[prop.val_start : prop.val_end]
        serialized = json.dumps(new_val)
        if existing_raw != serialized:
            edits.append((prop.val_start, 0, prop.val_end, serialized))

    missing_keys = [key for key in updates if key not in prop_by_key]
    if missing_keys:
        indent = properties[-1].indent if properties else "  "
        if properties and not has_trailing_comma:
            last_end = properties[-1].val_end
            edits.append((last_end, 1, last_end, ","))

        entries = ",\n".join(
            f"{indent}{json.dumps(key)}: {json.dumps(updates[key])}"
            for key in missing_keys
        )

        line_start = content.rfind("\n", 0, root_close_idx)
        if line_start != -1 and not content[line_start + 1 : root_close_idx].strip():
            insert_pos = line_start + 1
            insert_text = f"{entries}\n"
        else:
            insert_pos = root_close_idx
            insert_text = f"\n{entries}\n"

        edits.append((insert_pos, 2, insert_pos, insert_text))

    updated = content
    for start, _priority, end, replacement in sorted(
        edits, key=lambda item: (item[0], item[1]), reverse=True
    ):
        updated = updated[:start] + replacement + updated[end:]

    assert isinstance(json5.loads(updated), dict)
    return updated
