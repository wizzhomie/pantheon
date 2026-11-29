"""Writing a file a reader may open at the same time as the writer replaces it.

A reader that opens a file while another process is still writing it sees the half that is
there: a JSON file that does not parse, a verdict with no ``ok`` yet. The desk's outbox is read
while the page writes it, and that race made the desk's run test flaky. The fix is one rule, kept
in one place: write beside the target, then rename over it.
``os.replace`` is atomic within a directory, so a reader sees either the old file or the new one,
never a torn one.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def write_text(path: Path, text: str, *, mode: int = 0o644) -> Path:
    """Replace ``path`` with ``text`` in one step, creating the directory if it is missing.

    The temporary file lives in the same directory because a rename cannot cross a filesystem
    boundary. It is flushed to the disk before the rename, so a crash leaves the old file
    intact instead of a new one full of holes. A failure removes the temporary file and raises:
    the caller learns that nothing was written, rather than finding a half-written record.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    tmp = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return path
