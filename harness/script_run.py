"""A committed script, run by the box with named keys from a declared env file (ADR-105).

ADR-104 put keys into the box's env files without any model seeing them; nothing could use
them except the project's own services. A probe of a paid API needs a script with a key, and
the owner does not want to run scripts by hand. So the box runs one, and the frame is the point:

* **only a script the box passed**: tracked at the project's HEAD and unchanged in the tree, so
  it came through the gates; its sha256 and the commit go into the record;
* **as the runner** (ADR-100): ``pantheon-run``, in its own copy of the tree, which never holds
  ``.env``; never as the owner, never as an agent;
* **only the named keys**: read from a target ``persona/secrets.toml`` declares, handed to the
  process through a file only the runner can read, removed before the script starts. A value is
  never put on a command line, where ``ps`` would show it to every user on the host;
* **the output masked**: each value, and its base64 and hex forms, is replaced by ``[NAME]``
  before anything is printed or kept; the record holds the names, the exit code and the sha256
  of the raw output, never a value;
* **a ceiling**: :data:`DAILY` runs a day per box and a timeout. Money is the script's and the
  task's: the box cannot see what an API charges.

The risk named: an agent writes the script, so a script can send a key where no mask looks (the
network, a file in an encoding not masked here). Reading the script before it runs (the gates,
``--review``) is what stands against that; the mask catches the honest mistake, not the attack.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets as tokens
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import box as boxes
from . import runner_user, secrets

DAILY = 10
TIMEOUT = 600
TAIL_LINES = 40
OUTPUT_LIMIT = 2_000_000
INTERPRETERS = {".py": ("python3",), ".sh": ("bash",)}
EVENT = "script.ran"


@dataclass(frozen=True, slots=True)
class Outcome:
    status: str
    """``ran`` (the script exited 0), ``failed`` (it ran and did not), or ``refused``."""
    reason: str
    exit_code: int | None = None
    script_sha256: str | None = None
    commit: str | None = None
    output: Path | None = None
    output_sha256: str | None = None
    tail: tuple[str, ...] = field(default_factory=tuple)


def run_script(
    box: boxes.Box,
    script: str,
    target: str,
    names: tuple[str, ...],
    args: tuple[str, ...] = (),
    *,
    note: str | None = None,
    timeout: int = TIMEOUT,
    when: datetime | None = None,
) -> Outcome:
    """Run ``script`` from the project as the runner, with ``names`` from ``target``."""
    moment = (when or datetime.now(UTC)).replace(microsecond=0)
    refusal = _refusal(box, script, target, names, moment)
    if isinstance(refusal, Outcome):
        return refusal
    runner, values, script_sha, commit = refusal
    copy = runner_user.prepare(runner, box.project)
    secret_file = runner.home / "secrets" / f"{tokens.token_hex(12)}.env"
    content = "".join(f"{name}='{value}'\n" for name, value in values.items())
    runner_user.as_runner(
        runner,
        ["sh", "-c", 'umask 077; mkdir -p -- "$1"; cat > "$2"', "sh", str(secret_file.parent),
         str(secret_file)],
        data=content.encode("utf-8"),
    )
    inner = [
        "timeout",
        "--kill-after=10",
        str(timeout),
        "sh",
        "-c",
        'set -a; . "$0"; rm -f -- "$0"; set +a; exec "$@"',
        str(secret_file),
        *INTERPRETERS.get(Path(script).suffix, ()),
        script,
        *args,
    ]
    try:
        done = subprocess.run(
            runner_user.command(runner, copy, inner),
            capture_output=True,
            check=False,
            timeout=timeout + 30,
            cwd="/",
        )
        code: int | None = done.returncode
        raw = (done.stdout + done.stderr)[:OUTPUT_LIMIT]
    except subprocess.TimeoutExpired as expired:
        code = None
        raw = ((expired.stdout or b"") + (expired.stderr or b""))[:OUTPUT_LIMIT]
    finally:
        runner_user.as_runner(runner, ["rm", "-f", "--", str(secret_file)], check=False)
    text = mask(raw.decode("utf-8", "replace"), values)
    raw_sha = hashlib.sha256(raw).hexdigest()
    logs = box.root / "tabularium" / "scripts"
    logs.mkdir(parents=True, exist_ok=True)
    output = logs / f"{moment:%Y%m%dT%H%M%SZ}-{_slug(script)}.log"
    output.write_text(text, encoding="utf-8")
    if code is None:
        status, reason = "failed", f"the script did not finish within {timeout} s and was stopped"
    elif code == 0:
        status, reason = "ran", "the script exited 0"
    else:
        status, reason = "failed", f"the script exited {code}"
    if code == 124:
        reason += " (the timeout's code: it was stopped at the limit)"
    outcome = Outcome(
        status,
        reason,
        code,
        script_sha,
        commit,
        output,
        raw_sha,
        tuple(text.splitlines()[-TAIL_LINES:]),
    )
    _append_event(box, outcome, script, target, names, args, note, moment)
    return outcome


def _refusal(
    box: boxes.Box, script: str, target: str, names: tuple[str, ...], moment: datetime
) -> Outcome | tuple[runner_user.Runner, dict[str, str], str, str]:
    runner = runner_user.read(box)
    if runner is None:
        return Outcome("refused", "the box declares no runner: a script with a key runs only as "
                       "the runner (persona/runner.toml, ADR-100)")
    relative = Path(script)
    if relative.is_absolute() or ".." in relative.parts or not script.strip():
        return Outcome("refused", f"{script!r} must be a path inside the project")
    if not (box.project / relative).is_file():
        return Outcome("refused", f"{script} is not a file in the project")
    tracked = _git(box.project, "ls-files", "--error-unmatch", "--", script)
    if tracked is None:
        return Outcome("refused", f"{script} is not committed: only a script the box passed runs")
    if _git(box.project, "status", "--porcelain", "--", script):
        return Outcome(
            "refused", f"{script} differs from the commit: only what the box passed runs"
        )
    commit = _git(box.project, "rev-parse", "HEAD") or ""
    script_sha = hashlib.sha256((box.project / relative).read_bytes()).hexdigest()
    if not names:
        return Outcome("refused", "name at least one key: --names KEY[,KEY]")
    try:
        _url, targets = secrets.read_config(box.root)
    except secrets.SecretError as error:
        return Outcome("refused", str(error))
    path = targets.get(target)
    if path is None:
        return Outcome("refused", f"target {target!r} is not declared in {secrets.CONFIG}")
    found = secrets.env_values(path, names)
    missing = [name for name in names if name not in found]
    if missing:
        return Outcome(
            "refused",
            f"{', '.join(missing)} not set in {target}: ask the owner with secret_ask",
        )
    bent = [name for name, value in found.items() if any(m in value for m in secrets.FORBIDDEN)]
    if bent:
        return Outcome("refused", f"{', '.join(bent)} cannot be handed over safely (quoting)")
    today = [
        event for event in _events(box, moment) if event.get("type") == EVENT
    ]
    if len(today) >= DAILY:
        return Outcome(
            "refused", f"{len(today)} script runs today already; the box allows {DAILY} a day"
        )
    return runner, found, script_sha, commit


def mask(text: str, values: dict[str, str]) -> str:
    """Replace each value, and its base64 and hex forms, with its name in brackets."""
    for name, value in sorted(values.items(), key=lambda item: -len(item[1])):
        if len(value) < 4:
            continue
        data = value.encode("utf-8")
        forms = {
            value,
            base64.b64encode(data).decode().rstrip("="),
            base64.urlsafe_b64encode(data).decode().rstrip("="),
            data.hex(),
        }
        for form in sorted(forms, key=len, reverse=True):
            text = re.sub(re.escape(form) + "=*", f"[{name}]", text, flags=re.IGNORECASE)
    return text


def _events(box: boxes.Box, moment: datetime) -> list[dict[str, object]]:
    path = box.root / "fasti" / f"{moment:%Y-%m-%d}.jsonl"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    found = []
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            found.append(event)
    return found


def _append_event(
    box: boxes.Box,
    outcome: Outcome,
    script: str,
    target: str,
    names: tuple[str, ...],
    args: tuple[str, ...],
    note: str | None,
    moment: datetime,
) -> None:
    ledger = box.root / "fasti"
    ledger.mkdir(parents=True, exist_ok=True)
    path = ledger / f"{moment:%Y-%m-%d}.jsonl"
    existing = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    event: dict[str, object] = {
        "id": f"e-{moment:%Y-%m-%d}-{len(existing) + 1}",
        "type": EVENT,
        "at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "task": None,
        "actor": "runner",
        "reason": f"{script}: {outcome.reason}" + (f"; {note}" if note else ""),
        "links": [str(outcome.output.relative_to(box.root))] if outcome.output else [],
        "data": {
            "script": script,
            "script_sha256": outcome.script_sha256,
            "commit": outcome.commit,
            "target": target,
            "names": list(names),
            "args": list(args),
            "exit_code": outcome.exit_code,
            "output_sha256": outcome.output_sha256,
        },
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def _git(project: Path, *args: str) -> str | None:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=False
    )
    return done.stdout.strip() if done.returncode == 0 else None


def _slug(script: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", script).strip("-")[:60] or "script"


def render(outcome: Outcome) -> list[str]:
    lines = [f"script {outcome.status}: {outcome.reason}"]
    if outcome.script_sha256:
        lines.append(f"  script sha256 {outcome.script_sha256[:16]} at {str(outcome.commit)[:12]}")
    if outcome.output is not None:
        lines.append(f"  output (masked) {outcome.output}, raw sha256 {outcome.output_sha256}")
    lines.extend(f"  | {line}" for line in outcome.tail)
    return lines


def as_json(outcome: Outcome) -> dict[str, object]:
    return {
        "status": outcome.status,
        "reason": outcome.reason,
        "exit_code": outcome.exit_code,
        "script_sha256": outcome.script_sha256,
        "commit": outcome.commit,
        "output": None if outcome.output is None else str(outcome.output),
        "output_sha256": outcome.output_sha256,
        "tail": list(outcome.tail),
    }
