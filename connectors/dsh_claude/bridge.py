"""The DSH window, answered by the box's Claude agents (ADR-096, point 6).

A second door next to the Hermes one, on its own port and under its own model names. The window
speaks Anthropic Messages; the agents are ``claude -p`` sessions run by ``harness.agents``. This
connector translates, and does nothing else:

* two model names, ``claude-orchestrator`` and ``claude-architect``, each one persistent role the
  box declares in ``persona/agents.toml``; the person's last phrase goes to the role's own session
  (its memory is that session and its ``handoff.md``, not the window's history);
* the answer is streamed as it arrives, piece by piece, as the agent writes it;
* a role still answering the previous message says so at once instead of queueing a second turn;
* the window's own compaction request is answered without calling anyone: the agent keeps its
  context in its session, so there is nothing for the window to summarise;
* nothing is relayed upstream. There is no provider behind this door, so no key passes it either.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from harness import agents
from harness import box as boxes

MESSAGES = "/v1/messages"
MODELS = "/v1/models"
SSE = "text/event-stream"
MODEL_ROLES = {
    "claude-orchestrator": "orchestrator",
    "claude-architect": "architect",
}
"""The names the window offers, and the role in ``persona/agents.toml`` each one is."""
DISPLAY = {
    "claude-orchestrator": "Claude · Orchestrator",
    "claude-architect": "Claude · Architect",
}
BUSY = "Ещё отвечаю на предыдущее сообщение. Подожди ответа на него и напиши снова."
"""What a busy role says: the window must not stack a second turn on one session."""
COMPACTION = "You are now acting as a compaction engine"
"""The window's summarisation prompt (the same text the Hermes connector recognises)."""
COMPACTED = (
    "The conversation lives in the agent's own Claude session and its handoff.md; "
    "the window's history is not its memory, so there is nothing to summarise here."
)
BEAT_SECONDS = 15.0
"""A comment line this often while the agent thinks: the window gives up on a silent stream."""

Asker = Callable[[agents.AgentSpec, str, Callable[[str], None]], agents.Turn]


def _ask(spec: agents.AgentSpec, text: str, on_text: Callable[[str], None]) -> agents.Turn:
    return agents.ask(spec, text, on_text=on_text)


def last_user_text(payload: dict[str, object]) -> str:
    """The last thing the person said: the other turns are the window's context, not the agent's."""
    messages = payload.get("messages")
    if not isinstance(messages, list):
        return ""
    for message in reversed(messages):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            parts = [
                str(item.get("text", ""))
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            joined = "\n".join(part for part in parts if part.strip())
            if joined.strip():
                return joined.strip()
    return ""


def _id() -> str:
    return "msg_" + os.urandom(6).hex()


def message_body(model: str, text: str, tokens: dict[str, int]) -> dict[str, object]:
    """One whole Anthropic message, for a window that asked without a stream."""
    return {
        "id": _id(),
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {
            "input_tokens": int(tokens.get("input", 0)),
            "output_tokens": int(tokens.get("output", 0)),
        },
    }


def frame(name: str, data: Mapping[str, object]) -> bytes:
    """One server-sent event."""
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode()


def opening(model: str) -> bytes:
    start = {
        "type": "message_start",
        "message": {
            "id": _id(),
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 0, "output_tokens": 0},
        },
    }
    block = {
        "type": "content_block_start",
        "index": 0,
        "content_block": {"type": "text", "text": ""},
    }
    return frame("message_start", start) + frame("content_block_start", block)


def delta(text: str) -> bytes:
    data = {
        "type": "content_block_delta",
        "index": 0,
        "delta": {"type": "text_delta", "text": text},
    }
    return frame("content_block_delta", data)


def closing(tokens: dict[str, int]) -> bytes:
    end = {
        "type": "message_delta",
        "delta": {"stop_reason": "end_turn", "stop_sequence": None},
        "usage": {"output_tokens": int(tokens.get("output", 0))},
    }
    return (
        frame("content_block_stop", {"type": "content_block_stop", "index": 0})
        + frame("message_delta", end)
        + frame("message_stop", {"type": "message_stop"})
    )


def whole_stream(model: str, text: str) -> bytes:
    """A short answer the connector gives itself (busy, compaction), as one stream."""
    return opening(model) + delta(text) + closing({})


def error_frame(kind: str, message: str) -> bytes:
    return frame("error", {"type": "error", "error": {"type": kind, "message": message}})


@dataclass(frozen=True, slots=True)
class Bridge:
    """The roles the window may talk to, and how a turn is asked."""

    specs: dict[str, agents.AgentSpec]
    asker: Asker = _ask

    def spec(self, model: object) -> agents.AgentSpec | None:
        role = MODEL_ROLES.get(model) if isinstance(model, str) else None
        return self.specs.get(role) if role is not None else None

    def catalog(self) -> dict[str, object]:
        """Only the names this box can answer: a role it does not declare is not offered."""
        data = [
            {"type": "model", "id": name, "display_name": DISPLAY[name], "created_at": "2026-12-06"}
            for name, role in MODEL_ROLES.items()
            if role in self.specs
        ]
        return {"data": data, "has_more": False, "first_id": None, "last_id": None}


def stream_turn(
    bridge: Bridge,
    spec: agents.AgentSpec,
    model: str,
    text: str,
    write: Callable[[bytes], None],
    beat: float = BEAT_SECONDS,
) -> None:
    """Run one turn and write it as a stream: the head now, the pieces as they come.

    The agent runs in a thread and hands its pieces over a queue, so this thread alone writes
    to the socket and can send a keep-alive comment while the agent is silent.
    """
    pieces: queue.Queue[tuple[str, object]] = queue.Queue()

    def run() -> None:
        try:
            turn = bridge.asker(spec, text, lambda piece: pieces.put(("text", piece)))
        except agents.AgentBusy:
            pieces.put(("busy", None))
        except agents.AgentError as error:
            pieces.put(("error", str(error)))
        else:
            pieces.put(("done", turn))

    threading.Thread(target=run, daemon=True).start()
    write(opening(model))
    wrote = False
    while True:
        try:
            kind, value = pieces.get(timeout=beat)
        except queue.Empty:
            write(b": keepalive\n\n")
            continue
        if kind == "text":
            wrote = True
            write(delta(str(value)))
        elif kind == "busy":
            write(delta(BUSY) + closing({}))
            return
        elif kind == "error":
            write(error_frame("api_error", f"the agent: {value}"))
            return
        else:
            assert isinstance(value, agents.Turn)
            if not wrote and value.text:
                # A stream that carried no pieces still owes the window the answer.
                write(delta(value.text))
            write(closing(value.tokens))
            return


def handler(bridge: Bridge) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 120

        def log_message(self, fmt: str, *args: object) -> None:
            sys.stderr.write(f"{time.strftime('%H:%M:%S')} {fmt % args}\n")

        def do_GET(self) -> None:
            path = (self.path or "/").split("?")[0].rstrip("/")
            if path.endswith(MODELS):
                self._json(200, bridge.catalog())
            else:
                self._json(404, {"type": "error", "error": {"message": "not here"}})

        def do_POST(self) -> None:
            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length) if length else b""
            path = (self.path or "/").split("?")[0].rstrip("/")
            if not path.endswith(MESSAGES):
                self._json(404, {"type": "error", "error": {"message": "not here"}})
                return
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._json(400, {"type": "error", "error": {"message": "not json"}})
                return
            if not isinstance(payload, dict):
                self._json(400, {"type": "error", "error": {"message": "not an object"}})
                return
            model = payload.get("model")
            spec = bridge.spec(model)
            if spec is None:
                message = f"model {model!r} is not answered here (known: {sorted(MODEL_ROLES)})"
                error = {"type": "not_found_error", "message": message}
                self._json(404, {"type": "error", "error": error})
                return
            text = last_user_text(payload)
            if not text:
                self._json(400, {"type": "error", "error": {"message": "no user text"}})
                return
            name = str(model)
            streaming = payload.get("stream") is not False
            if COMPACTION in text:
                self._answer(streaming, name, COMPACTED)
                return
            if not streaming:
                try:
                    turn = bridge.asker(spec, text, lambda _piece: None)
                except agents.AgentBusy:
                    self._json(200, message_body(name, BUSY, {}))
                    return
                except agents.AgentError as error:
                    self._json(502, {"type": "error", "error": {"message": f"the agent: {error}"}})
                    return
                self._json(200, message_body(name, turn.text, turn.tokens))
                return
            self._begin()
            stream_turn(bridge, spec, name, text, self._write)

        def _answer(self, streaming: bool, model: str, text: str) -> None:
            if streaming:
                self._begin()
                self._write(whole_stream(model, text))
            else:
                self._json(200, message_body(model, text, {}))

        def _begin(self) -> None:
            self.send_response(200)
            self.send_header("content-type", SSE)
            self.send_header("cache-control", "no-cache")
            self.send_header("connection", "close")
            self.end_headers()
            self.close_connection = True

        def _write(self, data: bytes) -> None:
            try:
                self.wfile.write(data)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, status: int, payload: dict[str, object]) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.send_header("connection", "close")
            self.end_headers()
            self.close_connection = True
            self._write(data)

    return Handler


class Connector(ThreadingHTTPServer):
    request_queue_size = 128


def serve(box: boxes.Box, host: str, port: int) -> None:
    """Listen until killed. A box that declares no Claude role is refused at start, not later."""
    specs = {
        role: spec for role, spec in agents.read_specs(box).items() if spec.adapter == "claude"
    }
    if not specs:
        raise boxes.HarnessError(
            f'{box.name}: no role in {agents.AGENTS_FILE} has adapter = "claude"'
        )
    for role, spec in specs.items():
        if spec.box_root is not None and role in agents.SOULS:
            agents.instructions(spec.box_root, role)  # a wrong soul stops the start, loudly
    server = Connector((host, port), handler(Bridge(specs)))
    names: Iterable[str] = (name for name, role in MODEL_ROLES.items() if role in specs)
    listed = ", ".join(names)
    sys.stderr.write(f"dsh claude connector on {host}:{port} for {box.name}; models: {listed}\n")
    server.serve_forever()
