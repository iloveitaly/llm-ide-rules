"test helpers for building in-memory repository zip archives"

import io
import zipfile
from collections.abc import Mapping


def make_repo_zip(
    files: Mapping[str, str],
    prefix: str = "llm-ide-rules-HEAD",
) -> bytes:
    "build an in-memory GitHub-style repository zip archive"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for rel_path, content in files.items():
            archive.writestr(f"{prefix}/{rel_path}", content.encode("utf-8"))

    return buf.getvalue()
