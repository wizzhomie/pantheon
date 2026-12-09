"""Secrets reach the box's env files without passing through any model (ADR-104).

The owner talks to the orchestrator in a chat, and everything said there is read by the model
and kept in its transcript. So a key never travels in the chat. The orchestrator asks for one
(``ask``): the box writes a one-time request and returns a link. The owner opens the link on the
tailnet, pastes the value into a form, and this module's small server writes it into the env
file the box declares, then forgets the request. The orchestrator sees names and dates, never a
value: ``listing`` reads only the names left of ``=``.

What keeps it closed:

- the env files a box may fill are declared in ``persona/secrets.toml`` (``[targets]``), a file
  the agents can read and cannot write; the path is resolved again when the value is stored, so
  a request names a target, never a path;
- the files belong to the owner's user, mode 600, under a home the agents cannot enter;
- the requests and the journal live in the owner's user's state (``~/.pantheon/secrets``), the
  journal holds names, targets and times only;
- a link works once, for :data:`TTL` seconds, and the server listens on the tailnet address only.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import secrets as tokens
import sys
import tempfile
import tomllib
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from . import box as boxes

CONFIG = Path("persona") / "secrets.toml"
STATE_ENV = "PANTHEON_SECRETS"
TTL = 15 * 60
NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
VALUE_LIMIT = 8192
FORBIDDEN = ("\n", "\r", "'", "\\", "\0")
"""A value is written as ``NAME='value'``, which both bash and systemd read literally; these
characters would end or bend that quoting, so a value carrying one is refused, not mangled."""


class SecretError(boxes.HarnessError):
    """The request or the value was refused; the message says why, never the value."""


def state_root() -> Path:
    return Path(os.environ.get(STATE_ENV) or Path.home() / ".pantheon" / "secrets")


def read_config(box_root: Path) -> tuple[str, dict[str, Path]]:
    """The link base and the declared targets; no file means the box takes no secrets."""
    path = box_root / CONFIG
    if not path.is_file():
        raise SecretError(f"the box declares no secrets ({CONFIG} is missing)")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise SecretError(f"{CONFIG} does not parse: {error}") from error
    if data.get("schema_version") != 1:
        raise SecretError(f"{CONFIG}: schema_version must be 1")
    url = data.get("url")
    raw = {**(data.get("targets") or {}), **(data.get("open") or {})}
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise SecretError(f"{CONFIG}: url must be the server's base address")
    if not isinstance(raw, dict) or not raw:
        raise SecretError(f"{CONFIG}: [targets] or [open] must name at least one env file")
    targets: dict[str, Path] = {}
    for name, value in raw.items():
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise SecretError(f"{CONFIG}: targets.{name} must be an absolute path")
        targets[str(name)] = Path(value)
    return url.rstrip("/"), targets


def opened(box_root: Path) -> set[str]:
    """The targets under ``[open]``: cheap keys the agents may read directly (ADR-105).

    A closed target's file belongs to the owner's user alone; an open one lives in a folder of
    the agents' readers group and is written group-readable. The owner decides which keys are
    cheap enough to be seen: a key an agent reads is in its transcript."""
    try:
        data = tomllib.loads((box_root / CONFIG).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return set()
    table = data.get("open")
    return {str(name) for name in table} if isinstance(table, dict) else set()


def ask(
    box: boxes.Box, target: str, name: str, purpose: str, *, now: datetime | None = None
) -> tuple[str, datetime]:
    """A one-time link for the owner to set ``name`` in ``target``; returns it and its expiry."""
    url, targets = read_config(box.root)
    if target not in targets:
        raise SecretError(
            f"target {target!r} is not declared; the box declares {', '.join(sorted(targets))}"
        )
    if not NAME.match(name):
        raise SecretError(f"{name!r} is not an env name: capitals, digits and _, up to 64")
    purpose = " ".join(purpose.split())
    if not purpose or len(purpose) > 300:
        raise SecretError("purpose must say in one line (up to 300 characters) what the key is for")
    moment = (now or datetime.now(UTC)).replace(microsecond=0)
    expires = moment + timedelta(seconds=TTL)
    token = tokens.token_urlsafe(24)
    requests = state_root() / "requests"
    requests.mkdir(parents=True, exist_ok=True, mode=0o700)
    record = {
        "box": box.name,
        "castra": str(box.root.parent),
        "target": target,
        "name": name,
        "purpose": purpose,
        "asked": moment.isoformat(),
        "expires": expires.isoformat(),
    }
    path = requests / f"{token}.json"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(record, handle)
    _journal({"event": "asked", **{k: record[k] for k in ("box", "target", "name", "asked")}})
    return f"{url}/s/{token}", expires


def pending(token: str, *, now: datetime | None = None) -> dict[str, str]:
    """The request behind a link, if it still stands; an old or used link is a refusal."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", token):
        raise SecretError("this link is not valid")
    path = state_root() / "requests" / f"{token}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SecretError("this link was used already, or never existed") from error
    if datetime.fromisoformat(record["expires"]) < (now or datetime.now(UTC)):
        path.unlink(missing_ok=True)
        raise SecretError("this link has expired: ask for a new one")
    return {str(k): str(v) for k, v in record.items()}


def store(token: str, value: str, *, now: datetime | None = None) -> dict[str, str]:
    """Write the value into the declared env file and spend the link; return the request."""
    record = pending(token, now=now)
    if not value or len(value) > VALUE_LIMIT:
        raise SecretError("the value is empty or too long")
    if any(mark in value for mark in FORBIDDEN):
        raise SecretError(
            "the value carries a newline, a quote or a backslash; such a value cannot be "
            "written to an env file safely"
        )
    box = boxes.find_box(Path(record["castra"]), record["box"], Path.cwd())
    _url, targets = read_config(box.root)
    target = targets.get(record["target"])
    if target is None:
        raise SecretError(f"target {record['target']!r} is no longer declared")
    mode = 0o640 if record["target"] in opened(box.root) else 0o600
    replaced = write_env(target, record["name"], value, mode=mode)
    (state_root() / "requests" / f"{token}.json").unlink(missing_ok=True)
    moment = (now or datetime.now(UTC)).replace(microsecond=0)
    _journal(
        {
            "event": "replaced" if replaced else "set",
            "box": record["box"],
            "target": record["target"],
            "name": record["name"],
            "at": moment.isoformat(),
        }
    )
    return record


def write_env(path: Path, name: str, value: str, *, mode: int = 0o600) -> bool:
    """Set ``name`` in the env file atomically (600, or 640 when open); True if it replaced."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    line = f"{name}='{value}'"
    pattern = re.compile(rf"^\s*(export\s+)?{re.escape(name)}\s*=")
    replaced = False
    kept: list[str] = []
    for existing in lines:
        if pattern.match(existing):
            if not replaced:
                kept.append(line)
            replaced = True
        else:
            kept.append(existing)
    if not replaced:
        kept.append(line)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".secret-")
    try:
        os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write("\n".join(kept) + "\n")
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return replaced


def listing(box: boxes.Box) -> list[str]:
    """Each target's names and when each was last set through a link; never a value."""
    _url, targets = read_config(box.root)
    history: dict[tuple[str, str], str] = {}
    for event in _events():
        if event.get("box") == box.name and event.get("event") in ("set", "replaced"):
            history[(str(event.get("target")), str(event.get("name")))] = str(event.get("at"))
    lines: list[str] = []
    public = opened(box.root)
    for target, path in sorted(targets.items()):
        names = env_names(path)
        kind = "open: you may read it" if target in public else "closed: you never see a value"
        lines.append(f"{target} ({path}, {kind}): {len(names)} name(s)")
        for name in names:
            when = history.get((target, name))
            lines.append(f"  {name}" + (f" — set by link {when}" if when else ""))
    return lines


def env_names(path: Path) -> list[str]:
    """The names an env file defines: the text left of ``=``, nothing right of it."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    found: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found


def env_values(path: Path, names: tuple[str, ...]) -> dict[str, str]:
    """The values of ``names`` in an env file, for the box's own use only (ADR-105).

    Never returned to a caller that prints: the script runner hands them to a process through a
    file only the runner reads. Quotes around a value are taken off; the last definition wins.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    found: dict[str, str] = {}
    for line in text.splitlines():
        match = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$", line)
        if not match or match.group(1) not in names:
            continue
        value = match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        found[match.group(1)] = value
    return found


MASKER = """\
import base64, re, sys
rules = []
for line in open(sys.argv[1], encoding="utf-8"):
    name, _, value = line.rstrip("\\n").partition("=")
    if len(value) >= 2 and value[0] == value[-1] == "'":
        value = value[1:-1]
    if len(value) < 4:
        continue
    data = value.encode()
    forms = {value, base64.b64encode(data).decode().rstrip("="),
             base64.urlsafe_b64encode(data).decode().rstrip("="), data.hex()}
    for form in sorted(forms, key=len, reverse=True):
        rules.append((re.compile(re.escape(form) + "=*", re.I), "[" + name + "]"))
for raw in sys.stdin.buffer:
    text = raw.decode("utf-8", "replace")
    for pattern, mark in rules:
        text = pattern.sub(mark, text)
    sys.stdout.write(text)
    sys.stdout.flush()
"""
"""A filter the runner runs after a check that holds keys (ADR-105): each value of the key file
named as its argument, and its base64 and hex forms, become ``[NAME]`` line by line."""


def _journal(event: dict[str, object]) -> None:
    root = state_root()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / "journal.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def _events() -> list[dict[str, object]]:
    try:
        text = (state_root() / "journal.jsonl").read_text(encoding="utf-8")
    except OSError:
        return []
    found = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            found.append(event)
    return found


PAGE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pantheon key</title>
<style>body{{font:16px system-ui,sans-serif;max-width:32rem;margin:2rem auto;padding:0 1rem}}
input,button{{font:inherit;width:100%;padding:.7rem;margin:.4rem 0;box-sizing:border-box}}
button{{cursor:pointer}}.muted{{color:#666}}</style></head><body>{body}</body></html>"""


def _form(record: dict[str, str]) -> str:
    return (
        f"<h1>{html.escape(record['name'])}</h1>"
        f"<p>{html.escape(record['purpose'])}</p>"
        f"<p class=muted>Box {html.escape(record['box'])}, file "
        f"{html.escape(record['target'])}. The link works once, until "
        f"{html.escape(record['expires'][11:16])} UTC. No agent sees the value.</p>"
        '<form method="post"><label for=v>Value</label>'
        '<input id=v name=value type=password autocomplete=off required autofocus>'
        "<button type=submit>Save the key</button></form>"
    )


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        token = self._token()
        if token is None:
            self._page("<p>Nothing here.</p>", 404)
            return
        try:
            record = pending(token)
        except SecretError as error:
            self._page(f"<p>{html.escape(str(error))}</p>", 410)
            return
        self._page(_form(record))

    def do_POST(self) -> None:
        token = self._token()
        length = int(self.headers.get("Content-Length") or 0)
        if token is None or length > VALUE_LIMIT * 4:
            self._page("<p>Nothing here.</p>", 404)
            return
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        value = (parse_qs(body).get("value") or [""])[0]
        try:
            record = store(token, value)
        except SecretError as error:
            self._page(f"<p>{html.escape(str(error))}</p>", 400)
            return
        self._page(
            f"<h1>Saved</h1><p>{html.escape(record['name'])} is in "
            f"{html.escape(record['target'])}. You can close this page.</p>"
        )

    def _token(self) -> str | None:
        match = re.fullmatch(r"/s/([A-Za-z0-9_-]{20,64})", self.path)
        return match.group(1) if match else None

    def _page(self, body: str, status: int = 200) -> None:
        data = PAGE.format(body=body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        """Silent: a request line carries the token, and a log is not where a token belongs."""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pantheon-secrets")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="the page the owner pastes a key into")
    serve.add_argument("--host", required=True)
    serve.add_argument("--port", type=int, default=8796)
    args = parser.parse_args(argv)
    if args.command == "serve":
        server = ThreadingHTTPServer((args.host, args.port), _Handler)
        print(f"secrets page on {args.host}:{args.port}", file=sys.stderr)
        server.serve_forever()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
