"""The DSH window, answered by the box's Hermes: a connector, not a model.

DeepSeek Harness lets a provider's endpoint be a URL and its models be a catalog. That is the whole
door: this connector sits at that URL, answers two model names by running one of the box's own Hermes
sessions, and passes every other request through to the real provider untouched — so a window whose
other chats are ordinary models keeps working while two of them talk to the agent.

Why a connector and not a part of the box: the box has no idea what DSH is. The window speaks Anthropic
Messages; Hermes speaks a CLI and a session store; somebody has to translate, and that somebody belongs
to the surface. A Claude Code connector would translate a different protocol into the same box.

The connector holds no key, reads no credential, and never answers from a model of its own.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from harness import box as boxes
from harness import container, roles

MESSAGES = "/v1/messages"
"""The one path this connector answers itself; every other path is the provider's."""
ANTHROPIC_MESSAGES = "/v1/messages"
SSE = "text/event-stream"
CHUNK = 240
"""Characters per streamed delta: the window paints while the answer arrives, not at the end."""
TIMEOUT_SECONDS = 1800.0
"""One agent turn may read, run and verify; the ceiling is the window's patience, not a policy."""


@dataclass(frozen=True, slots=True)
class Target:
    """Where one model name lands: a Hermes profile (empty = the box's own home) and a session."""

    profile: str
    session: str


TARGETS: dict[str, Target] = {
    "hermes-orchestrator": Target(profile="", session="pantheon-orchestrator"),
    "hermes-architect": Target(profile=container.ARCHITECT_PROFILE, session="pantheon-architect"),
}
"""The model names the window offers. Everything else in the catalog is the provider's business."""


COMPACTION = "You are now acting as a compaction engine"
"""The window's summarisation prompt: plumbing under a chat, not a task for the agent."""
SUMMARY_MODEL = "deepseek-flash"
"""The real model that writes a summary: a compaction is not a chat turn for the box's agent."""


FORWARD_DROP = frozenset({"host", "accept-encoding"})
"""Headers never forwarded upstream.

``accept-encoding`` is the second half of a bug that cost two failed runs: the connector used to pass it
through, the provider answered gzip, and the reply came back with a body the window read as text — the
stream parser called it closed. Not asking for compression keeps the answer plain and the promise honest.
``host`` belongs to the provider, not to the window we are relaying for."""

REPLY_DROP = frozenset({"transfer-encoding", "connection", "content-encoding", "content-length"})
"""Headers never returned to the window.

The body we hand back is whatever upstream sent, byte for byte; a relayed ``content-length``,
``content-encoding`` or ``transfer-encoding`` would describe a body we are not sending, and the
relay closes the connection to mark the end instead of promising a length it does not know.
"""
HOP = frozenset({"content-length", "transfer-encoding", "connection", "content-encoding"})
"""Headers the relay decides for itself, so the head it writes is the head it keeps."""
CHUNK_BYTES = 65536
"""What is read from upstream at a time: the window paints while the answer is still arriving."""

def forward_headers(headers: dict[str, str]) -> dict[str, str]:
    """What goes upstream: everything except the two headers that break the relay."""
    return {key: value for key, value in headers.items() if key.lower() not in FORWARD_DROP}


def reply_headers(headers: dict[str, str]) -> dict[str, str]:
    """What goes back to the window: everything except headers that describe a different body."""
    return {key: value for key, value in headers.items() if key.lower() not in REPLY_DROP}


def target(model: object) -> Target | None:
    """The box session that answers this model, or ``None`` when it is not ours."""
    return TARGETS.get(model) if isinstance(model, str) else None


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


def message_body(model: str, text: str, usage: dict[str, int]) -> dict[str, object]:
    """One Anthropic message: the shape the window already knows how to read."""
    return {
        "id": "msg_" + os.urandom(6).hex(),
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {
            "input_tokens": int(usage.get("input", 0)),
            "output_tokens": int(usage.get("output", 0)),
        },
    }


def stream_events(model: str, text: str, usage: dict[str, int]) -> list[tuple[str, dict[str, object]]]:
    """The server-sent events of one answer, in the order the window expects them."""
    body = message_body(model, text, usage)
    events: list[tuple[str, dict[str, object]]] = [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    **body,
                    "content": [],
                    "stop_reason": None,
                    "usage": {
                        "input_tokens": int(usage.get("input", 0)),
                        "output_tokens": 0,
                    },
                },
            },
        ),
        (
            "content_block_start",
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        ),
    ]
    for at in range(0, len(text), CHUNK):
        events.append(
            (
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": text[at : at + CHUNK]},
                },
            )
        )
    events += [
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                "usage": {"output_tokens": body["usage"]["output_tokens"]},  # type: ignore[index]
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    return events


def render(events: Iterable[tuple[str, dict[str, object]]]) -> bytes:
    """The SSE wire form: one ``event:``/``data:`` pair per frame."""
    return "".join(
        f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n" for name, data in events
    ).encode("utf-8")


def argv(box: boxes.Box, place: Target, text: str) -> list[str]:
    """The one command that makes the box's agent answer: a real session, not a model."""
    command = [
        *container.docker_prefix(),
        "exec",
        "-u",
        str(os.getuid()),
        "-w",
        "/opt/data",
        f"{container.project_name(box)}-{container.SERVICE}-1",
        "/opt/hermes/.venv/bin/hermes",
    ]
    if place.profile:
        command += ["--profile", place.profile]
    command += [
        "chat",
        "-Q",
        "--format",
        "stream-json",
        "-c",
        place.session,
        "--create-if-missing",
        "-q",
        text,
    ]
    return command


@dataclass(frozen=True, slots=True)
class Answer:
    """What the agent said, and what it cost."""

    text: str
    usage: dict[str, int]


def ask(box: boxes.Box, place: Target, text: str, timeout: float = TIMEOUT_SECONDS) -> Answer:
    """Run one turn in the target session and read its last ``result`` event."""
    try:
        done = subprocess.run(
            argv(box, place, text), capture_output=True, text=True, check=False, timeout=timeout
        )
    except subprocess.TimeoutExpired as error:
        raise boxes.HarnessError(
            f"the agent did not answer in {timeout:.0f} seconds: the turn is still running in the box"
        ) from error
    except (OSError, subprocess.SubprocessError) as error:
        raise boxes.HarnessError(f"cannot reach the box's agent: {error}") from error
    text_out = roles.result_text(done.stdout)
    if text_out is None:
        detail = (done.stderr or "").strip().splitlines()[-1:] or ["no message"]
        raise boxes.HarnessError(f"the agent answered nothing: {detail[0][:300]}")
    return Answer(text=text_out, usage=roles.result_tokens(done.stdout))


@dataclass(frozen=True, slots=True)
class Relay:
    """An upstream answer, still arriving: the head goes to the window now, the bytes follow."""

    status: int
    headers: dict[str, str]
    body: Iterator[bytes]


def _chunks(response: object) -> Iterator[bytes]:
    """Read upstream as it arrives; closing the generator closes the upstream socket too."""
    try:
        while True:
            data = response.read(CHUNK_BYTES)  # type: ignore[attr-defined]
            if not data:
                return
            yield data
    finally:
        response.close()  # type: ignore[attr-defined]


class Bridge:
    """The protocol in front of the agent: what is ours, what goes upstream, what the window sees."""

    def __init__(
        self,
        box: boxes.Box,
        upstream: str,
        asker: Callable[[boxes.Box, Target, str], Answer] = ask,
        summary_model: str = SUMMARY_MODEL,
    ) -> None:
        self.box = box
        self.upstream = upstream.rstrip("/")
        self.asker = asker
        self.summary_model = summary_model

    def ours(self, payload: dict[str, object]) -> Target | None:
        return target(payload.get("model"))

    def is_compaction(self, payload: dict[str, object]) -> bool:
        """True when the window asks for a summary: the agent would do it as work, for minutes."""
        return COMPACTION in last_user_text(payload)

    def summarized(self, body: bytes, payload: dict[str, object]) -> bytes:
        """The same request with a real model: the summary is the provider's job, not the box's."""
        rewritten = dict(payload)
        rewritten["model"] = self.summary_model
        return json.dumps(rewritten, ensure_ascii=False).encode("utf-8")

    def answered(self, payload: dict[str, object], place: Target) -> tuple[str, Answer]:
        """Ask the agent; an unusable request is the window's error, not the agent's."""
        text = last_user_text(payload)
        if not text:
            raise ValueError("no user text to hand to the agent")
        return payload.get("model"), self.asker(self.box, place, text)  # type: ignore[return-value]

    def upstream_url(self, path: str) -> str:
        """The provider URL for a path the connector does not claim."""
        tail = path if path.startswith("/") else "/" + path
        return self.upstream + tail

    def pass_through(
        self, method: str, path: str, headers: dict[str, str], body: bytes
    ) -> Relay:
        """Forward as-is, streaming: the window gets the head now, not after the last byte.

        The window's own clock is five minutes on the wait for a response head (a transport
        timeout older than this connector). Reading the whole upstream answer first made every
        slow turn hit that clock and die as a transport failure, so the head is written the
        moment upstream answers and the bytes are relayed as they come.
        """
        clean = forward_headers(headers)
        request = urllib.request.Request(
            self.upstream_url(path), data=body if method != "GET" else None, headers=clean, method=method
        )
        try:
            response = urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)
        except urllib.error.HTTPError as error:
            return Relay(int(error.code), dict(error.headers.items()), iter([error.read()]))
        except (urllib.error.URLError, OSError) as error:
            payload = json.dumps(
                {"type": "error", "error": {"type": "api_error", "message": f"upstream: {error}"}}
            )
            return Relay(
                502, {"content-type": "application/json"}, iter([payload.encode("utf-8")])
            )
        return Relay(int(response.status), dict(response.headers.items()), _chunks(response))


def handler(bridge: Bridge) -> type[BaseHTTPRequestHandler]:
    """One request at a time per thread: read, decide, answer or forward."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 120
        """A body that stops arriving, or an idle connection, must not hold a thread forever."""

        def log_message(self, fmt: str, *args: object) -> None:
            sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

        def do_GET(self) -> None:
            self._handle(b"")

        def do_POST(self) -> None:
            length = int(self.headers.get("content-length") or 0)
            self._handle(self.rfile.read(length) if length else b"")

        def _handle(self, body: bytes) -> None:
            path = (self.path or "/").split("?")[0]
            # The window mounts the provider under a prefix (`/anthropic/v1/messages`), so the
            # claimed path is the suffix, not the whole path.
            if not path.rstrip("/").endswith(MESSAGES):
                self._relay(bridge.pass_through(self.command, self.path, dict(self.headers), body))
                return
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                self._json(400, {"type": "error", "error": {"message": "not json"}})
                return
            place = bridge.ours(payload)
            if place is None:
                self._relay(bridge.pass_through(self.command, self.path, dict(self.headers), body))
                return
            if bridge.is_compaction(payload):
                self._relay(
                    bridge.pass_through(
                        self.command,
                        self.path,
                        dict(self.headers),
                        bridge.summarized(body, payload),
                    )
                )
                return
            if payload.get("stream") is False:
                try:
                    model, answer = bridge.answered(payload, place)
                except ValueError as error:
                    self._json(400, {"type": "error", "error": {"message": str(error)}})
                    return
                except boxes.HarnessError as error:
                    self._json(502, {"type": "error", "error": {"message": f"the agent: {error}"}})
                    return
                self._json(200, message_body(str(model), answer.text, answer.usage))
                return
            # The agent may think for minutes; the window waits five for a head. Send the head
            # now, keep the stream warm with comments, then write the answer.
            self._begin(200, {"content-type": SSE, "cache-control": "no-cache"})
            stop = threading.Event()
            beat = threading.Thread(target=self._beat, args=(stop,), daemon=True)
            beat.start()
            try:
                model, answer = bridge.answered(payload, place)
            except ValueError as error:
                stop.set()
                beat.join()
                self._sse_error("invalid_request_error", str(error))
                return
            except boxes.HarnessError as error:
                stop.set()
                beat.join()
                self._sse_error("api_error", f"the agent: {error}")
                return
            stop.set()
            beat.join()
            self._write(render(stream_events(str(model), answer.text, answer.usage)))

        def _begin(self, status: int, headers: dict[str, str]) -> None:
            """Write the head at once: the body is not known yet, so the close marks the end."""
            self.send_response(status)
            for key, value in reply_headers(headers).items():
                if key.lower() in HOP:
                    continue
                self.send_header(key, value)
            self.send_header("connection", "close")
            self.end_headers()
            self.close_connection = True

        def _write(self, payload: bytes) -> None:
            try:
                self.wfile.write(payload)
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _relay(self, relay: Relay) -> None:
            self._begin(relay.status, relay.headers)
            try:
                for chunk in relay.body:
                    if chunk:
                        self.wfile.write(chunk)
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                close = getattr(relay.body, "close", None)
                if callable(close):
                    close()

        def _beat(self, stop: threading.Event) -> None:
            while not stop.wait(15):
                try:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                except OSError:
                    return

        def _sse_error(self, kind: str, message: str) -> None:
            data = {"type": "error", "error": {"type": kind, "message": message}}
            self._write(f"event: error\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())

        def _json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.send_header("connection", "close")
            self.end_headers()
            self.close_connection = True
            self._write(body)

    return Handler


class Connector(ThreadingHTTPServer):
    """A wider accept queue than the five socketserver keeps: retries arrive in bursts."""

    request_queue_size = 128


def serve(
    box: boxes.Box,
    host: str,
    port: int,
    upstream: str,
    summary_model: str = SUMMARY_MODEL,
) -> None:
    """Listen until killed: the window's model endpoint."""
    bridge = Bridge(box, upstream, summary_model=summary_model)
    server = Connector((host, port), handler(bridge))
    sys.stderr.write(
        f"dsh connector on {host}:{port} for {box.name}; models: {', '.join(sorted(TARGETS))}\n"
    )
    server.serve_forever()
