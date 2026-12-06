"""The project's knowledge: claims with a source, in two homes, answered in one line.

A box already keeps a great deal of evidence — a verification report per run, an archive of
closed changes with its reason and commit, a digest of records — and none of it is named. A
record says ``crm.py`` was touched; nothing says what ``crm.py`` *is*, which promise it serves,
or what else moves when it moves. So "what does this change reach" is answered by a model reading
text, not by the box reading relations.

This module is the smallest thing that changes that, and it keeps the project's own split
(ADR-090): the project **declares** what it is — entities and relations in
``.pantheon/knowledge.toml``, reviewed like code and covered by the frame's approval — while the
box keeps **why that is believable**: sources, addresses, digests, commits, in
``tabularium/knowledge/``, rebuilt from scratch and safe to delete.

Three kinds of statement are never mixed into one field:

* a **fact** is re-readable at a commit — an import, a layer, a closed change — and binds;
* an **intent** is declared and accepted by the owner, and binds only while it is approved;
* a **claim** is prose with an address, and binds nothing. That is the point: no model can
  promote its own guess to a fact by writing a sentence, because a fact needs a source that code
  can re-read, and the way to one is a check with a commit behind it.

Status is therefore computed, never stored. ``stale`` is the digest of a source disagreeing with
the disk; ``disputed`` is two claims about one subject; and a missing relation is not a status at
all but an object — a gap — because a gap that is a missing row cannot be listed, counted, or
shown to the owner.
"""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import re
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import archivum, atomic, aurelius
from . import box as boxes

SCHEMA_VERSION = 1
MODEL_FILE = Path(".pantheon") / "knowledge.toml"
DIRECTORY = Path("tabularium") / "knowledge"
INDEX_FILE = DIRECTORY / "knowledge.json"
BUILDS_DIR = DIRECTORY / "builds"
TREE_FILE = DIRECTORY / "tree"
"""What the last build saw of the tree: the word ``pinned`` when that build was a replay."""
ARCHITECTURE_FILE = Path(".pantheon") / "architecture.toml"
CONTEXT_FILE = Path(".trajan") / "context.toml"
POLICY_FILE = Path(".trajan") / "policy.toml"

MODEL_KEYS = frozenset({"schema_version", "project", "entity", "relation"})
PROJECT_KEYS = frozenset({"name"})
ENTITY_KEYS = frozenset({"id", "kind", "title", "paths"})
RELATION_KEYS = frozenset({"type", "from", "to", "note"})

KINDS = frozenset({"module", "component", "requirement", "decision", "check"})
RELATIONS = frozenset(
    {
        "part_of",
        "depends_on",
        "checked_by",
        "implements",
        "constrains",
        "covered_by",
        "changed_by",
        "defined_in",
        "described_in",
        "supersedes",
        "contradicts",
        "lacks",
    }
)

#: Which kind of statement a source can produce. Only ``fact`` and accepted ``intent`` bind.
EVIDENCE = {
    "declared": "intent",
    "architecture": "intent",
    "context": "intent",
    "code": "fact",
    "archivum": "fact",
    "prose": "claim",
}

SKIP_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "tests",
        "test",
        "deploy",
        "docs",
        "memory",
        "data",
        "samples",
        "templates",
        "static",
        "htmlcov",
    }
)
"""Directories never read as project modules: not code, or not the project's own code."""

DECISION_GLOB = "docs/*adr*.md"
"""Where a project keeps its decision log, when it keeps one as one document of ``## ADR-n.``."""
DECISION_HEADING = re.compile(r"^## (ADR-\d+)\.\s*(.+?)\s*$", re.MULTILINE)
SOURCE_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*\.py\b")

PINNED = "pinned\n"

STAMP = "%Y%m%dT%H%M%SZ"
BRIEF_CHARS = 600
"""The cap on what a model is told: the context pack's discipline — a line, not a second task."""
BRIEF_ENTITIES = 3


@dataclass(frozen=True, slots=True)
class Entity:
    """One named thing in the project: a module, a component, a promise, a decision, a check."""

    id: str
    kind: str
    title: str
    paths: tuple[str, ...] = ()
    source: str = "declared"

    def json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "paths": list(self.paths),
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class Claim:
    """One statement about the project, with the address that makes it checkable."""

    subject: str
    relation: str
    target: str
    source: str
    path: str
    anchor: str = ""
    digest: str | None = None
    at: str | None = None

    @property
    def evidence(self) -> str:
        return EVIDENCE.get(self.source, "claim")

    def json(self) -> dict[str, object]:
        return {
            "subject": self.subject,
            "relation": self.relation,
            "target": self.target,
            "source": self.source,
            "path": self.path,
            "anchor": self.anchor,
            "digest": self.digest,
            "at": self.at,
        }


@dataclass(frozen=True, slots=True)
class Gap:
    """A relation that should exist and does not: visible, countable, never invented."""

    kind: str
    subject: str
    detail: str

    def json(self) -> dict[str, object]:
        return {"kind": self.kind, "subject": self.subject, "detail": self.detail}


@dataclass(frozen=True, slots=True)
class Index:
    """What one build produced: entities, claims, gaps, and the digest of the whole answer."""

    project: str
    built_at: str
    declared: str | None
    entities: tuple[Entity, ...]
    claims: tuple[Claim, ...]
    gaps: tuple[Gap, ...]
    warnings: tuple[str, ...] = ()
    digest: str = ""

    def json(self) -> dict[str, object]:
        return {
            "schema_version": SCHEMA_VERSION,
            "project": self.project,
            "built_at": self.built_at,
            "declared": self.declared,
            "digest": self.digest,
            "counts": self.counts(),
            "entities": [item.json() for item in self.entities],
            "claims": [item.json() for item in self.claims],
            "gaps": [item.json() for item in self.gaps],
            "warnings": list(self.warnings),
        }

    def counts(self) -> dict[str, int]:
        """The numbers that say whether the graph is worth anything at all."""
        evidence = {"fact": 0, "intent": 0, "claim": 0}
        for claim in self.claims:
            evidence[claim.evidence] = evidence.get(claim.evidence, 0) + 1
        return {
            "entities": len(self.entities),
            "claims": len(self.claims),
            "facts": evidence["fact"],
            "intents": evidence["intent"],
            "asserted": evidence["claim"],
            "gaps": len(self.gaps),
            "unreadable": len(self.warnings),
        }

    def entity(self, name: str) -> Entity | None:
        for item in self.entities:
            if item.id == name:
                return item
        return None

    def about(self, name: str) -> tuple[Claim, ...]:
        """Every claim touching this entity, as subject or as object."""
        return tuple(
            claim for claim in self.claims if claim.subject == name or claim.target == name
        )

    def touching(self, path: str) -> tuple[Entity, ...]:
        """The entities a path or a declared scope belongs to, in declaration order."""
        return tuple(
            item
            for item in self.entities
            if any(_near(pattern, path) for pattern in item.paths)
        )


@dataclass(frozen=True, slots=True)
class Declaration:
    """The project's own model, read from ``.pantheon/knowledge.toml``."""

    path: Path
    name: str
    digest: str
    entities: tuple[Entity, ...]
    claims: tuple[Claim, ...]


@dataclass(frozen=True, slots=True)
class Build:
    """One build's paperwork: what was read, what came out, and the record of it."""

    when: datetime
    project: str
    digest: str
    counts: dict[str, int]
    path: Path


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_digest(path: Path) -> str | None:
    """The digest of a file's bytes, or ``None`` when it is not there to be read."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _as_utc(moment: datetime | None) -> datetime | None:
    """A cutoff or an archive stamp as UTC; a naive value is read as UTC, not refused."""
    if moment is None:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _entry_time(text: str) -> datetime | None:
    """An archive's ``at`` as a datetime, or ``None`` when it is not a timestamp at all."""
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


# --- the declared half ---------------------------------------------------------------------------


def read_declaration(project: Path, path: Path | None = None) -> Declaration | None:
    """Load the declared model; an unknown key is an error, because nobody would enforce it.

    ``path`` reads a draft instead of the project's own file: the same parser, the same refusals.
    """
    path = path if path is not None else project / MODEL_FILE
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise boxes.HarnessError(f"cannot read {path}: {error}") from error
    text = raw.decode("utf-8", "replace")
    try:
        data: Any = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise boxes.HarnessError(f"{path} does not parse: {error}") from error
    if not isinstance(data, dict):
        raise boxes.HarnessError(f"{path}: the file must be a table")
    unknown = set(data) - MODEL_KEYS
    if unknown:
        raise boxes.HarnessError(f"{path}: unknown key(s) {', '.join(sorted(unknown))}")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise boxes.HarnessError(
            f"{path}: schema_version {data.get('schema_version')!r} is not {SCHEMA_VERSION}"
        )
    table = data.get("project", {})
    if not isinstance(table, dict):
        raise boxes.HarnessError(f"{path}: project must be a table")
    unknown = set(table) - PROJECT_KEYS
    if unknown:
        raise boxes.HarnessError(f"{path}: unknown project key(s) {', '.join(sorted(unknown))}")
    name = table.get("name")
    if not isinstance(name, str) or not name.strip():
        raise boxes.HarnessError(f"{path}: project.name must be a non-empty string")
    digest = digest_of(text)
    entities: list[Entity] = []
    seen: set[str] = set()
    for entry in _tables(data.get("entity"), path, "entity"):
        entity = _read_entity(entry, path)
        if entity.id in seen:
            raise boxes.HarnessError(f"{path}: entity {entity.id} is declared twice")
        seen.add(entity.id)
        entities.append(entity)
    claims = [
        _read_relation(entry, path, seen, digest)
        for entry in _tables(data.get("relation"), path, "relation")
    ]
    return Declaration(
        path=path,
        name=name,
        digest=digest,
        entities=tuple(entities),
        claims=tuple(claims),
    )


# --- the build -----------------------------------------------------------------------------------


def build(
    box: boxes.Box,
    when: datetime | None = None,
    *,
    history_until: datetime | None = None,
    history_except: tuple[str, ...] = (),
) -> tuple[Index, Build]:
    """Read every source the project has and write one answer with its evidence.

    ``history_until`` closes the archive at a moment: a replay of a closed change must not
    see the change it is replaying, nor anything that came after it; the cutoff is what keeps
    the measurement honest. Only archive claims are cut — the declared model, the code and the
    context keep describing the project as it is now. A naive value is read as UTC.

    ``history_except`` names archive addresses that are not this build's history. One task is
    often asked several times, with the wording changing and the work not: a replay of one
    attempt must not read its siblings as the project's past, or the line would hand back the
    answer the measurement is asking for. The cutoff says *when*; this says *what*.
    """
    cutoff = _as_utc(history_until)
    excepted = frozenset(history_except)
    started = when or datetime.now(UTC)
    index = _assemble(box, read_declaration(box.project), started, cutoff, excepted)
    path = write(box, index)
    pinned = cutoff is not None or bool(excepted)
    atomic.write_text(box.root / TREE_FILE, PINNED if pinned else fingerprint(box) + "\n")
    record = Build(
        when=started,
        project=index.project,
        digest=index.digest,
        counts=index.counts(),
        path=path,
    )
    _write_build(box, index, record)
    return index, record


def draft(box: boxes.Box, path: Path, when: datetime | None = None) -> Index:
    """Build the answer as it would be with ``path`` as the declared model, and write nothing.

    The architect authors the declared graph; it reaches the project through the orchestrator and
    the gates, and the owner signs it. Before that a draft must be checked against the code as
    it is — which gaps it closes, which warnings it raises — without replacing the box's own
    build in ``tabularium/knowledge`` and without touching the project. Same reading, same
    gaps; only the writes are left out.
    """
    if not path.is_file():
        raise boxes.HarnessError(f"no draft at {path}")
    return _assemble(box, read_declaration(box.project, path), when or datetime.now(UTC))


def _assemble(
    box: boxes.Box,
    declared: Declaration | None,
    started: datetime,
    cutoff: datetime | None = None,
    excepted: frozenset[str] = frozenset(),
) -> Index:
    """Every source read into one answer; what happens to it is the caller's business."""
    project = box.project
    warnings: list[str] = []
    entities: list[Entity] = []
    claims: list[Claim] = []
    if declared is not None:
        entities.extend(declared.entities)
        claims.extend(declared.claims)
    units = python_units(project, warnings)
    entities.extend(_unit_entities(project, units))
    claims.extend(_identity_claims(project, units))
    claims.extend(_import_claims(project, units, warnings))
    for batch in (
        _model_claims(project, warnings),
        _context_claims(project, warnings),
        _decision_claims(project, units),
    ):
        entities.extend(_new_entities(entities, batch.entities))
        claims.extend(batch.items)
    claims.extend(_archive_claims(box, entities, cutoff, excepted))
    unique_entities, unique_claims = _unique(entities, claims)
    return _with_digest(
        Index(
            project=declared.name if declared else project.name,
            built_at=started.strftime(STAMP),
            declared=declared.digest if declared else None,
            entities=unique_entities,
            claims=unique_claims,
            gaps=_gaps(project, unique_entities, unique_claims),
            warnings=tuple(warnings),
        )
    )


def fingerprint(box: boxes.Box) -> str:
    """A cheap summary of everything a build reads: which files, how big, last written when.

    Size and time and not the bytes: a build is a second, and a needless one is harmless, while
    reading every file on every question would make the freshness check the cost it removes.
    """
    project = box.project
    paths = set(python_units(project).values())
    for relative in (MODEL_FILE, ARCHITECTURE_FILE, CONTEXT_FILE, POLICY_FILE):
        paths.add(project / relative)
    paths.update(project.glob(DECISION_GLOB))
    archive = box.root / "archivum"
    if archive.is_dir():
        paths.update(archive.rglob("entry.json"))
    marks: list[str] = []
    for path in sorted(paths):
        try:
            seen = path.stat()
        except OSError:
            continue
        marks.append(f"{path}\t{seen.st_size}\t{seen.st_mtime_ns}")
    return digest_of("\n".join(marks))


def current(box: boxes.Box) -> Index | None:
    """The answer for the tree as it is now: rebuilt when the tree moved since the last build.

    A box that never built one has not asked for a graph, so none is made. A build that was a
    replay is pinned on purpose and is read as it is. If the rebuild fails the last answer is
    returned: a graph a little old is still marked stale where it matters, and a question
    should not turn into an error.
    """
    index = read(box)
    if index is None:
        return None
    try:
        marked = (box.root / TREE_FILE).read_text(encoding="utf-8")
    except OSError:
        return index
    if marked == PINNED or marked.strip() == fingerprint(box):
        return index
    try:
        return build(box)[0]
    except (OSError, boxes.HarnessError):
        return index


def write(box: boxes.Box, index: Index) -> Path:
    """Store the built answer; a reader sees the old file or the new one, never half."""
    path = box.root / INDEX_FILE
    atomic.write_text(path, json.dumps(index.json(), indent=2, ensure_ascii=False) + "\n")
    return path


def _write_build(box: boxes.Box, index: Index, record: Build) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "at": record.when.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "project": record.project,
        "declared": index.declared,
        "digest": record.digest,
        "counts": record.counts,
        "warnings": list(index.warnings),
    }
    atomic.write_text(
        box.root / BUILDS_DIR / f"{record.when.strftime(STAMP)}.json",
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
    )


def read(box: boxes.Box) -> Index | None:
    """The last built answer, or ``None``: the box does not invent a graph it never built."""
    try:
        data: Any = json.loads((box.root / INDEX_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        return None
    warnings = data.get("warnings")
    return Index(
        project=str(data.get("project") or ""),
        built_at=str(data.get("built_at") or ""),
        declared=data.get("declared") if isinstance(data.get("declared"), str) else None,
        entities=tuple(_entity_from(item) for item in _dicts(data.get("entities"))),
        claims=tuple(_claim_from(item) for item in _dicts(data.get("claims"))),
        gaps=tuple(_gap_from(item) for item in _dicts(data.get("gaps"))),
        warnings=tuple(item for item in warnings if isinstance(item, str))
        if isinstance(warnings, list)
        else (),
        digest=str(data.get("digest") or ""),
    )


def stale(index: Index, project: Path) -> tuple[Claim, ...]:
    """Claims whose source no longer hashes the same: the box says so instead of guessing."""
    seen: dict[str, str | None] = {}
    found: list[Claim] = []
    for claim in index.claims:
        if not claim.digest:
            continue
        if claim.path not in seen:
            candidate = project / claim.path
            seen[claim.path] = file_digest(candidate) if candidate.is_file() else None
        if seen[claim.path] != claim.digest:
            found.append(claim)
    return tuple(found)


# --- sources that do not need a model ------------------------------------------------------------


def python_units(project: Path, warnings: list[str] | None = None) -> dict[str, Path]:
    """Every module of the project's own code, by dotted name.

    A module is found, not configured: top-level ``*.py`` files and top-level packages that hold
    python. Tests, deployment, docs, data and virtualenvs are skipped by name, and a tree that
    cannot be listed is reported instead of quietly counting as empty.
    """
    units: dict[str, Path] = {}
    try:
        top = sorted(project.iterdir())
    except OSError as error:
        if warnings is not None:
            warnings.append(f"{project} cannot be listed: {error}")
        return units
    for entry in top:
        if entry.name.startswith(".") or entry.name in SKIP_DIRS:
            continue
        if entry.is_file() and entry.suffix == ".py":
            units[entry.stem] = entry
            continue
        if not entry.is_dir():
            continue
        for path in _python_files(entry):
            units[_dotted(entry.name, path, entry)] = path
    return units


def _python_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for path in sorted(root.rglob("*.py")):
        # A box's scratch keeps symlinks into a copy that no longer exists. A dangling link is
        # not a module of the project, and reading it later would fail on a file that is not there.
        if not path.is_file():
            continue
        if any(
            part in SKIP_DIRS or part.startswith(".") for part in path.relative_to(root).parts[:-1]
        ):
            continue
        found.append(path)
    return found


def _dotted(package: str, path: Path, root: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join([package, *parts]) if parts else package


def _unit_entities(project: Path, units: dict[str, Path]) -> list[Entity]:
    return [
        Entity(
            id=name,
            kind="module",
            title=name,
            paths=(_relative(project, path),),
            source="code",
        )
        for name, path in sorted(units.items())
    ]


def _relative(project: Path, path: Path) -> str:
    try:
        return path.relative_to(project).as_posix()
    except ValueError:
        return path.as_posix()


def _identity_claims(project: Path, units: dict[str, Path]) -> list[Claim]:
    """Where each module lives, with the digest of its bytes: the anchor staleness reads."""
    claims: list[Claim] = []
    for name, path in sorted(units.items()):
        digest = file_digest(path)
        if digest is None:
            continue
        relative = _relative(project, path)
        claims.append(
            Claim(
                subject=name,
                relation="defined_in",
                target=relative,
                source="code",
                path=relative,
                digest=digest,
            )
        )
    return claims


def _import_claims(
    project: Path, units: dict[str, Path], warnings: list[str]
) -> list[Claim]:
    """Imports between the project's own modules: a fact about the tree, re-readable any day."""
    claims: list[Claim] = []
    known = set(units)
    for name, path in sorted(units.items()):
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            warnings.append(f"{_relative(project, path)} cannot be read: {error}")
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError as error:
            warnings.append(f"{_relative(project, path)} does not parse: {error}")
            continue
        digest = digest_of(source)
        seen: set[str] = set()
        for node in ast.walk(tree):
            for target in _imported(node, name, known, path.name == "__init__.py"):
                if target == name or target in seen:
                    continue
                seen.add(target)
                claims.append(
                    Claim(
                        subject=name,
                        relation="depends_on",
                        target=target,
                        source="code",
                        path=_relative(project, path),
                        anchor=f"line {getattr(node, 'lineno', 0)}",
                        digest=digest,
                    )
                )
    return claims


def _imported(node: ast.AST, name: str, known: set[str], is_package: bool = False) -> list[str]:
    """The project's own modules one import statement reaches.

    A relative import starts from the package the file sits in: for a module that is the
    directory above it, for an ``__init__`` file it is the package itself.
    """
    found: list[str] = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            found.extend(_resolve(alias.name, known))
    elif isinstance(node, ast.ImportFrom):
        base = node.module or ""
        if node.level:
            parts = name.split(".")
            home = parts if is_package else parts[:-1]
            package = home[: max(len(home) - (node.level - 1), 0)]
            base = ".".join([*package, base]).strip(".")
        for alias in node.names:
            candidate = f"{base}.{alias.name}" if base else alias.name
            found.extend(_resolve(candidate, known))
            if base:
                found.extend(_resolve(base, known))
    return found


def _resolve(candidate: str, known: set[str]) -> list[str]:
    """The longest known prefix of an import: ``connectors.matching.norm`` → the module."""
    parts = candidate.split(".")
    for size in range(len(parts), 0, -1):
        prefix = ".".join(parts[:size])
        if prefix in known:
            return [prefix]
    return []


def _model_claims(project: Path, warnings: list[str]) -> _Batch:
    """The declared architecture: layers and forbidden dependencies, as intent."""
    batch = _Batch()
    path = project / ARCHITECTURE_FILE
    if not path.is_file():
        return batch
    try:
        model = aurelius.read_model(path)
    except boxes.HarnessError as error:
        warnings.append(f"architecture model not used: {error}")
        return batch
    digest = model.digest
    for layer in model.layers:
        batch.entity(
            Entity(id=layer.name, kind="component", title=layer.name, source="architecture")
        )
        for module in layer.modules:
            batch.entity(Entity(id=module, kind="module", title=module, source="architecture"))
            batch.add(
                Claim(
                    subject=module,
                    relation="part_of",
                    target=layer.name,
                    source="architecture",
                    path=ARCHITECTURE_FILE.as_posix(),
                    anchor=f"layer {layer.name}",
                    digest=digest,
                )
            )
    for rule in model.forbidden:
        batch.entity(Entity(id=rule.name, kind="component", title=rule.name, source="architecture"))
        for module in rule.source:
            batch.add(
                Claim(
                    subject=rule.name,
                    relation="constrains",
                    target=module,
                    source="architecture",
                    path=ARCHITECTURE_FILE.as_posix(),
                    anchor=f"forbidden rule: {', '.join(rule.target)}",
                    digest=digest,
                )
            )
    return batch


def _context_claims(project: Path, warnings: list[str]) -> _Batch:
    """The promises the project declares, and the checks that would catch a violation."""
    batch = _Batch()
    path = project / CONTEXT_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return batch
    try:
        data: Any = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        warnings.append(f"requirements not read: {error}")
        return batch
    if not isinstance(data, dict) or not isinstance(data.get("requirements"), list):
        return batch
    digest = digest_of(text)
    for entry in data["requirements"]:
        if not isinstance(entry, dict):
            continue
        identifier = entry.get("id")
        title = entry.get("title")
        status = entry.get("status")
        if not isinstance(identifier, str) or not isinstance(title, str):
            continue
        shown = title if status == "approved" else f"{title} ({status})"
        batch.entity(Entity(id=identifier, kind="requirement", title=shown, source="context"))
        checks = entry.get("checks")
        if not isinstance(checks, list):
            continue
        for check in checks:
            if not isinstance(check, str):
                continue
            batch.entity(Entity(id=check, kind="check", title=check, source="context"))
            batch.add(
                Claim(
                    subject=identifier,
                    relation="checked_by",
                    target=check,
                    source="context",
                    path=CONTEXT_FILE.as_posix(),
                    anchor=f"requirement {identifier}",
                    digest=digest,
                )
            )
    return batch


def _decision_claims(project: Path, units: dict[str, Path]) -> _Batch:
    """The decision log as named things, and the modules each decision itself names.

    A decision is read from its heading; a module is tied to it only when the decision's own
    text names the file, by its path or by a file name that only one module has. That is prose
    with an address, so it is a *claim*: it can be found and shown, and it binds nothing. A
    decision that names no file ties to nothing: a principle is not a place, and no tie is
    invented to fill the line.
    """
    batch = _Batch()
    by_path = {_relative(project, path): name for name, path in units.items()}
    by_name: dict[str, list[str]] = {}
    for relative, name in by_path.items():
        by_name.setdefault(relative.rsplit("/", 1)[-1], []).append(name)
    for log in sorted(project.glob(DECISION_GLOB)):
        try:
            text = log.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        relative_log = _relative(project, log)
        digest = digest_of(text)
        found = list(DECISION_HEADING.finditer(text))
        for index, heading in enumerate(found):
            end = found[index + 1].start() if index + 1 < len(found) else len(text)
            identifier = heading.group(1)
            batch.entity(
                Entity(
                    id=identifier,
                    kind="decision",
                    title=heading.group(2),
                    paths=(relative_log,),
                    source="prose",
                )
            )
            named: set[str] = set()
            for mention in SOURCE_FILE.findall(text[heading.end() : end]):
                if mention in by_path:
                    named.add(by_path[mention])
                elif len(by_name.get(mention, [])) == 1:
                    named.add(by_name[mention][0])
            for module in sorted(named):
                batch.add(
                    Claim(
                        subject=module,
                        relation="described_in",
                        target=identifier,
                        source="prose",
                        path=relative_log,
                        anchor=identifier,
                        digest=digest,
                    )
                )
    return batch


def _archive_claims(
    box: boxes.Box,
    entities: list[Entity],
    history_until: datetime | None = None,
    history_except: frozenset[str] = frozenset(),
) -> list[Claim]:
    """Closed changes as facts: an entry names a commit, a verdict and the paths it touched.

    With ``history_until``, an entry whose ``at`` is at or after the cutoff is not a fact yet:
    the replay would otherwise read the change it is replaying as its own past. An entry whose
    timestamp cannot be read is left out for the same reason — it cannot be shown to be before.
    ``history_except`` drops the addresses of the same task's other attempts, which are not
    history either: the same ask, a different wording.
    """
    found: list[Claim] = []
    for entry in archivum.entries(box.root):
        if entry.address in history_except:
            continue
        at = _as_utc(_entry_time(entry.at))
        if history_until is not None and (at is None or at >= history_until):
            continue
        paths = (*entry.touched, *entry.scope)
        why = " ".join(entry.goal.split()) or entry.subject or entry.kind
        sha = entry.commit[:7] if entry.commit else "no commit"
        for entity in _entities_for_paths(entities, paths):
            found.append(
                Claim(
                    subject=entry.address,
                    relation="changed_by",
                    target=entity.id,
                    source="archivum",
                    path=(
                        Path("archivum") / Path(*entry.address.split("/")) / "entry.json"
                    ).as_posix(),
                    anchor=f"{entry.kind} · {sha} · {why[:110]}",
                    at=entry.at,
                )
            )
    return found


def _entities_for_paths(entities: list[Entity], paths: tuple[str, ...]) -> tuple[Entity, ...]:
    found: list[Entity] = []
    for entity in entities:
        if entity.kind != "module" or not entity.paths:
            continue
        if any(_covers(pattern, path) for path in paths for pattern in entity.paths):
            found.append(entity)
    return tuple(found)


# --- gaps ----------------------------------------------------------------------------------------


def _gaps(
    project: Path, entities: tuple[Entity, ...], claims: tuple[Claim, ...]
) -> tuple[Gap, ...]:
    """What should exist and does not — named, so a missing row cannot pass for a check."""
    gaps: list[Gap] = []
    for entity in entities:
        if entity.kind != "module" or not entity.paths:
            continue
        if not any(_exists(project, pattern) for pattern in entity.paths):
            gaps.append(
                Gap(
                    kind="missing-entity",
                    subject=entity.id,
                    detail=(
                        f"declared as {', '.join(entity.paths)}, and no such file is here"
                    ),
                )
            )
    policy = _policy_checks(project)
    if policy is not None:
        for claim in claims:
            if claim.relation == "checked_by" and claim.target not in policy:
                gaps.append(
                    Gap(
                        kind="missing-check",
                        subject=claim.target,
                        detail=(
                            f"requirement {claim.subject} names it; the policy has no "
                            f"such check"
                        ),
                    )
                )
    known = {entity.id for entity in entities}
    for claim in claims:
        if (
            claim.source == "declared"
            and claim.relation != "defined_in"
            and claim.target not in known
        ):
            gaps.append(
                Gap(
                    kind="dangling",
                    subject=claim.target,
                    detail=(
                        f"declared relation {claim.relation} from {claim.subject} points at "
                        f"nothing the model knows"
                    ),
                )
            )
    for cycle in _cycles(claims):
        gaps.append(
            Gap(kind="cycle", subject=cycle[0], detail="imports form a cycle: " + " → ".join(cycle))
        )
    return tuple(sorted(gaps, key=lambda item: (item.kind, item.subject)))


def _policy_checks(project: Path) -> set[str] | None:
    try:
        data: Any = tomllib.loads((project / POLICY_FILE).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("checks"), list):
        return None
    return {
        str(item.get("id")) for item in data["checks"] if isinstance(item, dict) and item.get("id")
    }


def _cycles(claims: tuple[Claim, ...]) -> list[list[str]]:
    """One representative path per import cycle, found by walking the dependency edges."""
    graph: dict[str, set[str]] = {}
    for claim in claims:
        if claim.relation == "depends_on":
            graph.setdefault(claim.subject, set()).add(claim.target)
    found: list[list[str]] = []
    colour: dict[str, int] = {}
    stack: list[str] = []

    def walk(node: str) -> None:
        colour[node] = 1
        stack.append(node)
        for target in sorted(graph.get(node, ())):
            if colour.get(target) == 1:
                found.append([*stack[stack.index(target) :], target])
            elif colour.get(target, 0) == 0:
                walk(target)
        stack.pop()
        colour[node] = 2

    for node in sorted(graph):
        if colour.get(node, 0) == 0:
            walk(node)
    return found


def _exists(project: Path, pattern: str) -> bool:
    if any(char in pattern for char in "*?["):
        base = pattern.rstrip("/*")
        return (project / base).exists()
    return (project / pattern).exists()


def _near(declared: str, query: str) -> bool:
    """Whether a question about a path, or a whole scope, speaks about this entity's path."""
    if _covers(declared, query) or _covers(query, declared):
        return True
    root = query.rstrip("/*")
    return bool(root) and declared.startswith(root + "/")


def _covers(pattern: str, path: str) -> bool:
    """Whether a declared path pattern speaks about this path: exact, prefix, or glob."""
    if pattern.endswith("/**"):
        return path == pattern[:-3] or path.startswith(pattern[:-2])
    if any(char in pattern for char in "*?["):
        return fnmatch.fnmatchcase(path, pattern)
    return path == pattern


# --- answers -------------------------------------------------------------------------------------


def render_status(index: Index, project: Path) -> list[str]:
    """Ten lines for a person: how much is here, on what it stands, and what is missing."""
    counts = index.counts()
    origin = "a declared model" if index.declared else "code and records alone"
    lines = [
        f"knowledge {index.project}: {counts['entities']} entities, {counts['claims']} claims "
        f"({counts['facts']} facts, {counts['intents']} intents, {counts['asserted']} asserted)",
        f"built {index.built_at} from {origin}",
    ]
    changed = stale(index, project)
    if changed:
        lines.append(f"stale: {len(changed)} claims whose source changed since the build")
    else:
        lines.append("stale: none — every source still hashes the same")
    if index.gaps:
        lines.append(f"gaps: {len(index.gaps)}")
        for gap in index.gaps[:5]:
            lines.append(f"  {gap.kind}: {gap.subject} — {gap.detail}")
        if len(index.gaps) > 5:
            lines.append(f"  and {len(index.gaps) - 5} more (`pantheon know status --json`)")
    else:
        lines.append("gaps: none — which is a statement about the model, not about the project")
    for warning in index.warnings[:3]:
        lines.append(f"not read: {warning}")
    return lines


def brief(index: Index, paths: tuple[str, ...], project: Path) -> tuple[list[str], dict[str, Any]]:
    """What a model is told: the consequence for these paths, or that there is none.

    Not an inventory of nodes. A list of pointers was measured to change nothing (the pilot's
    context-block), so the answer is one line about what happened here and what still stands.
    """
    chosen: list[Entity] = []
    for path in paths:
        for entity in index.touching(path):
            if entity not in chosen:
                chosen.append(entity)
    moved = [
        entity
        for entity in chosen
        if any(claim.evidence == "fact" and claim.at for claim in index.about(entity.id))
    ]
    shown = moved[:BRIEF_ENTITIES] if moved else chosen[:BRIEF_ENTITIES]
    lines: list[str] = ["KNOWLEDGE (built by code from sources it can re-read):"]
    for entity in shown:
        lines.append("- " + _line(index, entity))
    if not chosen:
        lines.append(
            "- nothing declared covers these paths: this is new ground, or a part of the project "
            "the model does not name, and the box will not invent one"
        )
    if len(chosen) > len(shown):
        rest = len(chosen) - len(shown)
        lines.append(f"- and {rest} more {'entity' if rest == 1 else 'entities'} on these paths")
    stale_paths = {claim.path for claim in stale(index, project)}
    if any(path in stale_paths for path in paths):
        lines.append("- a source here changed after the build: run `pantheon know build`")
    payload: dict[str, Any] = {
        "paths": list(paths),
        "entities": [entity.id for entity in chosen],
        "gaps": [gap.json() for gap in index.gaps if gap.subject in {item.id for item in chosen}],
    }
    kept = _fit(lines, payload)
    payload["chars"] = _chars(kept)
    return kept, payload


def _short(text: str, limit: int) -> str:
    """A title cut at a word, with the cut shown."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:·—-") + "…"


def _decisions_naming(index: Index, entity_id: str) -> list[Entity]:
    """The decisions whose own text names this entity, in log order: where the *why* is written."""
    wanted = {
        claim.target
        for claim in index.claims
        if claim.relation == "described_in" and claim.subject == entity_id
    }
    return sorted(
        (entity for entity in index.entities if entity.kind == "decision" and entity.id in wanted),
        key=lambda entity: entity.id,
    )


def _line(index: Index, entity: Entity) -> str:
    """One entity's consequence: how often it moved, when last, and why it moved."""
    related = index.about(entity.id)
    facts = [claim for claim in related if claim.evidence == "fact" and claim.at]
    parts = [f"{entity.title} ({entity.kind})"]
    if facts:
        latest = max(facts, key=lambda claim: str(claim.at))
        task = latest.subject.split("/")[0]
        parts.append(f"{len(facts)} changes, latest {str(latest.at)[:10]} {task}")
        parts.append(f"({latest.anchor})")
    else:
        parts.append("no closed change on record")
    checks = sorted({claim.target for claim in related if claim.relation == "checked_by"})
    if checks:
        parts.append("served by " + ", ".join(checks))
    decisions = _decisions_naming(index, entity.id)
    if decisions:
        shown = [f"{item.id} {_short(item.title, 48)}" for item in decisions[:2]]
        more = f", +{len(decisions) - 2} more" if len(decisions) > 2 else ""
        parts.append("decided in " + "; ".join(shown) + more)
    gaps = [gap for gap in index.gaps if gap.subject == entity.id]
    if gaps:
        parts.append("gap: " + gaps[0].detail)
    return "; ".join(parts)


def one_line(
    index: Index, paths: tuple[str, ...], limit: int = 170
) -> str:
    """The consequence for these paths as one line, for a block that has 600 characters.

    The pack already spends its room on the frame and one line of history; this line has to earn
    its place, so it carries only what a model cannot read off the paths: how often the entity
    moved, what promise it serves, and what is missing. Empty when the model says nothing.
    """
    chosen: list[Entity] = []
    for path in paths:
        for entity in index.touching(path):
            if entity not in chosen:
                chosen.append(entity)
    if not chosen:
        return ""
    moved = [
        entity
        for entity in chosen
        if any(claim.evidence == "fact" and claim.at for claim in index.about(entity.id))
    ]
    parts: list[str] = []
    informative = False
    for entity in (moved or chosen)[:2]:
        moves = [
            claim
            for claim in index.about(entity.id)
            if claim.evidence == "fact" and claim.at
        ]
        piece = entity.title
        if moves:
            latest = max(moves, key=lambda claim: str(claim.at))
            piece += f": {len(moves)} changes, latest {str(latest.at)[:10]} ({latest.anchor})"
            informative = True
        served = requirements_for(index, {entity.id})
        if served:
            piece += f", serves {', '.join(served)}"
            informative = True
        decisions = _decisions_naming(index, entity.id)
        if decisions:
            piece += ", decided in " + ", ".join(item.id for item in decisions[:3])
            informative = True
        parts.append(piece)
    gaps = [gap for gap in index.gaps if gap.subject in {entity.id for entity in chosen}]
    if gaps:
        parts.append(f"gap: {gaps[0].detail}")
        informative = True
    if not informative:
        return ""
    text = " | ".join(parts)
    if len(text) > limit:
        text = text[: limit - 1].rstrip(" ,;:·—-") + "…"
    return text


def impact(index: Index, paths: tuple[str, ...]) -> dict[str, Any]:
    """What else moves when these paths move: who imports them, what they serve, what constrains."""
    ids = {entity.id for path in paths for entity in index.touching(path)}
    return {
        "paths": list(paths),
        "entities": sorted(ids),
        "dependants": sorted(
            {
                claim.subject
                for claim in index.claims
                if claim.relation == "depends_on" and claim.target in ids
            }
        ),
        "constraints": sorted(
            {
                claim.subject
                for claim in index.claims
                if claim.relation == "constrains" and claim.target in ids
            }
        ),
        "requirements": requirements_for(index, ids),
        "decisions": sorted(
            {
                claim.target
                for claim in index.claims
                if claim.relation == "described_in" and claim.subject in ids
            }
        ),
        "changes": sorted(
            {
                claim.subject
                for claim in index.claims
                if claim.relation == "changed_by" and claim.target in ids and claim.at
            }
        ),
        "gaps": [gap.json() for gap in index.gaps if gap.subject in ids],
    }


def requirements_for(index: Index, ids: set[str]) -> list[str]:
    """The promises these entities serve, found by walking up the ``part_of`` edges.

    A module rarely promises anything by itself: ``routing`` is part of the core, and the core is
    what implements R1. That one step of walk is the whole point of having relations at all —
    the relation is written once, where it is true, and read from anywhere below it.
    """
    reached = set(ids)
    frontier = set(ids)
    while frontier:
        up = {
            claim.target
            for claim in index.claims
            if claim.relation == "part_of" and claim.subject in frontier
        } - reached
        if not up:
            break
        reached |= up
        frontier = up
    return sorted(
        {
            claim.target
            for claim in index.claims
            if claim.relation == "implements" and claim.subject in reached
        }
    )


def render_impact(answer: dict[str, Any]) -> list[str]:
    lines = [f"impact of {', '.join(answer['paths']) or '(no paths)'}:"]
    for key, label in (
        ("entities", "entities"),
        ("requirements", "requirements served"),
        ("constraints", "constraints over them"),
        ("decisions", "decisions that name them"),
        ("dependants", "modules importing them"),
        ("changes", "closed changes"),
    ):
        items = answer.get(key) or []
        if key == "changes" and len(items) > 8:
            shown = f"{', '.join(items[:8])} and {len(items) - 8} more"
        else:
            shown = ", ".join(items)
        lines.append(f"  {label}: {shown or 'none on record'}")
    gaps = answer.get("gaps") or []
    lines.append(f"  gaps: {len(gaps)}")
    for gap in gaps:
        lines.append(f"    {gap['kind']}: {gap['subject']} — {gap['detail']}")
    return lines


def _fit(lines: list[str], payload: dict[str, Any]) -> list[str]:
    """Cut the answer to the cap, counting what was dropped instead of hiding it."""
    kept: list[str] = []
    for line in lines:
        if _chars([*kept, line]) > BRIEF_CHARS:
            break
        kept.append(line)
    dropped = len(lines) - len(kept)
    if dropped:
        kept.append(f"- and {dropped} more lines, cut to fit {BRIEF_CHARS} characters")
        payload["dropped"] = dropped
    return kept


def _chars(lines: list[str]) -> int:
    return sum(len(line) + 1 for line in lines)


# --- helpers -------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Batch:
    """Entities and claims one source contributed, before they are merged with the rest."""

    entities: list[Entity] = field(default_factory=list)
    items: list[Claim] = field(default_factory=list)

    def entity(self, item: Entity) -> None:
        if not any(existing.id == item.id for existing in self.entities):
            self.entities.append(item)

    def add(self, item: Claim) -> None:
        self.items.append(item)


def _new_entities(existing: list[Entity], found: list[Entity]) -> list[Entity]:
    ids = {item.id for item in existing}
    return [item for item in found if item.id not in ids]


def _unique(
    entities: list[Entity], claims: list[Claim]
) -> tuple[tuple[Entity, ...], tuple[Claim, ...]]:
    """One entity per id, one claim per (subject, relation, target, source), in a stable order.

    Two builds over one tree must produce the same bytes, or agents would read different graphs
    on different days and nobody could tell a change of the project from a change of the weather.
    """
    seen: dict[str, Entity] = {}
    for entity in entities:
        seen.setdefault(entity.id, entity)
    keyed: dict[tuple[str, str, str, str], Claim] = {}
    for claim in claims:
        keyed.setdefault((claim.subject, claim.relation, claim.target, claim.source), claim)
    return (
        tuple(seen[name] for name in sorted(seen)),
        tuple(keyed[key] for key in sorted(keyed)),
    )


def _with_digest(index: Index) -> Index:
    body = {
        "project": index.project,
        "declared": index.declared,
        "entities": [item.json() for item in index.entities],
        "claims": [item.json() for item in index.claims],
        "gaps": [item.json() for item in index.gaps],
    }
    return Index(
        project=index.project,
        built_at=index.built_at,
        declared=index.declared,
        entities=index.entities,
        claims=index.claims,
        gaps=index.gaps,
        warnings=index.warnings,
        digest=digest_of(json.dumps(body, sort_keys=True, ensure_ascii=False)),
    )


def _read_entity(entry: dict[str, Any], path: Path) -> Entity:
    unknown = set(entry) - ENTITY_KEYS
    if unknown:
        raise boxes.HarnessError(f"{path}: unknown entity key(s) {', '.join(sorted(unknown))}")
    identifier = entry.get("id")
    kind = entry.get("kind")
    title = entry.get("title")
    if not isinstance(identifier, str) or not identifier.strip():
        raise boxes.HarnessError(f"{path}: every entity needs a non-empty id")
    if kind not in KINDS:
        raise boxes.HarnessError(
            f"{path}: entity {identifier} has kind {kind!r}; one of {', '.join(sorted(KINDS))}"
        )
    if not isinstance(title, str) or not title.strip():
        raise boxes.HarnessError(f"{path}: entity {identifier} needs a title")
    paths = entry.get("paths", [])
    if not isinstance(paths, list) or not all(isinstance(item, str) for item in paths):
        raise boxes.HarnessError(f"{path}: entity {identifier}: paths must be a list of strings")
    return Entity(id=identifier, kind=str(kind), title=title, paths=tuple(paths))


def _read_relation(entry: dict[str, Any], path: Path, declared: set[str], digest: str) -> Claim:
    unknown = set(entry) - RELATION_KEYS
    if unknown:
        raise boxes.HarnessError(f"{path}: unknown relation key(s) {', '.join(sorted(unknown))}")
    kind = entry.get("type")
    subject = entry.get("from")
    target = entry.get("to")
    if kind not in RELATIONS:
        raise boxes.HarnessError(
            f"{path}: relation type {kind!r}; one of {', '.join(sorted(RELATIONS))}"
        )
    if not isinstance(subject, str) or not subject.strip():
        raise boxes.HarnessError(f"{path}: relation {kind}: from must be a non-empty string")
    if not isinstance(target, str) or not target.strip():
        raise boxes.HarnessError(f"{path}: relation {kind}: to must be a non-empty string")
    if subject not in declared:
        raise boxes.HarnessError(f"{path}: relation {kind}: {subject} is not a declared entity")
    note = entry.get("note")
    return Claim(
        subject=subject,
        relation=str(kind),
        target=target,
        source="declared",
        path=MODEL_FILE.as_posix(),
        anchor=note if isinstance(note, str) else "",
        digest=digest,
    )


def _tables(value: Any, path: Path, key: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise boxes.HarnessError(f"{path}: {key} must be an array of tables")
    return [item for item in value if isinstance(item, dict)]


def _dicts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _entity_from(data: dict[str, Any]) -> Entity:
    paths = data.get("paths")
    return Entity(
        id=str(data.get("id") or ""),
        kind=str(data.get("kind") or ""),
        title=str(data.get("title") or ""),
        paths=tuple(str(item) for item in paths) if isinstance(paths, list) else (),
        source=str(data.get("source") or ""),
    )


def _claim_from(data: dict[str, Any]) -> Claim:
    return Claim(
        subject=str(data.get("subject") or ""),
        relation=str(data.get("relation") or ""),
        target=str(data.get("target") or ""),
        source=str(data.get("source") or ""),
        path=str(data.get("path") or ""),
        anchor=str(data.get("anchor") or ""),
        digest=data.get("digest") if isinstance(data.get("digest"), str) else None,
        at=data.get("at") if isinstance(data.get("at"), str) else None,
    )


def _gap_from(data: dict[str, Any]) -> Gap:
    return Gap(
        kind=str(data.get("kind") or ""),
        subject=str(data.get("subject") or ""),
        detail=str(data.get("detail") or ""),
    )
