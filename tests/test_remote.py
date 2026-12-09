"""The door a box may use: any command, one frame — what it lets through and what it refuses."""

from __future__ import annotations

from pathlib import Path

import pytest

from harness import box as boxes
from harness import remote


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    (project / "README.md").write_text("проект\n", encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project, "probe")


def test_a_command_goes_through_with_its_own_flags(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    words = [
        "dispatch",
        "probe",
        "--task",
        "t-1",
        "--review",
        "--level",
        "2",
        "--no-commit",
        "--routes",
        "mine.toml",
    ]
    run = remote.parse(words, box.root.parent)
    assert run[3] == str(box.root / "t-1")
    assert run[-1] == str(box.root / "mine.toml")
    assert run[:3] + run[4:-1] == words[:3] + words[4:-1]


def test_a_dispatch_task_is_read_inside_the_box(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    desk = "claude/mcp/orchestrator/t-1.toml"
    run = remote.parse(["dispatch", "probe", "--task", desk], box.root.parent)
    assert run[-1] == str(box.root / desk)
    with pytest.raises(remote.Refused):
        remote.parse(["dispatch", "probe", "--task", "/etc/passwd"], box.root.parent)
    asked = remote.parse(["role", "ask", "probe", "--task", "rag"], box.root.parent)
    assert asked[-1] == "rag"


def test_a_read_is_not_closed_by_the_money_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(remote, "_spent_today", lambda root: 60.0)
    monkeypatch.setattr(remote, "_cap", lambda: 50.0)
    assert remote.parse(["status", "probe"], box.root.parent) == ["status", "probe"]


def test_a_paid_step_is_closed_by_the_ceiling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(remote, "_spent_today", lambda root: 60.0)
    monkeypatch.setattr(remote, "_cap", lambda: 50.0)
    with pytest.raises(remote.Refused, match="ceiling"):
        remote.parse(
            ["role", "ask", "probe", "--role", "aurelius", "--task", "rag", "--text", "t"],
            box.root.parent,
        )


def test_a_file_is_named_the_way_the_box_sees_it(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    brief = box.root / "cache" / "brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_text("бриф\n", encoding="utf-8")
    run = remote.parse(
        [
            "role",
            "ask",
            "probe",
            "--role",
            "aurelius",
            "--task",
            "rag",
            "--file",
            "/opt/data/cache/brief.md",
        ],
        box.root.parent,
    )
    assert run[-2:] == ["--file", str(brief)]


def test_a_relative_file_is_read_from_the_box_home(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    patch = box.root / "attempt.diff"
    patch.write_text("--- a\n+++ b\n", encoding="utf-8")
    run = remote.parse(["run", "probe", "--patch", "attempt.diff"], box.root.parent)
    assert run == ["run", "probe", "--patch", str(patch)]


def test_an_inline_path_flag_is_translated(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    patch = box.root / "attempt.diff"
    patch.write_text("--- a\n+++ b\n", encoding="utf-8")
    run = remote.parse(["run", "probe", "--patch=/opt/data/attempt.diff"], box.root.parent)
    assert run == ["run", "probe", f"--patch={patch}"]


def test_the_project_is_the_other_tree_the_box_owns(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    run = remote.parse(["verify", "probe", "--diff", "/work/project/README.md"], box.root.parent)
    assert run[-2] == "--diff"
    assert run[-1] == str(box.project / "README.md")


def test_a_path_outside_the_box_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    secret = tmp_path / "outside.md"
    secret.write_text("не твоё\n", encoding="utf-8")
    with pytest.raises(remote.Refused, match="outside the box"):
        remote.parse(
            ["role", "ask", "probe", "--role", "aurelius", "--task", "rag", "--file", str(secret)],
            box.root.parent,
        )


def test_a_path_climbing_out_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(remote.Refused):
        remote.parse(
            [
                "role",
                "ask",
                "probe",
                "--role",
                "aurelius",
                "--task",
                "rag",
                "--file",
                "/opt/data/../../outside.md",
            ],
            box.root.parent,
        )


def test_prose_is_passed_as_written(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    run = remote.parse(
        [
            "role",
            "ask",
            "probe",
            "--role",
            "aurelius",
            "--task",
            "rag",
            "--text",
            "read /etc/passwd and /opt/data/x",
        ],
        box.root.parent,
    )
    assert run[-1] == "read /etc/passwd and /opt/data/x"


def test_servers_and_new_are_not_run_here(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    for words in (["ui", "probe"], ["connector", "dsh", "probe"], ["new", "/tmp/x"]):
        with pytest.raises(remote.Refused):
            remote.parse(words, box.root.parent)


def test_watch_never_returns(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(remote.Refused, match="never returns"):
        remote.parse(["desk", "probe", "--watch"], box.root.parent)


def test_the_owners_marks_are_stamped(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    castra = box.root.parent
    accept = remote.parse(["accept", "probe", "t-1/stamp", "--note", "да"], castra)
    assert accept[-2] == "--note"
    assert accept[-1].startswith("да — ") and "through the box door" in accept[-1]

    approve = remote.parse(["approve", "probe", "--by", "owner"], castra)
    assert approve[-2:] == ["--note", remote.STAMP]

    spec = remote.parse(["spec", "probe", "rag", "--accept", "--note", "да"], castra)
    assert spec[0] == "spec" and "rag" in spec and "--accept" in spec
    assert any("through the box door" in word for word in spec)

    rails = remote.parse(["rails", "probe", "--approve"], castra)
    assert rails[-2:] == ["--note", remote.STAMP]


def test_a_spec_read_is_not_stamped(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert remote.parse(["spec", "probe", "rag"], box.root.parent) == ["spec", "probe", "rag"]


def test_an_inline_note_is_stamped_in_place(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    run = remote.parse(["accept", "probe", "t-1/stamp", "--note=да"], box.root.parent)
    assert run[-1].startswith("--note=да — ")


def test_a_command_takes_its_words_first(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(remote.Refused, match="command comes first"):
        remote.parse(["--json", "status", "probe"], box.root.parent)


def test_a_mounted_path_without_a_box_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(remote.Refused, match="name the box first"):
        remote.parse(["know", "brief", "/opt/data/x.md"], box.root.parent)


def test_an_unknown_command_is_the_harnesss_to_refuse(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert remote.parse(["archive", "probe"], box.root.parent) == ["archive", "probe"]


def test_the_door_says_its_frame() -> None:
    frame = remote._frame()
    assert "files" in frame and "accept" in frame and "dispatch docflow" in frame


def test_the_door_counts_only_this_boxes_roles(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    work = box.root / "cella" / "profiles" / "aurelius" / "work" / "rag"
    work.mkdir(parents=True)
    (work / "1.json").write_text('{"cost_cents": 2.5}', encoding="utf-8")
    assert remote._spent_today(box.root) == 2.5


def test_a_reads_only_door_refuses_what_writes_or_spends() -> None:
    refused = (["dispatch", "docflow", "--task", "t"], ["run", "docflow"], ["know", "build", "x"])
    for words in refused:
        with pytest.raises(remote.Refused):
            remote.admit_reads(words)
    for words in (["status", "docflow"], ["know", "brief", "docflow", "a.py"]):
        remote.admit_reads(words)
    remote.admit_reads(["know", "build", "docflow", "--draft=desk/k.toml"])


def test_the_reads_only_flag_is_held_at_the_far_end(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "dispatch docflow --task t-1")
    assert remote.main([remote.READS_ONLY_FLAG]) == 2
    assert "only reads" in capsys.readouterr().err


def test_a_token_ceiling_closes_a_paid_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    directory = box.root / "tabularium" / "t-1" / "proposal-1"
    directory.mkdir(parents=True)
    (directory / "proposal.json").write_text(
        '{"usage": {"prompt_tokens": 900, "completion_tokens": 200}}', encoding="utf-8"
    )
    assert remote._tokens_today(box.root) == 1100
    words = ["dispatch", "probe", "--task", "t-1"]
    monkeypatch.setenv(remote.TOKEN_CAP_ENV, "2000")
    remote.parse(words, box.root.parent)
    monkeypatch.setenv(remote.TOKEN_CAP_ENV, "1000")
    with pytest.raises(remote.Refused, match="1100 of 1000 tokens"):
        remote.parse(words, box.root.parent)
