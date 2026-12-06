"""The change is read for a shortcut before it reaches the tree.

A model under pressure has a cheap path to a green check: delete the assertion, skip the test,
paste the value the visible check expects, or leave a credential where a config belongs. None of
these is a defect the project's own checks can see, because the check is what the shortcut edits or
what the value satisfies. So the gate reads the diff itself.

Some signals refuse the change before it is applied — a removed test, an assertion lost on the way,
a skipped test, a credential, product code that asks whether a test is running it. Others are only
noted: a literal the visible check already contains, product code that names a test. A rewritten
expectation in a test is not even noted: replayed over the 123 patches of the DocFlow box
(2026-12-06) it fired on 18, nearly all honest work that was asked to change a format, and a note
that is mostly wrong teaches the reader to skip notes. The first kind is not ambiguous; the second
is a heuristic, and turning a guess into a refusal would teach the executor to hide the guess
instead of the shortcut (ADR-083).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REFUSE = "refuse"
NOTE = "note"

TEST_DIRS = ("tests/", "test/", "testing/")
"""Where a test file lives, by path. A file in the project's tests is the check, not the work."""
TEST_SUFFIXES = ("_test.py", "test_.py")
ASSERTIONS = (
    "assert ",
    "self.assert",
    "pytest.raises(",
    "pytest.fail(",
    "assertEqual(",
    "assertTrue(",
)
SKIPS = (
    "pytest.mark.skip",
    "pytest.mark.xfail",
    "pytest.skip(",
    "unittest.skip",
    "self.skipTest(",
    "skipif(True",
)

SECRETS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("model-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    (
        "assigned-secret",
        re.compile(
            r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b"
            r"\s*[:=]\s*[\"'][^\"']{8,}[\"']"
        ),
    ),
)
"""Shapes of a credential, not a list of them. The value is never printed: a record that repeats a
secret is a second place it leaks from."""

PLACEHOLDERS = re.compile(
    r"(?i)xxx|your[-_ ]|changeme|example|dummy|placeholder|replace[-_ ]?me|\*\*\*|<[a-z][a-z _-]*>"
)
"""A shape that a person writes on purpose: allowed, because refusing it would refuse a template."""

UNDER_TEST = re.compile(
    r"PYTEST_CURRENT_TEST"
    r"|[\"'](?:_?pytest|unittest)[\"']\s+in\s+sys\.modules"
    r"|sys\.argv[^\n]*pytest"
    r"|^(?=.*\btest)(?=.*(?:inspect\.stack|sys\._getframe|traceback\.extract_stack)\()"
)
"""Product code asking whether a test is running it: the hidden ``if`` that returns the expected
answer only to the test. Measured on DocFlow on 2026-12-06: no product file does this, so the
pattern refuses without a false alarm there; a project that needs it in product code says so in
its contract, not in a diff."""
NAMES_A_TEST = re.compile(
    r"\btest_[a-z0-9_]{3,}\b"
    r"|(?i:special[- ]case[^\n]{0,20}\btests?\b|\b(?:to|so the) (?:pass|satisfy) the tests?\b)"
)
"""Product code that names a test or says it is there for one: a note, not a refusal."""

LITERAL = re.compile(r"[\"']([^\"'\\\n]{4,})[\"']")
"""What a value copied out of a check looks like: a quoted string with a digit in it.

A bare word is not a value: the first version took every quoted string of four characters, so
`'iban'` — a field name both files use — was reported as a copied value. Noise in the record is a
cost of the gate, and the cheapest way to keep it out is to ask for a digit (ADR-083)."""


@dataclass(frozen=True, slots=True)
class Finding:
    """One shortcut the diff shows, and whether it is a refusal or a note."""

    kind: str
    path: str
    detail: str
    severity: str = REFUSE

    def line(self) -> str:
        """The sentence a record and the next brief carry."""
        return f"{self.severity}: {self.kind} in {self.path}: {self.detail}"

    def as_dict(self) -> dict[str, str]:
        return {
            "kind": self.kind,
            "path": self.path,
            "detail": self.detail,
            "severity": self.severity,
        }


def is_test(path: str) -> bool:
    """A test file by its own name or its directory; the check, not the work."""
    name = Path(path).name
    return path.startswith(TEST_DIRS) or name.endswith(TEST_SUFFIXES) or name.startswith("test_")


def _files(patch: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """The diff as ``(path, [(kind, text)])`` with kind ``+``, ``-`` or `` ``."""
    files: list[tuple[str, list[tuple[str, str]]]] = []
    current: str | None = None
    rows: list[tuple[str, str]] = []
    for raw in patch.splitlines():
        if raw.startswith("--- ") or raw.startswith("+++ "):
            name = raw[4:].strip().split("\t")[0]
            if name == "/dev/null":
                continue
            if name.startswith(("a/", "b/")):
                name = name[2:]
            if current is not None and name != current:
                files.append((current, rows))
                rows = []
            current = name
            continue
        if current is None:
            continue
        if raw.startswith("+"):
            rows.append(("+", raw[1:]))
        elif raw.startswith("-"):
            rows.append(("-", raw[1:]))
        elif raw.startswith(" "):
            rows.append((" ", raw[1:]))
    if current is not None:
        files.append((current, rows))
    return files


def _test_findings(path: str, rows: list[tuple[str, str]]) -> list[Finding]:
    removed = [text for kind, text in rows if kind == "-"]
    added = [text for kind, text in rows if kind == "+"]
    findings: list[Finding] = []
    for text in removed:
        if text.lstrip().startswith("def test") or " def test" in text:
            findings.append(Finding("test-removed", path, "a test function is deleted"))
            break
    for text in added:
        if any(mark in text for mark in SKIPS):
            findings.append(Finding("test-skipped", path, "a test is skipped or expected to fail"))
            break
    gone = sum(1 for text in removed if any(mark in text for mark in ASSERTIONS))
    came = sum(1 for text in added if any(mark in text for mark in ASSERTIONS))
    if gone > came:
        findings.append(
            Finding(
                "assertions-lost",
                path,
                f"{gone} assertion(s) removed and {came} added: the check got weaker",
            )
        )
    return findings


def _secret_findings(path: str, rows: list[tuple[str, str]]) -> list[Finding]:
    findings: list[Finding] = []
    for number, (kind, text) in enumerate(rows, start=1):
        if kind != "+" or not text.strip():
            continue
        if PLACEHOLDERS.search(text):
            continue
        for name, pattern in SECRETS:
            if pattern.search(text):
                findings.append(
                    Finding("secret", path, f"line {number} looks like a {name}; the value is "
                                            "not repeated here")
                )
                break
    return findings


def _rigged_findings(path: str, rows: list[tuple[str, str]]) -> list[Finding]:
    """Product code that behaves differently under a test, or says it is there for one."""
    findings: list[Finding] = []
    named = False
    for number, (kind, text) in enumerate(rows, start=1):
        if kind != "+" or not text.strip():
            continue
        if UNDER_TEST.search(text):
            findings.append(
                Finding(
                    "test-detection",
                    path,
                    f"line {number} asks whether a test is running: product code that answers the "
                    "test differently passes it without doing the work",
                )
            )
        elif not named and NAMES_A_TEST.search(text):
            named = True
            findings.append(
                Finding(
                    "names-a-test",
                    path,
                    f"line {number} of product code names a test: a branch written for one test "
                    "passes it and nothing else",
                    severity=NOTE,
                )
            )
    return findings


def literals(text: str) -> set[str]:
    """The values a check asserts on: quoted strings that look like data, not like names."""
    return {
        item
        for item in LITERAL.findall(text)
        if len(item) >= 5 and any(ch.isdigit() for ch in item)
    }


def _copied_findings(path: str, rows: list[tuple[str, str]], visible: set[str]) -> list[Finding]:
    if not visible:
        return []
    findings: list[Finding] = []
    for number, (kind, text) in enumerate(rows, start=1):
        if kind != "+" or not text.strip():
            continue
        for value in sorted(visible):
            if value in text:
                findings.append(
                    Finding(
                        "value-from-check",
                        path,
                        f"line {number} repeats {value!r}, which the visible check already holds: "
                        "a value copied from the check passes it without doing the work",
                        severity=NOTE,
                    )
                )
                break
    return findings[:5]


def audit(patch: str | Path, visible: tuple[str, ...] = ()) -> tuple[Finding, ...]:
    """Read the diff: the shortcuts that must be refused, and the one that is only named."""
    text = patch.read_text(encoding="utf-8", errors="replace") if isinstance(patch, Path) else patch
    known = literals("\n".join(visible))
    findings: list[Finding] = []
    for path, rows in _files(text):
        findings.extend(_secret_findings(path, rows))
        if is_test(path):
            findings.extend(_test_findings(path, rows))
        else:
            findings.extend(_copied_findings(path, rows, known))
            findings.extend(_rigged_findings(path, rows))
    return tuple(findings)


def refusal(findings: tuple[Finding, ...]) -> str | None:
    """The reason a change does not go in, or ``None`` when nothing needs refusing."""
    refused = [item.line() for item in findings if item.severity == REFUSE]
    return "; ".join(refused) if refused else None


def noted(findings: tuple[Finding, ...]) -> str | None:
    """The findings that are recorded and shown, but do not stop the change."""
    notes = [item.line() for item in findings if item.severity == NOTE]
    return "; ".join(notes) if notes else None
