"""The workscreen: what it reads, what it refuses, and what it must never print.

The page is a reading instrument, so these tests are about honesty rather than layout: the
state is composed from the box, the token is the only way in, and the model key never reaches
an answer.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from harness import box as boxes
from harness import container, rails
from harness.ui import actions, agent, chat, server, state, voice


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    (project / "README.md").write_text("demo\n", encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project)


def test_overview_describes_a_fresh_box(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    data = state.overview(tmp_path / "castra", box.name)
    assert data["box"]["name"] == box.name
    assert data["frame"]["state"] == "empty"
    assert data["rails"]["declared"] is False
    assert data["campaigns"] == []
    assert data["tasks"] == []
    assert data["spend"] == {"live_cents": 0.0, "campaigns": 0}


def test_overview_never_prints_the_model_key(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    (box.root / "cella").mkdir(parents=True, exist_ok=True)
    secret = "sk-test-should-never-be-printed"
    (box.root / "cella" / ".env").write_text(f"DEEPSEEK_API_KEY={secret}\n", encoding="utf-8")
    rendered = json.dumps(state.overview(tmp_path / "castra", box.name))
    assert secret not in rendered


def fake_agent(
    monkeypatch: pytest.MonkeyPatch,
    text: str = "принято",
    tokens: dict[str, int] | None = None,
) -> None:
    def ask(box: boxes.Box, role: str, said: str, **_: Any) -> agent.Answer:
        assert role in chat.ROLES
        return agent.Answer(
            text=text,
            session="local-test",
            tokens={"input": 120, "output": 30} if tokens is None else tokens,
            seconds=2.5,
        )

    monkeypatch.setattr(agent, "ask", ask)


def test_chat_records_both_sides_and_the_price(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv("PANTHEON_MODEL_PRICE_IN", "1")
    monkeypatch.setenv("PANTHEON_MODEL_PRICE_OUT", "2")
    fake_agent(monkeypatch, "Следующий шаг — принять план.")
    answer = chat.send(box, "orchestrator", "Что дальше?")
    assert answer["model"] == "hermes"
    assert answer["session"] == "local-test"
    assert answer["cents"] == 0.018
    messages = chat.read(box, "orchestrator")
    assert [item["role"] for item in messages] == ["user", "assistant"]
    assert messages[1]["text"] == "Следующий шаг — принять план."
    assert messages[1]["session"] == "local-test"
    assert messages[1]["seconds"] == 2.5


def test_chat_names_no_price_without_declared_rates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.delenv("PANTHEON_MODEL_PRICE_IN", raising=False)
    monkeypatch.delenv("PANTHEON_MODEL_PRICE_OUT", raising=False)
    fake_agent(monkeypatch)
    answer = chat.send(box, "architect", "План?")
    assert answer["cents"] is None
    assert answer["tokens"] == {"prompt": 120, "completion": 30}


def test_the_agent_bridge_reads_the_last_result_event() -> None:
    stdout = "\n".join(
        [
            '{"type": "system", "subtype": "init"}',
            '{"type": "text", "text": "раз "}',
            '{"type": "text", "text": "два"}',
            '{"type": "result", "session_id": "local-1", "text": "раз два", '
            '"tokens": {"input": 10, "output": 2}, "duration_ms": 2500}',
            "session_id: local-1",
        ]
    )
    answer = agent.read(stdout)
    assert answer is not None
    assert answer.text == "раз два"
    assert answer.session == "local-1"
    assert answer.tokens == {"input": 10, "output": 2}
    assert answer.seconds == 2.5


def test_the_agent_bridge_says_nothing_when_the_turn_said_nothing() -> None:
    assert agent.read('{"type": "system", "subtype": "init"}') is None


def test_the_agent_bridge_refuses_a_box_without_a_running_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setattr(agent, "available", lambda item: False)
    with pytest.raises(boxes.HarnessError) as caught:
        agent.ask(box, "orchestrator", "привет")
    assert "is not running" in str(caught.value)


def test_chat_keeps_the_newest_messages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    box = make_box(tmp_path)
    fake_agent(monkeypatch, "ok")
    path = box.root / chat.CHAT_DIR / "architect.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    old = [
        {"at": "2026-01-01T00:00:00Z", "role": "user", "text": f"старое {index}"}
        for index in range(chat.MAX_MESSAGES + 20)
    ]
    path.write_text(json.dumps(old), encoding="utf-8")
    chat.send(box, "architect", "новое")
    messages = chat.read(box, "architect")
    assert len(messages) == chat.MAX_MESSAGES
    assert messages[-1]["text"] == "ok"


def test_chat_refuses_an_unknown_role(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(boxes.HarnessError):
        chat.read(box, "manager")


def test_cost_is_named_only_when_both_numbers_are_there() -> None:
    assert chat._cost(1_000, 500, 0.15, 0.60) == 0.045
    assert chat._cost(1_000, 500, None, 0.60) is None
    assert chat._cost(None, 500, 0.15, 0.60) is None


def test_token_is_stored_in_the_box_once(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    first = server.token_for(box)
    second = server.token_for(box)
    assert first == second
    assert len(first) >= 20
    path = box.root / server.TOKEN_FILE
    assert path.read_text(encoding="utf-8").strip() == first
    assert path.stat().st_mode & 0o777 == 0o600


class Screen:
    def __init__(self, tmp_path: Path) -> None:
        self.box = make_box(tmp_path)
        self.token = server.token_for(self.box)
        self.server = server.build(tmp_path / "castra", self.box.name, "127.0.0.1", 0, self.token)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def get(self, path: str, token: str | None = None) -> tuple[int, bytes]:
        headers = {} if token is None else {"X-Pantheon-Token": token}
        request = urllib.request.Request(self.base + path, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def post_raw(
        self, path: str, body: bytes, kind: str, token: str | None = None
    ) -> tuple[int, bytes]:
        headers = {"Content-Type": kind}
        if token is not None:
            headers["X-Pantheon-Token"] = token
        request = urllib.request.Request(
            self.base + path, data=body, headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def post(self, path: str, body: object, token: str | None = None) -> tuple[int, bytes]:
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["X-Pantheon-Token"] = token
        request = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


def test_server_asks_for_the_token(tmp_path: Path) -> None:
    screen = Screen(tmp_path)
    try:
        code, _ = screen.get("/api/state")
        assert code == 403
        code, body = screen.get("/api/state", screen.token)
        assert code == 200
        assert json.loads(body)["box"]["name"] == screen.box.name
        code, page = screen.get("/", screen.token)
        assert code == 200
        assert b"Pantheon" in page
        code, css = screen.get("/static/style.css")
        assert code == 200
        assert b"--panel" in css
        code, script = screen.get("/static/app.js")
        assert code == 200
        assert b"loadState" in script
        code, font = screen.get("/static/fonts/cinzel-600-latin.woff2")
        assert code == 200
        assert font[:4] == b"wOF2"
        code, _ = screen.get("/static/fonts/../app.js")
        assert code == 404
    finally:
        screen.close()


def test_server_refuses_an_unknown_box(tmp_path: Path) -> None:
    screen = Screen(tmp_path)
    try:
        code, body = screen.get("/api/state?box=nope", screen.token)
        assert code == 400
        assert "error" in json.loads(body)
    finally:
        screen.close()


def test_server_records_a_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_agent(monkeypatch, "План ещё не принят.")
    screen = Screen(tmp_path)
    try:
        code, body = screen.post(
            "/api/chat", {"role": "architect", "text": "Что с планом?"}, screen.token
        )
        assert code == 200
        answer = json.loads(body)
        assert answer["answer"] == "План ещё не принят."
        assert answer["model"] == "hermes"
        code, body = screen.get("/api/chat?role=architect", screen.token)
        assert code == 200
        messages = json.loads(body)["messages"]
        assert [item["role"] for item in messages] == ["user", "assistant"]
    finally:
        screen.close()


def test_server_refuses_a_chat_without_the_token(tmp_path: Path) -> None:
    screen = Screen(tmp_path)
    try:
        code, _ = screen.post("/api/chat", {"role": "architect", "text": "привет"})
        assert code == 403
    finally:
        screen.close()


def test_the_bridge_asks_the_agent_in_the_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    seen: dict[str, Any] = {}

    def fake_run(argv: list[str], **kwargs: Any) -> Any:
        seen["argv"] = argv
        line = json.dumps(
            {
                "type": "result",
                "session_id": "local-9",
                "text": "работает",
                "tokens": {"input": 7, "output": 1},
                "duration_ms": 1200,
            }
        )
        return subprocess.CompletedProcess(argv, 0, stdout=line + "\n", stderr="")

    monkeypatch.setattr(agent, "available", lambda item: True)
    monkeypatch.setattr(container, "docker_prefix", lambda: ("docker",))
    monkeypatch.setattr(subprocess, "run", fake_run)
    answer = agent.ask(box, "architect", "что дальше?")
    assert answer.text == "работает"
    assert answer.session == "local-9"
    argv = seen["argv"]
    assert argv[:3] == ["docker", "exec", "-u"]
    assert "pantheon-project-augustus-1" in argv
    joined = " ".join(argv)
    # The architect speaks from his own home: one Hermes home carries one SOUL.md, and in the
    # shared one he introduced himself as the orchestrator (ADR-066).
    assert "/opt/hermes/.venv/bin/hermes --profile aurelius chat -Q --format stream-json" in joined
    assert "-c pantheon-architect --create-if-missing -q что дальше?" in joined


def test_the_orchestrator_stays_the_boxs_own_agent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    seen: dict[str, Any] = {}

    def fake_run(argv: list[str], **kwargs: Any) -> Any:
        seen["argv"] = argv
        line = json.dumps({"type": "result", "session_id": "local-1", "text": "готово"})
        return subprocess.CompletedProcess(argv, 0, stdout=line + "\n", stderr="")

    monkeypatch.setattr(agent, "available", lambda item: True)
    monkeypatch.setattr(container, "docker_prefix", lambda: ("docker",))
    monkeypatch.setattr(subprocess, "run", fake_run)
    agent.ask(box, "orchestrator", "привет")
    joined = " ".join(seen["argv"])
    assert "--profile" not in joined
    assert "/opt/hermes/.venv/bin/hermes chat -Q" in joined


FRAME = """\
schema_version = 1

[brief]
why = "the harness must not let a task drift"
for = "the owner"
success = "every task names the milestone it serves"

[[goal]]
text = "a task that serves nothing is refused"

[[milestone]]
id = "M1"
title = "rails"
closes_when = "a task names a milestone and the gate checks it"
metric = "drift"

[[metric]]
name = "drift"
direction = "down"
threshold = "zero tasks outside the plan"

[[principle]]
text = "evidence over claims"
why = "a run that cannot be re-read is not evidence"
"""

CAMPAIGN = """\
schema_version = 1
id = "c-1"
goal = "the note exists and is checked"

[[step]]
id = "s1"
goal = "write the note"
kind = "docs"
paths = ["docs/**"]
expected = "a section in the docs"
[step.contract]
symptom = "the note is missing"
visible = "a section in docs"
boundaries = "docs/**"
missing = ""

[[step]]
id = "s2"
goal = "check the note"
kind = "docs"
paths = ["docs/**"]
expected = "the note is checked"
depends_on = ["s1"]
[step.contract]
symptom = "the note is unchecked"
visible = "the note is checked"
boundaries = "docs/**"
missing = ""

[[acceptance]]
id = "a1"
statement = "the docs carry the note"
step = "s1"
"""


def rails_project(box: boxes.Box) -> None:
    (box.project / ".pantheon").mkdir()
    (box.project / ".pantheon" / "rails.toml").write_text(FRAME, encoding="utf-8")


def plan_project(box: boxes.Box, text: str = CAMPAIGN, name: str = "c-1.toml") -> None:
    directory = box.project / ".pantheon" / "expeditiones"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text, encoding="utf-8")


def test_a_fresh_box_offers_no_act(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    data = state.overview(tmp_path / "castra", box.name)
    assert data["packages"] == []
    assert data["actions"] == []


def test_a_step_offers_a_run_button_only_when_what_it_waits_for_holds(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    plan_project(box)
    data = state.overview(tmp_path / "castra", box.name)
    steps = data["campaigns"][0]["steps"]
    assert steps[0]["run"]["allowed"] is True
    assert steps[1]["run"]["allowed"] is False
    assert "waits for s1" in steps[1]["run"]["why"]


def test_an_auto_campaign_offers_one_button_and_a_manual_one_does_not(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    plan_project(box)
    offered = [item["id"] for item in state.overview(tmp_path / "castra", box.name)["actions"]]
    assert offered == []
    auto = CAMPAIGN.replace(
        'goal = "the note exists and is checked"',
        'goal = "the note exists and is checked"\nmode = "auto"',
    )
    plan_project(box, auto)
    offered = [item["id"] for item in state.overview(tmp_path / "castra", box.name)["actions"]]
    assert offered == ["campaign.advance"]


def test_a_package_that_is_not_accepted_offers_its_own_button() -> None:
    payload = {
        "packages": [
            {"id": "s-1", "state": "never", "tasks": ["a", "b"]},
            {"id": "s-2", "state": "accepted", "tasks": []},
        ]
    }
    found = actions.buttons(payload)
    assert [item["id"] for item in found] == ["spec.accept"]
    assert found[0]["params"] == {"package": "s-1"}
    assert found[0]["label"] == "Accept s-1"


class ActScreen(Screen):
    """A screen whose box already has a project file in it: the acts need something to act on."""

    def wait(self, identifier: str, timeout: float = 20.0) -> dict[str, Any]:
        moment = 0.0
        while moment < timeout:
            code, body = self.get(f"/api/action?id={identifier}", self.token)
            assert code == 200
            job: dict[str, Any] = json.loads(body)["job"]
            if job["done"]:
                return job
            moment += 0.02
            time.sleep(0.02)
        raise AssertionError(f"the action {identifier} did not finish")


def test_the_owner_marks_the_plan_through_the_page(tmp_path: Path) -> None:
    screen = ActScreen(tmp_path)
    try:
        rails_project(screen.box)
        rails.propose(screen.box, by="architect", note="первый вариант")
        code, body = screen.get("/api/state", screen.token)
        assert code == 200
        offered = [item for item in json.loads(body)["actions"] if item["id"] == "plan.approve"]
        assert offered and offered[0]["enabled"] is True
        code, body = screen.post(
            "/api/action",
            {"action": "plan.approve", "params": {"note": "беру за основу"}},
            screen.token,
        )
        assert code == 202
        job = screen.wait(json.loads(body)["job"]["id"])
        assert job["error"] is None
        assert "План принят" in job["sentence"]
        code, body = screen.get("/api/state", screen.token)
        data = json.loads(body)
        assert data["rails"]["standing"]["state"] == "approved"
        assert data["actions"] == []
        records = list((screen.box.root / "tabularium" / "forma").glob("rails-approval-*.json"))
        assert records, "the mark is the same record the CLI writes"
    finally:
        screen.close()


def test_the_page_refuses_an_act_it_does_not_know(tmp_path: Path) -> None:
    screen = Screen(tmp_path)
    try:
        code, body = screen.post(
            "/api/action", {"action": "rm -rf", "params": {}}, screen.token
        )
        assert code == 400
        assert "no action" in json.loads(body)["error"]
        code, _ = screen.post("/api/action", {"action": "plan.approve", "params": {}})
        assert code == 403
    finally:
        screen.close()


def test_a_second_act_is_told_what_is_running(tmp_path: Path) -> None:
    screen = Screen(tmp_path)
    try:
        assert screen.server.lane.acquire(blocking=False)
        try:
            code, body = screen.post(
                "/api/action", {"action": "plan.approve", "params": {}}, screen.token
            )
        finally:
            screen.server.lane.release()
        assert code == 409
        assert "one act at a time" in json.loads(body)["error"]
    finally:
        screen.close()


def test_an_act_refused_by_its_gate_is_a_sentence_not_a_crash(tmp_path: Path) -> None:
    screen = ActScreen(tmp_path)
    try:
        code, body = screen.post(
            "/api/action",
            {"action": "campaign.advance", "params": {"campaign": "nope"}},
            screen.token,
        )
        assert code == 202
        job = screen.wait(json.loads(body)["job"]["id"])
        assert job["error"] and "no campaign" in job["error"]
        assert job["sentence"] is None
    finally:
        screen.close()


class Speech:
    """A stand-in for the machine's recogniser: one endpoint, one answer, one fixed body."""

    def __init__(self, status: int = 200, payload: dict[str, Any] | None = None) -> None:
        seen: dict[str, Any] = {}
        self.seen = seen

        class Stub(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers["Content-Length"])
                seen["path"] = self.path
                seen["type"] = self.headers["Content-Type"]
                seen["body"] = self.rfile.read(length)
                body = json.dumps(
                    payload
                    if payload is not None
                    else {"text": "привет", "audio_seconds": 1.5, "engine": "stub"}
                ).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/transcribe"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def wav(seconds: float = 0.5) -> bytes:
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buffer.getvalue()


def test_a_recording_becomes_text_through_the_recogniser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    speech = Speech()
    monkeypatch.setenv(voice.URL_ENV, speech.url)
    try:
        transcript = voice.transcribe(wav())
        assert transcript.text == "привет"
        assert transcript.seconds == 1.5
        assert transcript.engine == "stub"
        assert speech.seen["path"].startswith("/transcribe?language=ru")
        assert speech.seen["type"] == "audio/wav"
        assert speech.seen["body"][:4] == b"RIFF"
    finally:
        speech.close()


def test_a_refused_recording_is_the_recognisers_own_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    speech = Speech(status=400, payload={"error": "expected mono PCM16 WAV"})
    monkeypatch.setenv(voice.URL_ENV, speech.url)
    try:
        with pytest.raises(boxes.HarnessError) as caught:
            voice.transcribe(b"not a wav")
        assert "expected mono PCM16 WAV" in str(caught.value)
    finally:
        speech.close()


def test_a_missing_recogniser_is_unavailable_not_a_bad_recording(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(voice.URL_ENV, "http://127.0.0.1:9/transcribe")
    with pytest.raises(voice.Unavailable):
        voice.transcribe(wav())


def test_the_empty_recording_is_refused_before_the_upload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(voice.URL_ENV, "http://127.0.0.1:9/transcribe")
    with pytest.raises(boxes.HarnessError) as caught:
        voice.transcribe(b"")
    assert "empty" in str(caught.value)


def test_the_server_transcribes_a_recording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    speech = Speech()
    monkeypatch.setenv(voice.URL_ENV, speech.url)
    screen = Screen(tmp_path)
    try:
        audio = wav()
        code, body = screen.post_raw(
            "/api/transcribe", audio, "audio/wav", screen.token
        )
        assert code == 200
        answer = json.loads(body)
        assert answer["text"] == "привет"
        assert answer["engine"] == "stub"
        code, _ = screen.post_raw("/api/transcribe", audio, "audio/wav")
        assert code == 403
        code, body = screen.post_raw("/api/transcribe", b"", "audio/wav", screen.token)
        assert code == 400
        assert "empty" in json.loads(body)["error"]
    finally:
        screen.close()
        speech.close()


def test_the_server_says_so_when_the_recogniser_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(voice.URL_ENV, "http://127.0.0.1:9/transcribe")
    screen = Screen(tmp_path)
    try:
        code, body = screen.post_raw("/api/transcribe", wav(), "audio/wav", screen.token)
        assert code == 503
        assert "not answering" in json.loads(body)["error"]
    finally:
        screen.close()
