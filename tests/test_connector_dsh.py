"""The DSH connector: two model names answer from the box, everything else goes upstream."""

from __future__ import annotations

import email.message
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

# The dsh bridge is a personal surface and lives outside the public repository
# (connectors/README.md); a clone without it skips these tests instead of failing to import.
if TYPE_CHECKING:
    from connectors.dsh_hermes import bridge
else:
    bridge = pytest.importorskip(
        "connectors.dsh_hermes.bridge",
        reason="the dsh connector is not in the public repository",
    )
from harness import box as boxes
from harness import container


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    (project / "README.md").write_text("проект\n", encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project, "probe")


def test_a_project_with_its_own_connectors_does_not_stop_the_command(tmp_path: Path) -> None:
    """The box has no ``connectors``; a project that has one must not shadow the harness's.

    The connector is a package of the checkout, and importing it at the top of the command made
    every call in a DocFlow box die on the project's own ``connectors`` (CRM connectors, no
    ``dsh_hermes``). The command has to start for a role even when nothing is mounted but the
    harness, the doctrine and the project.
    """
    project = tmp_path / "project"
    (project / "connectors").mkdir(parents=True)
    (project / "connectors" / "__init__.py").write_text("", encoding="utf-8")
    root = Path(__file__).resolve().parent.parent
    done = subprocess.run(
        [sys.executable, "-m", "harness", "--help"],
        cwd=project,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(root)},
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "connectors.dsh_hermes" not in done.stderr
    assert "usage: pantheon" in done.stdout


def test_the_file_itself_is_a_way_in(tmp_path: Path) -> None:
    """A box mounts the harness read-only and a person types the file, with no path set up."""
    project = tmp_path / "project"
    (project / "connectors").mkdir(parents=True)
    (project / "connectors" / "__init__.py").write_text("", encoding="utf-8")
    root = Path(__file__).resolve().parent.parent
    done = subprocess.run(
        [sys.executable, str(root / "harness" / "cli.py"), "--help"],
        cwd=project,
        capture_output=True,
        text=True,
        env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "usage: pantheon" in done.stdout


def test_the_window_gets_two_names_and_everything_else_is_the_providers() -> None:
    assert bridge.target("hermes-orchestrator") == bridge.Target("", "pantheon-orchestrator")
    assert bridge.target("hermes-architect") == bridge.Target("aurelius", "pantheon-architect")
    assert bridge.target("deepseek-flash") is None
    assert bridge.target(None) is None


def test_only_the_last_thing_the_person_said_reaches_the_agent() -> None:
    payload: dict[str, object] = {
        "model": "hermes-architect",
        "messages": [
            {"role": "user", "content": "первое"},
            {"role": "assistant", "content": "ответ"},
            {"role": "user", "content": [{"type": "text", "text": "второе"}]},
        ],
    }
    assert bridge.last_user_text(payload) == "второе"
    assert bridge.last_user_text({"messages": [{"role": "assistant", "content": "x"}]}) == ""


def test_the_answer_has_the_shape_the_window_reads() -> None:
    body = bridge.message_body("hermes-architect", "готово", {"input": 10, "output": 2})
    assert body["type"] == "message" and body["role"] == "assistant"
    assert body["content"] == [{"type": "text", "text": "готово"}]
    assert body["usage"] == {"input_tokens": 10, "output_tokens": 2}


def test_the_stream_opens_with_a_message_and_closes_with_a_stop() -> None:
    events = bridge.stream_events(
        "hermes-architect", "я" * (bridge.CHUNK + 10), {"input": 5, "output": 3}
    )
    names = [name for name, _ in events]
    assert names[0] == "message_start"
    assert names[1] == "content_block_start"
    assert names[-2] == "message_delta" and names[-1] == "message_stop"
    deltas = [data for name, data in events if name == "content_block_delta"]
    assert len(deltas) == 2
    def delta_text(data: dict[str, object]) -> str:
        delta = data.get("delta")
        assert isinstance(delta, dict)
        return str(delta.get("text", ""))

    assert "".join(delta_text(item) for item in deltas) == "я" * (bridge.CHUNK + 10)
    wire = bridge.render(events)
    assert wire.startswith(b"event: message_start\ndata: {")
    assert b"event: message_stop" in wire


def test_the_command_is_a_real_session_in_the_role_profile(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    joined = " ".join(bridge.argv(box, bridge.Target("aurelius", "pantheon-architect"), "привет"))
    assert "/opt/hermes/.venv/bin/hermes --profile aurelius chat -Q --format stream-json" in joined
    assert "-c pantheon-architect --create-if-missing -q привет" in joined
    ours = " ".join(bridge.argv(box, bridge.Target("", "pantheon-orchestrator"), "привет"))
    assert "--profile" not in ours
    assert "-c pantheon-orchestrator --create-if-missing -q привет" in ours


def test_our_model_is_answered_by_the_agent_not_by_a_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    seen: dict[str, object] = {}

    def fake_asker(item: boxes.Box, place: bridge.Target, text: str) -> bridge.Answer:
        seen["place"] = place
        seen["text"] = text
        return bridge.Answer(text="Аврелий: план в порядке", usage={"input": 7, "output": 3})

    connector = bridge.Bridge(box, "https://example.invalid/anthropic", asker=fake_asker)
    payload: dict[str, object] = {
        "model": "hermes-architect",
        "messages": [{"role": "user", "content": "как дела?"}],
    }
    place = connector.ours(payload)
    assert place == bridge.Target("aurelius", "pantheon-architect")
    model, answer = connector.answered(payload, place)
    assert model == "hermes-architect"
    assert answer.text.startswith("Аврелий")
    assert seen["text"] == "как дела?"


def test_a_model_that_is_not_ours_goes_upstream(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    connector = bridge.Bridge(box, "https://api.deepseek.com/anthropic")
    assert connector.ours({"model": "deepseek-flash"}) is None
    assert connector.upstream_url("/v1/messages") == "https://api.deepseek.com/anthropic/v1/messages"


def test_an_empty_request_is_a_window_error_not_an_agent_failure(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    connector = bridge.Bridge(
        box, "https://example.invalid", asker=lambda *args: bridge.Answer("", {})
    )
    with pytest.raises(ValueError):
        connector.answered({"model": "hermes-orchestrator", "messages": []}, bridge.Target("", "x"))


def test_the_connector_names_the_box_it_serves(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    joined = " ".join(bridge.argv(box, bridge.Target("", "s"), "x"))
    assert f"{container.project_name(box)}-{container.SERVICE}-1" in joined


def test_the_catalog_names_are_the_ones_the_window_will_show() -> None:
    assert set(bridge.TARGETS) == {"hermes-orchestrator", "hermes-architect"}
    assert json.dumps(sorted(bridge.TARGETS)) .startswith('["hermes-architect"')


def test_the_relay_never_asks_for_gzip_and_never_relabels_a_body() -> None:
    # Two real failures, now two rules: the first cost a 404, the second a closed stream.
    forward = bridge.forward_headers(
        {"accept-encoding": "gzip", "Host": "127.0.0.1:8788", "authorization": "Bearer k"}
    )
    assert forward == {"authorization": "Bearer k"}
    reply = bridge.reply_headers(
        {
            "content-encoding": "gzip",
            "connection": "keep-alive",
            "content-type": "text/event-stream",
        }
    )
    assert reply == {"content-type": "text/event-stream"}


def test_a_path_with_the_windows_prefix_is_still_ours() -> None:
    # The window mounts the provider under `/anthropic`; the connector claims the suffix, since both
    # `baseURL = http://127.0.0.1:8788` and `.../anthropic` must reach the agent, not the provider.
    for path in ("/v1/messages", "/anthropic/v1/messages", "/v1/messages/"):
        assert path.rstrip("/").endswith(bridge.MESSAGES), path


class FakeUpstream:
    """An upstream answer that is still arriving: the read happens only when someone reads."""

    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks
        self.status = 200
        self.headers = {"content-type": bridge.SSE, "connection": "keep-alive"}
        self.reads = 0
        self.closed = False

    def read(self, size: int = -1) -> bytes:
        self.reads += 1
        if not self.chunks:
            return b""
        return self.chunks.pop(0)

    def close(self) -> None:
        self.closed = True


def test_the_head_goes_out_before_the_body_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The window's clock is five minutes on the head, not on the answer (2026-12-02)."""
    box = make_box(tmp_path)
    connector = bridge.Bridge(box, "https://example.invalid")
    upstream = FakeUpstream([b"event: message_start\n\n", b"event: message_stop\n\n"])
    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: upstream)
    relay = connector.pass_through("POST", "/v1/messages", {"authorization": "Bearer k"}, b"{}")
    assert upstream.reads == 0
    assert relay.status == 200
    assert list(relay.body) == [b"event: message_start\n\n", b"event: message_stop\n\n"]
    assert upstream.closed


def test_an_upstream_error_is_an_answer_not_a_dead_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    connector = bridge.Bridge(box, "https://example.invalid")

    def refuse(*args: object, **kwargs: object) -> None:
        headers = email.message.Message()
        headers["content-type"] = "application/json"
        raise urllib.error.HTTPError(
            "https://example.invalid/v1/messages",
            429,
            "too many",
            headers,
            io.BytesIO(b'{"error":"slow down"}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    relay = connector.pass_through("POST", "/v1/messages", {}, b"{}")
    assert relay.status == 429
    assert b"slow down" in b"".join(relay.body)


def test_the_relay_never_relabels_a_body_it_did_not_write() -> None:
    # A length or an encoding that came from upstream would describe a body the relay is
    # streaming byte for byte; the close marks the end instead.
    headers = bridge.reply_headers(
        {
            "content-length": "999",
            "content-encoding": "gzip",
            "transfer-encoding": "chunked",
            "connection": "keep-alive",
            "content-type": bridge.SSE,
        }
    )
    assert headers == {"content-type": bridge.SSE}


def test_a_compaction_prompt_is_not_a_task_for_the_agent(tmp_path: Path) -> None:
    """The window's summary request used to run the box agent for half an hour: it is plumbing."""
    box = make_box(tmp_path)
    connector = bridge.Bridge(box, "https://example.invalid")
    payload: dict[str, object] = {
        "model": "hermes-orchestrator",
        "messages": [
            {"role": "user", "content": bridge.COMPACTION + "\n\n<compacted-summary>…"},
        ],
    }
    assert connector.is_compaction(payload)
    rewritten = json.loads(connector.summarized(b'{"model": "hermes-orchestrator"}', payload))
    assert rewritten["model"] == "deepseek-flash"
    assert rewritten["messages"] == payload["messages"]


def test_an_ordinary_turn_is_still_the_agents(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    connector = bridge.Bridge(box, "https://example.invalid")
    payload: dict[str, object] = {
        "model": "hermes-orchestrator",
        "messages": [{"role": "user", "content": "почини F1 в RAG"}],
    }
    assert not connector.is_compaction(payload)
