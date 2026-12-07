"""The workbench (ADR-100): a draft runs as the runner user, from the committed tree, on the
box's own word about how its project starts."""

from __future__ import annotations

import dataclasses
import subprocess
from pathlib import Path

import pytest

from harness import box as boxes
from harness import preview

CONFIG = """\
schema_version = 1
argv = ["python", "-m", "http.server", "{port}", "--bind", "{host}"]
host = "127.0.0.1"
port = 8790
pages = ["/", "/app"]

[env]
MODE = "demo on {port}"
"""


def make_box(tmp_path: Path, config: str | None = CONFIG) -> boxes.Box:
    project = tmp_path / "proj"
    project.mkdir()
    (project / "a.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(project), "init", "-q"], check=True)
    for args in (["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(
            ["git", "-C", str(project), "-c", "user.email=t@t", "-c", "user.name=t", *args],
            check=True,
        )
    box = boxes.new_box(tmp_path / "castra", project, "probe")
    if config is not None:
        (box.root / "persona").mkdir(exist_ok=True)
        (box.root / preview.CONFIG_FILE).write_text(config, encoding="utf-8")
    return box


def test_the_box_declares_how_its_project_starts(tmp_path: Path) -> None:
    config = preview.read_config(make_box(tmp_path))
    assert config.argv == ("python", "-m", "http.server", "8790", "--bind", "127.0.0.1")
    assert config.env == {"MODE": "demo on 8790"}
    assert config.url == "http://127.0.0.1:8790"
    assert config.pages == ("/", "/app")


def test_a_box_without_a_preview_says_so(tmp_path: Path) -> None:
    with pytest.raises(boxes.HarnessError, match="declares no preview"):
        preview.read_config(make_box(tmp_path, None))


@pytest.mark.parametrize(
    ("line", "message"),
    [('argv = "python"', "argv"), ("port = 80", "port"), ('pages = "/"', "pages")],
)
def test_a_wrong_declaration_is_refused(tmp_path: Path, line: str, message: str) -> None:
    key = line.split(" ")[0]
    text = "\n".join(
        row for row in CONFIG.splitlines() if not row.startswith(key + " ")
    ).replace("[env]", line + "\n\n[env]")
    with pytest.raises(boxes.HarnessError, match=message):
        preview.read_config(make_box(tmp_path, text))


def test_everything_runs_as_the_runner_and_the_unit_carries_the_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No call touches the copy as the owner: each one is sudo, to the runner or to systemd."""
    box = make_box(tmp_path)
    monkeypatch.setenv(preview.WORKSPACE_ENV, str(tmp_path / "run"))
    monkeypatch.setenv(preview.CHROMIUM_ENV, str(tmp_path / "no-browser"))
    calls: list[list[str]] = []
    real = subprocess.run

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if argv[:2] == ["git", "-C"]:
            return real(argv, **kwargs)  # type: ignore[call-overload,no-any-return]
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setattr(preview, "_ready", lambda url: True)
    draft = tmp_path / "draft.diff"
    draft.write_text("diff --git a/a.txt b/a.txt\n", encoding="utf-8")
    result = preview.start(box, draft)
    assert result.status == "running"
    assert result.pages == ("http://127.0.0.1:8790/", "http://127.0.0.1:8790/app")
    assert all(call[:2] == ["sudo", "-n"] for call in calls)
    as_runner = [call for call in calls if call[2:4] == ["-u", preview.RUNNER]]
    assert any("tar" in call for call in as_runner) and any("apply" in call for call in as_runner)
    started = next(call for call in calls if "systemd-run" in call)
    assert f"--uid={preview.RUNNER}" in started and "--property=MemoryMax=1G" in started
    assert "--setenv=MODE=demo on 8790" in started
    assert any("no screenshots" in note for note in result.notes)


def test_a_draft_that_does_not_apply_is_refused_and_nothing_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv(preview.WORKSPACE_ENV, str(tmp_path / "run"))
    real = subprocess.run
    started: list[list[str]] = []

    def fake(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if argv[:2] == ["git", "-C"]:
            return real(argv, **kwargs)  # type: ignore[call-overload,no-any-return]
        if "apply" in argv:
            return subprocess.CompletedProcess(argv, 1, b"", b"patch does not apply")
        if "systemd-run" in argv:
            started.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake)
    draft = tmp_path / "draft.diff"
    draft.write_text("x", encoding="utf-8")
    result = preview.start(box, draft)
    assert result.status == "refused" and not started
    assert any("does not apply" in note for note in result.notes)


def test_a_box_name_that_could_escape_the_unit_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    odd = dataclasses.replace(box, name="x;rm")
    with pytest.raises(boxes.HarnessError, match="plain box name"):
        preview.unit(odd)
