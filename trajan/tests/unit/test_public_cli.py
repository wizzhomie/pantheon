"""The promise a stranger can rely on: install, init, verify, and a code that means something.

These tests do not touch a model, a key or the network: the deterministic layer is the part
that has to work on somebody else's machine, and it is the part the exit codes describe.
"""

from __future__ import annotations

import json
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trajan.cli import _verdict_warning, main
from trajan.orchestrator import exit_code_for
from trajan.verify import VerificationRun, read_policy
from trajan.verify.policy_template import starter_policy, write_starter_policy
from trajan.verify.report import VerificationReport
from trajan.verify.verdict import Verdict, VerdictReason

STATUSES = ("pass", "pass_with_conditions", "hold", "inconclusive")
EXPECTED_CODES = {"pass": 0, "pass_with_conditions": 0, "hold": 1, "inconclusive": 2}


def _report(status: str) -> VerificationReport:
    started = datetime(2026, 1, 1, tzinfo=UTC)
    return VerificationReport(
        run=VerificationRun(
            run_id="contract",
            policy_name="contract",
            policy_digest="0" * 64,
            started_at=started,
        ),
        verdict=Verdict(status=status, reasons=[VerdictReason(code="checks-passed", detail="t")]),
    )


@pytest.mark.parametrize("status", STATUSES)
def test_the_exit_code_contract_is_what_ci_reads(status: str) -> None:
    assert exit_code_for(_report(status)) == EXPECTED_CODES[status]


def test_only_pass_with_conditions_warns_because_zero_alone_would_overstate_it() -> None:
    assert _verdict_warning("pass_with_conditions") is not None
    for status in ("pass", "hold", "inconclusive"):
        assert _verdict_warning(status) is None


def test_the_console_script_is_declared() -> None:
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert data["project"]["scripts"]["trajan"] == "trajan.cli:main"


def _write_policy(root: Path, checks: list[dict[str, object]], *, name: str = "test") -> Path:
    lines = [f'name = "{name}"', ""]
    for check in checks:
        lines.append("[[checks]]")
        for key, value in check.items():
            rendered = json.dumps(value) if not isinstance(value, bool) else str(value).lower()
            lines.append(f"{key} = {rendered}")
        lines.append("")
    path = root / ".trajan" / "policy.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def test_verify_passes_on_a_clean_check_without_a_model(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        [{"id": "ok", "argv": [sys.executable, "-c", "print('ok')"], "purpose": "test"}],
    )
    assert main(["verify", "--repo", str(tmp_path)]) == 0


def test_verify_holds_on_a_failing_check(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        [
            {
                "id": "broken",
                "argv": [sys.executable, "-c", "raise SystemExit(3)"],
                "purpose": "test",
            }
        ],
    )
    assert main(["verify", "--repo", str(tmp_path)]) == 1


def test_an_inconclusive_run_is_not_green_unless_the_owner_says_so(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        [
            {
                "id": "types",
                "argv": [sys.executable, "-c", "print('never runs')"],
                "requires": "a-tool-this-repository-does-not-have",
                "purpose": "test",
            }
        ],
    )
    assert main(["verify", "--repo", str(tmp_path)]) == 2
    assert main(["verify", "--repo", str(tmp_path), "--allow-inconclusive"]) == 0


def test_init_writes_a_policy_from_the_tools_it_finds(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("def test_x() -> None:\n    pass\n")
    assert main(["init", "--dir", str(tmp_path)]) == 0
    policy = read_policy(tmp_path / ".trajan" / "policy.toml")
    assert policy.name == "trajan-default"
    assert [check.id for check in policy.checks] == ["tests"]
    assert policy.checks[0].requires == "pytest"
    # A second run must not silently replace a policy somebody has edited.
    assert main(["init", "--dir", str(tmp_path)]) == 1


def test_the_eval_starter_is_opt_in(tmp_path: Path) -> None:
    assert main(["init", "--dir", str(tmp_path)]) == 0
    assert not (tmp_path / "trajan.toml").exists()
    assert main(["init", "--dir", str(tmp_path / "qa"), "--eval"]) == 0
    assert (tmp_path / "qa" / "trajan.toml").is_file()
    assert (tmp_path / "qa" / "dataset.jsonl").is_file()


def test_a_repository_without_checks_gets_an_honest_empty_policy() -> None:
    text = starter_policy([])
    assert "INCONCLUSIVE" in text
    assert "\n[[checks]]\n" not in text


def test_the_starter_policy_is_valid_to_the_engine(tmp_path: Path) -> None:
    path = write_starter_policy(
        tmp_path / ".trajan" / "policy.toml",
        [
            ("pytest", ["python", "-m", "pytest"]),
            ("ruff", ["ruff", "check", "."]),
            ("mypy", ["mypy"]),
        ],
    )
    policy = read_policy(path)
    assert [check.id for check in policy.checks] == ["tests", "ruff", "mypy"]
    assert policy.checks[2].argv == ["python", "-m", "mypy", "."]
