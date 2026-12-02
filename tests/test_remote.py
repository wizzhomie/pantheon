"""The door a box may use: what it lets through, and what it refuses in one line."""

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


def test_status_goes_through(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    castra = box.root.parent
    assert remote.parse(["status", "probe"], castra) == ["status", "probe"]
    assert remote.parse(["status", "probe", "--json"], castra) == ["status", "probe", "--json"]


def test_a_role_step_with_a_text_brief_goes_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(remote, "_spent_today", lambda root: 0.0)
    run = remote.parse(
        ["role", "ask", "probe", "--role", "aurelius", "--task", "rag", "--text", "привет"],
        box.root.parent,
    )
    assert run == [
        "role",
        "ask",
        "probe",
        "--role",
        "aurelius",
        "--task",
        "rag",
        "--text",
        "привет",
    ]


def test_a_brief_inside_the_box_goes_through(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    brief = box.root / "brief.md"
    brief.write_text("бриф\n", encoding="utf-8")
    run = remote.parse(
        ["role", "ask", "probe", "--role", "aurelius", "--task", "rag", "--file", str(brief)],
        box.root.parent,
    )
    assert run[-2:] == ["--file", str(brief)]


def test_a_brief_is_named_the_way_the_box_sees_it(tmp_path: Path) -> None:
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


def test_the_owners_word_is_an_acceptance_and_says_how_it_came(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    run = remote.parse(
        ["spec", "probe", "rag", "--accept", "--note", "по слову в чате"], box.root.parent
    )
    assert run[:6] == ["spec", "probe", "rag", "--accept", "--by", "owner"]
    assert run[-2] == "--note"
    assert "по слову в чате" in run[-1]
    assert "through the box door" in run[-1]


def test_a_package_built_in_the_box_is_imported_from_where_it_is(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    package = box.root / "spec-build" / "rag"
    package.mkdir(parents=True)
    run = remote.parse(["spec", "probe", "--from", "/opt/data/spec-build/rag"], box.root.parent)
    assert run[:3] == ["spec", "probe", "--from"]
    assert run[3] == str(package)


def test_a_spec_flag_the_door_does_not_know_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(remote.Refused):
        remote.parse(["spec", "probe", "rag", "--drop"], box.root.parent)


def test_a_spec_package_can_be_read_without_accepting(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert remote.parse(["spec", "probe", "rag"], box.root.parent) == ["spec", "probe", "rag"]


def test_the_desk_is_readable_and_not_watchable(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert remote.parse(["desk", "probe", "--json"], box.root.parent) == [
        "desk",
        "probe",
        "--json",
    ]
    with pytest.raises(remote.Refused):
        remote.parse(["desk", "probe", "--watch"], box.root.parent)


def test_a_run_needs_a_contract_and_a_patch_in_the_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(remote, "_spent_today", lambda root: 0.0)
    contract = box.root / "mandata" / "t-1.toml"
    contract.parent.mkdir(parents=True, exist_ok=True)
    contract.write_text("x = 1\n", encoding="utf-8")
    patch = box.root / "attempt.diff"
    patch.write_text("--- a\n+++ b\n", encoding="utf-8")
    run = remote.parse(
        [
            "run",
            "probe",
            "--contract",
            str(contract),
            "--patch",
            str(patch),
        ],
        box.root.parent,
    )
    assert run == ["run", "probe", "--contract", str(contract), "--patch", str(patch)]


def test_a_verdict_can_be_asked_for_but_not_reviewed(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert remote.parse(["verify", "probe", "--since", "HEAD~1"], box.root.parent) == [
        "verify",
        "probe",
        "--since",
        "HEAD~1",
    ]
    with pytest.raises(remote.Refused):
        remote.parse(["verify", "probe", "--since", "--output=/tmp/x"], box.root.parent)
    with pytest.raises(remote.Refused):
        remote.parse(["verify", "probe", "--review"], box.root.parent)
    with pytest.raises(remote.Refused):
        remote.parse(["verify", "probe"], box.root.parent)


def test_a_dispatch_needs_a_task_that_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(remote, "_spent_today", lambda root: 0.0)
    with pytest.raises(remote.Refused, match="no task"):
        remote.parse(["dispatch", "probe", "--task", "t-1"], box.root.parent)
    mandata = box.root / "mandata"
    mandata.mkdir(parents=True, exist_ok=True)
    (mandata / "t-1.toml").write_text("x = 1\n", encoding="utf-8")
    assert remote.parse(["dispatch", "probe", "--task", "t-1"], box.root.parent) == [
        "dispatch",
        "probe",
        "--task",
        "t-1",
    ]
    with pytest.raises(remote.Refused):
        remote.parse(["dispatch", "probe", "--task", "t-1", "--review"], box.root.parent)


def test_a_relative_brief_is_read_from_the_box_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(remote, "_spent_today", lambda root: 0.0)
    brief = box.root / "cache" / "brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_text("бриф\n", encoding="utf-8")
    run = remote.parse(
        ["role", "ask", "probe", "--role", "aurelius", "--task", "rag", "--file", "cache/brief.md"],
        box.root.parent,
    )
    assert run[-2:] == ["--file", str(brief)]


def test_a_brief_outside_the_box_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    secret = tmp_path / "outside.md"
    secret.write_text("не твоё\n", encoding="utf-8")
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
                str(secret),
            ],
            box.root.parent,
        )


def test_anything_else_is_refused(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    castra = box.root.parent
    for words in (
        [],
        ["rm", "-rf", "/"],
        ["dispatch", "probe"],
        ["role", "ask", "probe", "--role", "owner", "--task", "x", "--text", "t"],
        ["role", "ask", "probe", "--role", "aurelius", "--text", "t"],
        ["role", "ask", "nope", "--role", "aurelius", "--task", "x", "--text", "t"],
        ["role", "ask", "probe", "--role", "aurelius", "--task", "../x", "--text", "t"],
        ["status", "probe", "--force"],
    ):
        with pytest.raises(remote.Refused):
            remote.parse(words, castra)


def test_a_spent_day_closes_the_door(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(remote, "_spent_today", lambda root: 60.0)
    monkeypatch.setattr(remote, "_cap", lambda: 50.0)
    with pytest.raises(remote.Refused, match="ceiling"):
        remote.parse(
            ["role", "ask", "probe", "--role", "aurelius", "--task", "rag", "--text", "t"],
            box.root.parent,
        )


def test_the_door_counts_only_this_boxes_roles(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    work = box.root / "cella" / "profiles" / "aurelius" / "work" / "rag"
    work.mkdir(parents=True)
    (work / "1.json").write_text('{"cost_cents": 2.5}', encoding="utf-8")
    assert remote._spent_today(box.root) == 2.5


def test_the_door_says_what_it_opens() -> None:
    assert "status" in remote._usage()
    assert "role ask" in remote._usage()
