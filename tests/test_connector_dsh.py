"""The DSH connector: two model names answer from the box, everything else goes upstream."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from connectors.dsh_hermes import bridge
from harness import box as boxes
from harness import container


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    (project / "README.md").write_text("проект\n", encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project, "probe")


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
