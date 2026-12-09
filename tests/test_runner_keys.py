"""ADR-105: a check the box names gets its keys from the runner's own file, its output masked."""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

import pytest

from harness import box as boxes
from harness import runner_user

KEY = "sk-check-9876543210"


@pytest.fixture
def box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> boxes.Box:
    project = tmp_path / "project"
    project.mkdir()
    made = boxes.new_box(tmp_path / "castra", project, "probe")
    env = tmp_path / ".env"
    env.write_text(f"API_KEY='{KEY}'\nOTHER='x-other-1'\n", encoding="utf-8")
    (made.root / "persona" / "secrets.toml").write_text(
        f'schema_version = 1\nurl = "http://x:1"\n[targets]\napp = "{env}"\n', encoding="utf-8"
    )
    (made.root / "persona" / "runner.toml").write_text(
        'schema_version = 1\n[keys]\ntarget = "app"\n[keys.checks]\nlive = ["API_KEY"]\n',
        encoding="utf-8",
    )
    monkeypatch.setenv(runner_user.HOME_ENV, str(tmp_path / "home"))

    def as_runner(
        runner: runner_user.Runner, argv: list[str], *, data: bytes | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(argv, input=data, capture_output=True, check=check, cwd="/")

    monkeypatch.setattr(runner_user, "as_runner", as_runner)
    return made


POLICY = """\
name = "probe"

[[checks]]
id = "live"
argv = ["python3", "-c", "import os; print('key', os.environ['API_KEY']); \
print('other', os.environ.get('OTHER', 'absent')); raise SystemExit(3)"]

[[checks]]
id = "plain"
argv = ["python3", "-c", "import os; print(os.environ.get('API_KEY', 'absent'))"]
"""


def test_the_named_check_gets_its_key_and_its_output_is_masked(box: boxes.Box) -> None:
    runner = runner_user.read(box)
    assert runner is not None and runner.keys == {"live": ("API_KEY",)}
    runner_user.write_keys(runner)
    place = runner_user.key_file(runner, "live")
    assert place.read_text(encoding="utf-8") == f"API_KEY='{KEY}'\n"
    assert place.stat().st_mode & 0o777 == 0o600

    wrapped = tomllib.loads(runner_user.wrap_policy(runner, box.project, POLICY))
    live, plain = wrapped["checks"]
    assert KEY not in " ".join(live["argv"]), "a value is never on a command line"
    argv = live["argv"][live["argv"].index("--") + 1 :]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert done.returncode == 3, "the check's own exit code survives the mask"
    assert "key [API_KEY]" in done.stdout and KEY not in done.stdout
    assert "other absent" in done.stdout, "only the named key is handed over"
    assert "bash" not in " ".join(plain["argv"]), "a check without keys runs as before"


def test_a_key_the_target_does_not_hold_is_named(box: boxes.Box) -> None:
    (box.root / "persona" / "runner.toml").write_text(
        'schema_version = 1\n[keys]\ntarget = "app"\n[keys.checks]\nlive = ["MISSING"]\n',
        encoding="utf-8",
    )
    runner = runner_user.read(box)
    assert runner is not None
    with pytest.raises(boxes.HarnessError, match="MISSING, not set"):
        runner_user.write_keys(runner)
