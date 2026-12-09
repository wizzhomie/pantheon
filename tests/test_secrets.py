"""ADR-104: a key reaches a declared env file through a one-time link, never through a model."""

from __future__ import annotations

import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from harness import box as boxes
from harness import mcp, secrets


def make_box(tmp_path: Path) -> tuple[boxes.Box, Path]:
    project = tmp_path / "project"
    project.mkdir()
    box = boxes.new_box(tmp_path / "castra", project, "probe")
    env = tmp_path / "home" / ".env"
    env.parent.mkdir()
    env.write_text("# settings\nOLD_KEY='old'\nexport KEEP=1\n", encoding="utf-8")
    env.chmod(0o600)
    (box.root / "persona" / "secrets.toml").write_text(
        f'schema_version = 1\nurl = "http://box.tail:8796"\n[targets]\napp = "{env}"\n',
        encoding="utf-8",
    )
    return box, env


def call(socket: mcp.Socket, tool: str, **arguments: object) -> tuple[bool, str]:
    answer = socket.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }
    )
    assert answer is not None
    result = answer["result"]
    return bool(result["isError"]), str(result["content"][0]["text"])


def token_of(link: str) -> str:
    return link.rsplit("/s/", 1)[1]


def test_a_link_sets_the_key_once_and_the_agent_sees_only_names(tmp_path: Path) -> None:
    box, env = make_box(tmp_path)
    link, _expires = secrets.ask(box, "app", "PAY_KEY", "the payment provider's key")
    assert link.startswith("http://box.tail:8796/s/")

    secrets.store(token_of(link), "sk-live-123")

    text = env.read_text(encoding="utf-8")
    assert "PAY_KEY='sk-live-123'" in text and "OLD_KEY='old'" in text and "# settings" in text
    assert env.stat().st_mode & 0o777 == 0o600
    with pytest.raises(secrets.SecretError, match="used already"):
        secrets.store(token_of(link), "again")
    lines = "\n".join(secrets.listing(box))
    assert "PAY_KEY — set by link" in lines and "KEEP" in lines
    assert "sk-live" not in lines and "old'" not in lines
    journal = (tmp_path / "no-secrets" / "journal.jsonl").read_text(encoding="utf-8")
    assert "sk-live" not in journal


def test_a_key_set_again_replaces_the_old_line(tmp_path: Path) -> None:
    box, env = make_box(tmp_path)
    link, _ = secrets.ask(box, "app", "OLD_KEY", "rotate it")
    secrets.store(token_of(link), "new")
    text = env.read_text(encoding="utf-8")
    assert text.count("OLD_KEY=") == 1 and "OLD_KEY='new'" in text


def test_the_request_is_refused_when_it_does_not_fit(tmp_path: Path) -> None:
    box, _env = make_box(tmp_path)
    with pytest.raises(secrets.SecretError, match="not declared"):
        secrets.ask(box, "/etc/passwd", "X", "why")
    with pytest.raises(secrets.SecretError, match="not an env name"):
        secrets.ask(box, "app", "bad name", "why")
    with pytest.raises(secrets.SecretError, match="purpose"):
        secrets.ask(box, "app", "GOOD", "  ")
    link, _ = secrets.ask(box, "app", "GOOD", "why")
    with pytest.raises(secrets.SecretError, match="quote"):
        secrets.store(token_of(link), "it's")
    later = datetime.now(UTC) + timedelta(seconds=secrets.TTL + 60)
    with pytest.raises(secrets.SecretError, match="expired"):
        secrets.store(token_of(link), "fine", now=later)


def test_the_socket_asks_for_the_orchestrator_only(tmp_path: Path) -> None:
    box, _env = make_box(tmp_path)
    orchestrator = mcp.Socket(box.root.parent, "orchestrator", reads_only=False)
    failed, answer = call(
        orchestrator, "secret_ask", box="probe", target="app", name="PAY_KEY", purpose="pay"
    )
    assert not failed and "http://box.tail:8796/s/" in answer
    architect = mcp.Socket(box.root.parent, "architect", reads_only=True)
    failed, answer = call(
        architect, "secret_ask", box="probe", target="app", name="PAY_KEY", purpose="pay"
    )
    assert failed and "only reads" in answer
    failed, answer = call(architect, "secret_list", box="probe")
    assert not failed and "OLD_KEY" in answer and "old'" not in answer


def test_the_page_takes_the_value_and_says_nothing_of_it(tmp_path: Path) -> None:
    box, env = make_box(tmp_path)
    link, _ = secrets.ask(box, "app", "PAY_KEY", "the payment key")
    server = ThreadingHTTPServer(("127.0.0.1", 0), secrets._Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/s/{token_of(link)}"
        with urllib.request.urlopen(base) as response:
            page = response.read().decode()
            assert response.headers["Cache-Control"] == "no-store"
        assert "PAY_KEY" in page and "the payment key" in page
        body = urllib.parse.urlencode({"value": "sk-9"}).encode()
        with urllib.request.urlopen(base, data=body) as response:
            saved = response.read().decode()
        assert "Saved" in saved and "sk-9" not in saved
        assert "PAY_KEY='sk-9'" in env.read_text(encoding="utf-8")
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base)
    finally:
        server.shutdown()


def test_an_open_target_is_written_for_the_readers_and_says_so(tmp_path: Path) -> None:
    box, _env = make_box(tmp_path)
    cheap = tmp_path / "open" / "open.env"
    cheap.parent.mkdir()
    config = box.root / "persona" / "secrets.toml"
    config.write_text(
        config.read_text(encoding="utf-8") + f'[open]\ncheap = "{cheap}"\n', encoding="utf-8"
    )
    link, _ = secrets.ask(box, "cheap", "TEST_KEY", "a free test key")
    secrets.store(token_of(link), "free-123")
    assert cheap.stat().st_mode & 0o777 == 0o640
    lines = "\n".join(secrets.listing(box))
    assert "cheap (" in lines and "open: you may read it" in lines
    assert "closed: you never see a value" in lines
    link, _ = secrets.ask(box, "app", "PAY_KEY", "closed")
    secrets.store(token_of(link), "sk-1")
    assert _env.stat().st_mode & 0o777 == 0o600
