"""Writing a record a reader may open at the same time: one step, never a torn file."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from harness import atomic


def test_a_missing_directory_is_created_and_the_bytes_are_what_was_written(tmp_path: Path) -> None:
    target = tmp_path / "desk" / "outbox" / "t-1.json"
    assert not target.parent.is_dir()
    written = atomic.write_text(target, '{"ok": true}\n')
    assert written == target
    assert target.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert target.stat().st_mode & 0o777 == 0o644
    assert not [name for name in target.parent.iterdir() if name != target]


def test_the_temporary_file_does_not_survive_a_failed_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure leaves the old file in place and nothing half-written beside it."""
    target = tmp_path / "receipt.json"
    target.write_text('{"old": 1}\n', encoding="utf-8")

    def refuse(source: object, destination: object) -> None:
        raise OSError("the rename was refused")

    monkeypatch.setattr("os.replace", refuse)
    with pytest.raises(OSError, match="refused"):
        atomic.write_text(target, '{"new": 2}\n')
    assert target.read_text(encoding="utf-8") == '{"old": 1}\n'
    assert not [path for path in tmp_path.iterdir() if path.name.startswith(".receipt.json")]


def test_a_reader_never_sees_a_half_written_record(tmp_path: Path) -> None:
    """The race the desk's run verdict had: a reader parsing while a writer replaces.

    Ten thousand small writes and parses; a torn file would raise ``JSONDecodeError`` inside
    the reader and fail here, which is exactly what a waiting test used to hit.
    """
    target = tmp_path / "outbox" / "t-1.run.json"
    atomic.write_text(target, json.dumps({"ok": True}))
    failures: list[str] = []
    stop = threading.Event()

    def reader() -> None:
        while not stop.is_set():
            try:
                json.loads(target.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, FileNotFoundError) as error:
                failures.append(str(error))
                return

    thread = threading.Thread(target=reader)
    thread.start()
    try:
        for number in range(10_000):
            atomic.write_text(target, json.dumps({"ok": True, "number": number}))
    finally:
        stop.set()
        thread.join(timeout=30)
    assert failures == []
