"""The box's socket: any MCP client meets the same frame as the door, and a desk inside the box."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from harness import box as boxes
from harness import mcp


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    (project / "README.md").write_text("project\n", encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project, "probe")


def call(socket: mcp.Socket, name: str, **arguments: object) -> dict[str, object]:
    answer = socket.handle(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
    )
    assert answer is not None
    result = answer["result"]
    assert isinstance(result, dict)
    return result


def text(result: dict[str, object]) -> str:
    content = result["content"]
    assert isinstance(content, list)
    return str(content[0]["text"])


def test_the_handshake_names_the_role_and_lists_the_tools(tmp_path: Path) -> None:
    socket = mcp.Socket(tmp_path, "orchestrator", reads_only=False)
    out = io.StringIO()
    lines = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26"},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "no/such"},
    ]
    mcp.serve(socket, io.StringIO("\n".join(json.dumps(x) for x in lines) + "\n"), out)
    answers = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [a["id"] for a in answers] == [1, 2, 3]
    assert answers[0]["result"]["protocolVersion"] == "2025-03-26"
    assert "orchestrator" in answers[0]["result"]["instructions"]
    names = {tool["name"] for tool in answers[1]["result"]["tools"]}
    assert names == {
        "pantheon",
        "read_rules",
        "desk_write",
        "desk_read",
        "desk_list",
        "desk_take",
        "secret_ask",
        "secret_list",
    }
    assert answers[2]["error"]["code"] == -32601


def test_a_reads_only_key_cannot_dispatch_through_the_socket(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    socket = mcp.Socket(box.root.parent, "architect", reads_only=True)
    result = call(socket, "pantheon", command="dispatch probe --task t-1")
    assert result["isError"] is True
    assert "only reads" in text(result)


def test_the_desk_is_inside_the_box_and_cannot_be_left(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    socket = mcp.Socket(box.root.parent, "orchestrator", reads_only=False)
    written = call(socket, "desk_write", box="probe", path="t-1.toml", content="id = 't-1'\n")
    assert text(written) == "written: claude/mcp/orchestrator/t-1.toml"
    assert (box.root / "claude" / "mcp" / "orchestrator" / "t-1.toml").is_file()
    assert text(call(socket, "desk_read", box="probe", path="t-1.toml")) == "id = 't-1'\n"
    assert "t-1.toml" in text(call(socket, "desk_list", box="probe"))
    escaped = call(socket, "desk_write", box="probe", path="../../../castrum.toml", content="x")
    assert escaped["isError"] is True
    assert "outside your desk" in text(escaped)


def test_the_rules_carry_the_last_handoff_in_the_role(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    socket = mcp.Socket(box.root.parent, "orchestrator", reads_only=False)
    assert "No guest in this role" in text(call(socket, "read_rules", box="probe"))
    call(socket, "desk_write", box="probe", path="handoff.md", content="open: task t-1\n")
    assert "open: task t-1" in text(call(socket, "read_rules", box="probe"))


@pytest.mark.parametrize("command", ["help", "pantheon help"])
def test_help_lists_the_frame_without_running_anything(tmp_path: Path, command: str) -> None:
    socket = mcp.Socket(tmp_path, "orchestrator", reads_only=False)
    result = call(socket, "pantheon", command=command)
    assert result["isError"] is False
    assert "dispatch" in text(result)


def test_a_file_from_the_drop_folder_reaches_the_desk_byte_for_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    drop = tmp_path / "drop"
    monkeypatch.setenv(mcp.DROP_ENV, str(drop))
    folder = drop / "probe" / "orchestrator"
    folder.mkdir(parents=True)
    data = b"diff --git a/x b/x\n\xd0\xb4\r\n"
    (folder / "pr.diff").write_bytes(data)
    (tmp_path / "secret").write_text("no", encoding="utf-8")
    socket = mcp.Socket(box.root.parent, "orchestrator", reads_only=False)
    taken = call(socket, "desk_take", box="probe", source="pr.diff", path="drafts/pr.diff")
    assert text(taken).startswith("taken: claude/mcp/orchestrator/drafts/pr.diff (23 bytes")
    desk = box.root / "claude" / "mcp" / "orchestrator"
    assert (desk / "drafts" / "pr.diff").read_bytes() == data
    escaped = call(socket, "desk_take", box="probe", source="../../../secret", path="s")
    assert escaped["isError"] is True
    assert "outside your drop folder" in text(escaped)
