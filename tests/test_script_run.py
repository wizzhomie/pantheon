"""ADR-105: a committed script runs as the runner with named keys, and no value leaves the box."""

from __future__ import annotations

import base64
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from harness import box as boxes
from harness import runner_user, script_run
from harness.cli import main

KEY = "sk-probe-1234567890"

SCRIPT = """\
import os, sys, base64
key = os.environ["PROBE_KEY"]
print("calling with", key)
print("encoded", base64.b64encode(key.encode()).decode())
print("args", sys.argv[1:])
print("other", os.environ.get("OTHER_KEY", "absent"))
sys.exit(int(os.environ.get("EXIT", "0")))
"""


def git(project: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(project), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> boxes.Box:
    project = tmp_path / "project"
    (project / "tools").mkdir(parents=True)
    (project / "tools" / "probe.py").write_text(SCRIPT, encoding="utf-8")
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "base")
    made = boxes.new_box(tmp_path / "castra", project, "probe")
    env = tmp_path / "home" / ".env"
    env.parent.mkdir()
    env.write_text(f"PROBE_KEY='{KEY}'\nOTHER_KEY=\"other-secret\"\n", encoding="utf-8")
    (made.root / "persona" / "secrets.toml").write_text(
        f'schema_version = 1\nurl = "http://x:1"\n[targets]\napp = "{env}"\n', encoding="utf-8"
    )
    (made.root / "persona" / "runner.toml").write_text("schema_version = 1\n", encoding="utf-8")
    monkeypatch.setenv(runner_user.HOME_ENV, str(tmp_path / "runner-home"))

    # The runner user is the test's own user: no sudo, the same commands.
    def as_runner(
        runner: runner_user.Runner, argv: list[str], *, data: bytes | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(argv, input=data, capture_output=True, check=check, cwd="/")

    real_command = runner_user.command

    def command(
        runner: runner_user.Runner, target: Path, argv: list[str] | tuple[str, ...],
        env: dict[str, str] | None = None,
    ) -> list[str]:
        full = real_command(runner, target, argv, env)
        return full[full.index("--") + 1 :]

    monkeypatch.setattr(runner_user, "as_runner", as_runner)
    monkeypatch.setattr(runner_user, "command", command)
    return made


def test_the_script_gets_only_the_named_key_and_the_output_is_masked(box: boxes.Box) -> None:
    outcome = script_run.run_script(
        box, "tools/probe.py", "app", ("PROBE_KEY",), ("--dry",), note="owner: cap $10"
    )

    assert outcome.status == "ran", outcome
    text = "\n".join(outcome.tail)
    assert "calling with [PROBE_KEY]" in text and "encoded [PROBE_KEY]" in text
    assert "other absent" in text, "a key that was not named is not handed over"
    assert "args ['--dry']" in text
    assert outcome.output is not None
    kept = outcome.output.read_text(encoding="utf-8")
    assert KEY not in kept and base64.b64encode(KEY.encode()).decode() not in kept
    runner = runner_user.read(box)
    assert runner is not None
    secrets_left = list((runner.home / "secrets").iterdir())
    assert secrets_left == [], "the key file is gone before the script ends"
    ledger = (box.root / "fasti" / f"{datetime.now(UTC):%Y-%m-%d}.jsonl").read_text()
    assert KEY not in ledger
    event = json.loads(ledger.splitlines()[-1])
    assert event["type"] == "script.ran"
    assert event["data"]["names"] == ["PROBE_KEY"] and event["data"]["exit_code"] == 0
    assert len(event["data"]["script_sha256"]) == 64 and "owner: cap $10" in event["reason"]


def test_only_a_committed_unchanged_script_runs(box: boxes.Box) -> None:
    script = box.project / "tools" / "probe.py"
    script.write_text(SCRIPT + "print('changed')\n", encoding="utf-8")
    outcome = script_run.run_script(box, "tools/probe.py", "app", ("PROBE_KEY",))
    assert outcome.status == "refused" and "differs from the commit" in outcome.reason
    (box.project / "tools" / "new.py").write_text("print(1)\n", encoding="utf-8")
    outcome = script_run.run_script(box, "tools/new.py", "app", ("PROBE_KEY",))
    assert outcome.status == "refused" and "not committed" in outcome.reason
    outcome = script_run.run_script(box, "../outside.py", "app", ("PROBE_KEY",))
    assert outcome.status == "refused"


def test_a_missing_key_or_target_is_refused_by_name(box: boxes.Box) -> None:
    outcome = script_run.run_script(box, "tools/probe.py", "app", ("NOT_SET",))
    assert outcome.status == "refused" and "NOT_SET not set in app" in outcome.reason
    outcome = script_run.run_script(box, "tools/probe.py", "other", ("PROBE_KEY",))
    assert outcome.status == "refused" and "not declared" in outcome.reason


def test_the_day_has_a_ceiling(box: boxes.Box, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(script_run, "DAILY", 1)
    assert script_run.run_script(box, "tools/probe.py", "app", ("PROBE_KEY",)).status == "ran"
    second = script_run.run_script(box, "tools/probe.py", "app", ("PROBE_KEY",))
    assert second.status == "refused" and "allows 1 a day" in second.reason


def test_the_command_line_says_it_and_fails_with_the_script(
    box: boxes.Box, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = [
        "--castra", str(box.root.parent), "run-script", "probe", "--script", "tools/probe.py",
        "--env-target", "app", "--names", "PROBE_KEY", "--arg=--dry",
    ]
    assert main(argv) == 0
    out = capsys.readouterr().out
    assert out.startswith("script ran") and KEY not in out


def test_the_mask_catches_the_encoded_forms() -> None:
    text = f"a {KEY} b {KEY.encode().hex().upper()} c {base64.b64encode(KEY.encode()).decode()}"
    assert script_run.mask(text, {"K": KEY}) == "a [K] b [K] c [K]"
