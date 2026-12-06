"""The window's door to the box's Claude agents: routing, streaming, a busy role, compaction."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

import pytest

from connectors.dsh_claude import bridge
from harness import agents


def _spec(role: str) -> agents.AgentSpec:
    return agents.AgentSpec(role=role, adapter="claude", home=Path("/nowhere") / role)


def _turn(text: str) -> agents.Turn:
    return agents.Turn(text=text, session_id="s-1", tokens={"input": 3, "output": 5})


def _events(raw: bytes) -> list[dict[str, object]]:
    """The data of every event in a stream, comments left out."""
    found = []
    for line in raw.decode("utf-8").splitlines():
        if line.startswith("data: "):
            found.append(json.loads(line[len("data: ") :]))
    return found


def _text(raw: bytes) -> str:
    return "".join(
        str(event["delta"]["text"])  # type: ignore[index]
        for event in _events(raw)
        if event.get("type") == "content_block_delta"
    )


def test_only_the_declared_roles_are_offered_and_routed() -> None:
    door = bridge.Bridge({"architect": _spec("architect")})
    data = door.catalog()["data"]
    assert isinstance(data, list)
    names = [entry["id"] for entry in data]
    assert names == ["claude-architect"]
    assert door.spec("claude-architect") is not None
    assert door.spec("claude-orchestrator") is None and door.spec("hermes-architect") is None


def test_the_answer_streams_piece_by_piece_and_ends_once() -> None:
    def asker(spec: agents.AgentSpec, text: str, on_text: Callable[[str], None]) -> agents.Turn:
        for piece in ("При", "вет"):
            on_text(piece)
        return _turn("Привет")

    out: list[bytes] = []
    door = bridge.Bridge({"orchestrator": _spec("orchestrator")}, asker=asker)
    bridge.stream_turn(door, _spec("orchestrator"), "claude-orchestrator", "hi", out.append)
    raw = b"".join(out)
    assert _text(raw) == "Привет"
    kinds = [event["type"] for event in _events(raw)]
    assert kinds[0] == "message_start" and kinds[-1] == "message_stop"
    assert kinds.count("message_stop") == 1


def test_a_turn_with_no_pieces_still_gives_its_text() -> None:
    door = bridge.Bridge({}, asker=lambda spec, text, on_text: _turn("whole"))
    out: list[bytes] = []
    bridge.stream_turn(door, _spec("architect"), "claude-architect", "hi", out.append)
    assert _text(b"".join(out)) == "whole"


def test_a_busy_role_says_so_instead_of_a_second_turn() -> None:
    def asker(spec: agents.AgentSpec, text: str, on_text: Callable[[str], None]) -> agents.Turn:
        raise agents.AgentBusy("architect: busy")

    out: list[bytes] = []
    bridge.stream_turn(
        bridge.Bridge({}, asker=asker), _spec("a"), "claude-architect", "x", out.append
    )
    raw = b"".join(out)
    assert _text(raw) == bridge.BUSY and _events(raw)[-1]["type"] == "message_stop"


def test_an_agent_error_is_an_error_event_not_an_answer() -> None:
    def asker(spec: agents.AgentSpec, text: str, on_text: Callable[[str], None]) -> agents.Turn:
        raise agents.AgentError("architect: the call did not go on the subscription")

    out: list[bytes] = []
    bridge.stream_turn(
        bridge.Bridge({}, asker=asker), _spec("a"), "claude-architect", "x", out.append
    )
    last = _events(b"".join(out))[-1]
    assert last["type"] == "error" and "subscription" in str(last["error"])


def test_a_silent_agent_keeps_the_stream_warm() -> None:
    release = threading.Event()

    def asker(spec: agents.AgentSpec, text: str, on_text: Callable[[str], None]) -> agents.Turn:
        release.wait(2)
        return _turn("late")

    out: list[bytes] = []

    def write(data: bytes) -> None:
        out.append(data)
        if data.startswith(b": keepalive"):
            release.set()

    door = bridge.Bridge({}, asker=asker)
    bridge.stream_turn(door, _spec("a"), "claude-architect", "x", write, beat=0.05)
    assert any(chunk.startswith(b": keepalive") for chunk in out)
    assert _text(b"".join(out)) == "late"


@pytest.fixture
def served() -> Iterator[tuple[str, list[str]]]:
    asked: list[str] = []

    def asker(spec: agents.AgentSpec, text: str, on_text: Callable[[str], None]) -> agents.Turn:
        asked.append(text)
        return _turn("answer")

    door = bridge.Bridge({"architect": _spec("architect")}, asker=asker)
    server = bridge.Connector(("127.0.0.1", 0), bridge.handler(door))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", asked
    finally:
        server.shutdown()
        server.server_close()


def _post(url: str, payload: Mapping[str, object]) -> tuple[int, bytes]:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"content-type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def test_the_window_gets_the_last_phrase_answered_and_a_compaction_costs_nothing(
    served: tuple[str, list[str]],
) -> None:
    base, asked = served
    messages = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": [{"type": "text", "text": "second"}]},
    ]
    status, raw = _post(
        base + "/anthropic/v1/messages", {"model": "claude-architect", "messages": messages}
    )
    assert status == 200 and _text(raw) == "answer" and asked == ["second"]
    compaction = [{"role": "user", "content": bridge.COMPACTION + " ... summarise"}]
    status, raw = _post(
        base + "/v1/messages", {"model": "claude-architect", "messages": compaction}
    )
    assert status == 200 and _text(raw) == bridge.COMPACTED and asked == ["second"]
    status, raw = _post(
        base + "/v1/messages", {"model": "claude-architect", "stream": False, "messages": messages}
    )
    assert status == 200 and json.loads(raw)["content"][0]["text"] == "answer"


def test_an_unknown_model_is_not_ours_and_nothing_goes_upstream(
    served: tuple[str, list[str]],
) -> None:
    base, asked = served
    payload = {"model": "deepseek-chat", "messages": [{"role": "user", "content": "x"}]}
    status, raw = _post(base + "/v1/messages", payload)
    assert status == 404 and "not answered here" in raw.decode() and asked == []
    with urllib.request.urlopen(base + "/v1/models", timeout=10) as response:
        names = [entry["id"] for entry in json.loads(response.read())["data"]]
    assert names == ["claude-architect"]
