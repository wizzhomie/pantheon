"""The starter policy ``trajan init`` writes for a repository it has just read.

This is not a verification rule. It is a translation of the checks the detected toolchain
already declares into the policy file the engine reads, so that a repository nobody has
prepared for trajan gets an honest first run instead of "no policy at ...". A tool that was
not detected is left out: a check nobody declared would be invented evidence, and the
verdict exists to make that impossible.

The generated file is the project's own file from the moment it is written. The comments say
what each check rests on; editing them is expected, not a fork.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path

# tool name in the profile -> (check id, human name, timeout, purpose, optional)
_PLAN: dict[str, tuple[str, str, float, str, bool]] = {
    "pytest": (
        "tests",
        "pytest",
        180.0,
        "a red suite means the change breaks something the project already promised",
        False,
    ),
    "ruff": (
        "ruff",
        "ruff",
        60.0,
        "cheap, deterministic, and catches what a reviewer should not",
        False,
    ),
    "flake8": ("flake8", "flake8", 60.0, "the project already lints with it", False),
    "mypy": ("mypy", "mypy", 180.0, "the project already type-checks with it", False),
    "black": ("black", "black --check", 60.0, "formatting is the project's own standard", True),
    "eslint": ("eslint", "eslint", 120.0, "the project already lints with it", False),
    "tsc": ("tsc", "tsc --noEmit", 180.0, "the project already type-checks with it", False),
    "vitest": ("vitest", "vitest", 300.0, "the project's own test suite", False),
    "jest": ("jest", "jest", 300.0, "the project's own test suite", False),
    "npm-test": ("npm-test", "npm test", 300.0, "the project's own test command", False),
    "go-test": ("go-test", "go test", 300.0, "the project's own test suite", False),
    "cargo-test": ("cargo-test", "cargo test", 300.0, "the project's own test suite", False),
}

ORDER: tuple[str, ...] = (
    "pytest",
    "vitest",
    "jest",
    "npm-test",
    "go-test",
    "cargo-test",
    "ruff",
    "flake8",
    "eslint",
    "mypy",
    "tsc",
    "black",
)

HEADER = """\
# The checks this repository already declares. Written by `trajan init` from what it found;
# edit freely — the policy is the project's file, not trajan's.
#
# A check whose `requires` tool the project does not have is "not applicable", not a failure.
# The budget is wall clock and the number of checks, never a guess at the bill: no reviewer
# runs here, so a verify with this file costs nothing but the checks themselves.

name = "trajan-default"
"""

EMPTY = """\
# No check was detected in this repository: it has no test command, linter or type checker
# that `trajan inspect` could name. Add a [[checks]] block below; until then a run has
# nothing to verify and the verdict is INCONCLUSIVE by design.
"""


def starter_policy(tools: Iterable[tuple[str, Sequence[str]]]) -> str:
    """The policy text for the tools a repository's profile found, in a stable order."""
    by_name = {name: tuple(command) for name, command in tools}
    blocks: list[str] = [HEADER]
    for name in ORDER:
        if name not in by_name:
            continue
        identifier, human, timeout, purpose, optional = _PLAN[name]
        command = _command(name, by_name[name])
        blocks.append(_block(identifier, human, command, timeout, name, purpose, optional))
    if len(blocks) == 1:
        blocks.append(EMPTY)
    return "\n".join(blocks)


def write_starter_policy(path: Path, tools: Iterable[tuple[str, Sequence[str]]]) -> Path:
    """Write the starter policy at ``path``; the caller decides whether it may overwrite."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(starter_policy(tools), encoding="utf-8")
    return path


def _command(name: str, detected: Sequence[str]) -> Sequence[str]:
    """The command to run, with the argument a bare tool needs to look at the project.

    ``mypy`` without a target refuses to run ("no files to check"), and a check that cannot
    run is an inconclusive verdict for a repository that was fine. ``mypy .`` is the same
    tool, pointed at what the policy is about: this repository.
    """
    if name == "mypy":
        return ("python", "-m", "mypy", ".")
    return detected


def _block(
    identifier: str,
    human: str,
    command: Sequence[str],
    timeout: float,
    requires: str,
    purpose: str,
    optional: bool,
) -> str:
    lines = [
        "[[checks]]",
        f"id = {json.dumps(identifier)}",
        f"name = {json.dumps(human)}",
        f"argv = {json.dumps(list(command))}",
        f"timeout_s = {timeout:g}",
        f"requires = {json.dumps(requires)}",
        f"purpose = {json.dumps(purpose)}",
    ]
    if optional:
        lines.append("optional = true")
    return "\n".join(lines) + "\n"
