"""The knowledge index: named things, claims with a source, and the gaps between them.

These tests hold the reasons the module exists. A project declares what it is; the box reads
what it can re-read; and the three kinds of statement never collapse into one — a fact that code
can re-check, an intent the owner accepted, and a claim in prose that binds nothing. The rest
follows from that: two builds over one tree are one answer, a changed source makes its claims
stale instead of silently true, and what is missing is a gap you can list rather than a row that
is simply absent.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from harness import box as boxes
from harness import context, knowledge
from harness.cli import main

MODEL = """\
schema_version = 1

[project]
name = "probe"

[[entity]]
id = "a"
kind = "module"
title = "Module A"
paths = ["a.py"]

[[entity]]
id = "R1"
kind = "requirement"
title = "The value is one"

[[relation]]
type = "implements"
from = "a"
to = "R1"
note = "the only place the value is set"
"""

MODEL_ARCH = """\
schema_version = 1

[project]
root_packages = ["a"]

[[layer]]
name = "core"
modules = ["a"]
"""

POLICY = """\
schema_version = 1
name = "probe"

[[checks]]
id = "tests"
name = "the suite"
argv = ["python3", "-c", "raise SystemExit(0)"]
"""

CONTEXT = """\
schema_version = 1

[[requirements]]
id = "R1"
title = "The value is one"
status = "approved"
detail = "one"
checks = ["tests"]
"""


def write(project: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def make_project(tmp_path: Path, files: dict[str, str] | None = None) -> Path:
    project = tmp_path / "probe"
    project.mkdir()
    write(project, {"a.py": "value = 1\n", "b.py": "from a import value\n"})
    write(project, files or {})
    return project


def make_box(tmp_path: Path, files: dict[str, str] | None = None) -> boxes.Box:
    return boxes.new_box(tmp_path / "castra", make_project(tmp_path, files))


def archive(
    box: boxes.Box,
    address: str = "t-probe/20261124T120000Z",
    *,
    touched: tuple[str, ...] = ("a.py",),
    when: str = "2026-11-24T12:00:00Z",
    verdict: str = "pass",
    commit: str = "abc1234",
) -> None:
    task, stamp = address.split("/")
    folder = box.root / "archivum" / task / stamp
    folder.mkdir(parents=True, exist_ok=True)
    entry = {
        "address": address,
        "task": task,
        "at": when,
        "kind": "feature",
        "goal": "set the value",
        "expected": "value is one",
        "verdict": verdict,
        "scope": list(touched),
        "touched": list(touched),
        "commit": {"sha": commit, "subject": "feat: the value"},
    }
    (folder / "entry.json").write_text(json.dumps(entry), encoding="utf-8")


def test_an_empty_box_reads_as_nothing_built(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert knowledge.read(box) is None


def test_the_declared_model_is_intent_and_not_a_fact(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    index, _ = knowledge.build(box)
    relation = [
        claim
        for claim in index.claims
        if claim.subject == "a" and claim.relation == "implements"
    ]
    assert relation, "the declared relation is missing from the index"
    assert relation[0].evidence == "intent"
    assert relation[0].target == "R1"
    assert index.entity("a") is not None
    assert index.counts()["intents"] >= 1


def test_an_unknown_key_in_the_declaration_is_an_error(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL + "\n[[edge]]\n"})
    with pytest.raises(boxes.HarnessError, match="unknown key"):
        knowledge.build(box)


def test_a_relation_to_an_undeclared_entity_is_an_error(tmp_path: Path) -> None:
    broken = MODEL.replace('from = "a"', 'from = "ghost"')
    box = make_box(tmp_path, {".pantheon/knowledge.toml": broken})
    with pytest.raises(boxes.HarnessError, match="not a declared entity"):
        knowledge.build(box)


def test_imports_between_own_modules_are_facts(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    index, _ = knowledge.build(box)
    imports = [claim for claim in index.claims if claim.relation == "depends_on"]
    assert [(claim.subject, claim.target) for claim in imports] == [("b", "a")]
    assert imports[0].evidence == "fact"
    assert imports[0].path == "b.py"


def test_a_relative_import_inside_a_package_is_a_fact(tmp_path: Path) -> None:
    """``from . import x`` and ``from .x import y`` are the usual way a package imports itself."""
    box = make_box(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/core.py": "VALUE = 1\n",
            "pkg/user.py": "from . import core\n",
            "pkg/other.py": "from .core import VALUE\n",
            "pkg/sub/__init__.py": "",
            "pkg/sub/deep.py": "from .. import core\n",
        },
    )
    index, _ = knowledge.build(box)
    edges = {
        (claim.subject, claim.target)
        for claim in index.claims
        if claim.relation == "depends_on" and claim.target == "pkg.core"
    }
    assert edges == {
        ("pkg.user", "pkg.core"),
        ("pkg.other", "pkg.core"),
        ("pkg.sub.deep", "pkg.core"),
    }


def test_a_package_init_imports_from_the_package_itself(tmp_path: Path) -> None:
    """In ``pkg/__init__.py`` the dot is ``pkg``; in ``pkg/mod.py`` it is also ``pkg``."""
    box = make_box(
        tmp_path,
        {
            "pkg/__init__.py": "from . import core\n",
            "pkg/core.py": "VALUE = 1\n",
            "pkg/sub/__init__.py": "from .leaf import VALUE\nfrom .. import core\n",
            "pkg/sub/leaf.py": "VALUE = 1\n",
        },
    )
    index, _ = knowledge.build(box)
    edges = {
        (claim.subject, claim.target)
        for claim in index.claims
        if claim.relation == "depends_on" and claim.subject.startswith("pkg")
    }
    assert edges == {
        ("pkg", "pkg.core"),
        ("pkg.sub", "pkg.sub.leaf"),
        ("pkg.sub", "pkg.core"),
        ("pkg.sub", "pkg"),  # `from .. import core` also reaches the package it names
    }


def test_a_decision_is_named_and_tied_only_to_the_files_it_names(tmp_path: Path) -> None:
    log = (
        "# Decisions\n\n"
        "## ADR-001. The value is set in one place\n\n"
        "**Accepted.** It lives in `a.py`; the example in `elsewhere.py` is not this project.\n\n"
        "## ADR-002. A principle, not a place\n\n"
        "**Accepted.** Nothing here names a file.\n"
    )
    box = make_box(tmp_path, {"docs/05-adr.md": log})
    index, _ = knowledge.build(box)
    decisions = {entity.id: entity for entity in index.entities if entity.kind == "decision"}
    assert set(decisions) == {"ADR-001", "ADR-002"}
    assert decisions["ADR-001"].title == "The value is set in one place"
    ties = [
        (claim.subject, claim.target, claim.evidence)
        for claim in index.claims
        if claim.relation == "described_in"
    ]
    assert ties == [("a", "ADR-001", "claim")]
    assert knowledge.impact(index, ("a.py",))["decisions"] == ["ADR-001"]
    assert knowledge.impact(index, ("b.py",))["decisions"] == []


def test_the_brief_and_the_one_line_say_where_the_decision_is(tmp_path: Path) -> None:
    box = make_box(
        tmp_path,
        {"docs/05-adr.md": "## ADR-001. One place for the value\n\nIt lives in `a.py`.\n"},
    )
    index, _ = knowledge.build(box)
    lines, _ = knowledge.brief(index, ("a.py",), box.project)
    assert any("decided in ADR-001 One place for the value" in line for line in lines)
    assert "decided in ADR-001" in knowledge.one_line(index, ("a.py",), 220)
    assert knowledge.one_line(index, ("b.py",), 220) == ""


def test_a_decision_log_that_changed_makes_its_ties_stale(tmp_path: Path) -> None:
    box = make_box(
        tmp_path, {"docs/05-adr.md": "## ADR-001. One place\n\nIt lives in `a.py`.\n"}
    )
    index, _ = knowledge.build(box)
    assert knowledge.stale(index, box.project) == ()
    (box.project / "docs" / "05-adr.md").write_text("## ADR-001. Moved\n", encoding="utf-8")
    assert [claim.target for claim in knowledge.stale(index, box.project)] == ["ADR-001"]


def _count_builds(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count how often a question made the graph build; the build itself runs as before."""
    calls: list[int] = []
    real = knowledge.build

    def counting(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(knowledge, "build", counting)
    return calls


def test_a_question_does_not_make_a_graph_nobody_asked_for(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    assert knowledge.current(box) is None
    assert knowledge.read(box) is None


def test_an_unchanged_tree_is_not_built_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    knowledge.build(box)
    calls = _count_builds(monkeypatch)
    assert knowledge.current(box) is not None
    assert knowledge.current(box) is not None
    assert calls == []


def test_a_module_added_after_the_build_is_in_the_next_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A changed source is caught by its digest; a new file has none, so the tree is compared."""
    box = make_box(tmp_path)
    knowledge.build(box)
    calls = _count_builds(monkeypatch)
    (box.project / "fresh.py").write_text("import a\n", encoding="utf-8")
    index = knowledge.current(box)
    assert index is not None
    assert "fresh" in {entity.id for entity in index.entities}
    assert ("fresh", "a") in {
        (claim.subject, claim.target) for claim in index.claims if claim.relation == "depends_on"
    }
    assert calls == [1]
    assert knowledge.current(box) is not None
    assert calls == [1]


def test_a_replay_build_is_read_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cutoff build is a measurement: rebuilding it would put the future back into the past."""
    box = make_box(tmp_path)
    knowledge.build(box, history_until=datetime(2026, 11, 24, tzinfo=UTC))
    calls = _count_builds(monkeypatch)
    (box.project / "fresh.py").write_text("import a\n", encoding="utf-8")
    index = knowledge.current(box)
    assert index is not None
    assert "fresh" not in {entity.id for entity in index.entities}
    assert calls == []


def test_two_builds_over_one_tree_are_one_answer(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    archive(box)
    first, _ = knowledge.build(box)
    second, _ = knowledge.build(box)
    assert first.digest == second.digest
    assert [item.json() for item in first.claims] == [item.json() for item in second.claims]


def test_the_history_cutoff_drops_the_change_and_everything_after_it(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    archive(box, address="t-probe/20261124T120000Z", when="2026-11-24T12:00:00Z")
    archive(box, address="t-probe/20261125T120000Z", when="2026-11-25T12:00:00Z")
    full, _ = knowledge.build(box)
    assert {claim.subject for claim in full.claims if claim.source == "archivum"} == {
        "t-probe/20261124T120000Z",
        "t-probe/20261125T120000Z",
    }
    cutoff = datetime(2026, 11, 25, 0, 0, tzinfo=UTC)
    cut, _ = knowledge.build(box, history_until=cutoff)
    assert {claim.subject for claim in cut.claims if claim.source == "archivum"} == {
        "t-probe/20261124T120000Z"
    }
    naive, _ = knowledge.build(box, history_until=cutoff.replace(tzinfo=None))
    assert naive.digest == cut.digest, "a naive cutoff is UTC, silently"


def test_a_sibling_attempt_is_not_history(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    archive(box, address="t-probe/20261124T120000Z", when="2026-11-24T12:00:00Z")
    archive(box, address="t-probe2/20261125T120000Z", when="2026-11-25T12:00:00Z")
    full, _ = knowledge.build(box)
    assert len([claim for claim in full.claims if claim.source == "archivum"]) == 2

    one, _ = knowledge.build(box, history_except=("t-probe2/20261125T120000Z",))
    assert {claim.subject for claim in one.claims if claim.source == "archivum"} == {
        "t-probe/20261124T120000Z"
    }

    none, _ = knowledge.build(
        box,
        history_except=("t-probe/20261124T120000Z", "t-probe2/20261125T120000Z"),
    )
    assert not [claim for claim in none.claims if claim.source == "archivum"]
    assert none.digest != full.digest, "what is left out changes the answer, visibly"


def test_the_cutoff_does_not_touch_declared_or_code_claims(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    archive(box)
    full, _ = knowledge.build(box)
    cut, _ = knowledge.build(box, history_until=datetime(2000, 1, 1, tzinfo=UTC))

    def kept(index: knowledge.Index) -> set[tuple[str, str, str, str]]:
        return {
            (claim.subject, claim.relation, claim.target, claim.source)
            for claim in index.claims
            if claim.source != "archivum"
        }

    assert kept(cut) == kept(full)
    assert cut.entity("a") is not None
    assert any(claim.relation == "implements" for claim in cut.claims)
    assert not [claim for claim in cut.claims if claim.source == "archivum"]


def test_the_digest_changes_when_the_cutoff_changes(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    archive(box, address="t-probe/20261124T120000Z", when="2026-11-24T12:00:00Z")
    archive(box, address="t-probe/20261125T120000Z", when="2026-11-25T12:00:00Z")
    early, _ = knowledge.build(
        box, history_until=datetime(2026, 11, 25, 0, 0, tzinfo=UTC)
    )
    late, _ = knowledge.build(box, history_until=datetime(2026, 11, 26, 0, 0, tzinfo=UTC))
    assert early.digest != late.digest
    assert len(early.claims) < len(late.claims)


def test_a_changed_source_makes_its_claims_stale(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    index, _ = knowledge.build(box)
    assert knowledge.stale(index, box.project) == ()
    (box.project / "a.py").write_text("value = 2\n", encoding="utf-8")
    changed = knowledge.stale(index, box.project)
    assert changed, "editing a source must be visible, not silently trusted"
    assert any(claim.path == "a.py" for claim in changed)
    lines = knowledge.render_status(index, box.project)
    assert any(line.startswith("stale: 1 claims") or "stale:" in line for line in lines)


def test_editng_the_declaration_makes_it_stale_too(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    index, _ = knowledge.build(box)
    (box.project / ".pantheon" / "knowledge.toml").write_text(
        MODEL + '\n[[entity]]\nid = "c"\nkind = "module"\ntitle = "C"\n', encoding="utf-8"
    )
    changed = knowledge.stale(index, box.project)
    assert any(claim.path == ".pantheon/knowledge.toml" for claim in changed)


def test_the_brief_says_what_happened_and_what_stands(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    archive(box)
    index, _ = knowledge.build(box)
    lines, payload = knowledge.brief(index, ("a.py",), box.project)
    text = "\n".join(lines)
    assert "Module A" in text
    assert "1 changes, latest 2026-11-24 t-probe" in text
    assert "set the value" in text
    assert payload["entities"] == ["a"]


def test_the_brief_for_unknown_paths_does_not_invent_a_relation(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    index, _ = knowledge.build(box)
    lines, payload = knowledge.brief(index, ("nowhere/x.py",), box.project)
    assert "nothing declared covers these paths" in "\n".join(lines)
    assert payload["entities"] == []


def test_the_brief_is_capped_and_counts_what_it_cut(tmp_path: Path) -> None:
    many = "".join(
        f'\n[[entity]]\nid = "m{number}"\nkind = "module"\n'
        f'title = "Module {number}"\npaths = ["a.py"]\n'
        for number in range(12)
    )
    declared = MODEL.replace('paths = ["a.py"]', "") + many
    box = make_box(tmp_path, {".pantheon/knowledge.toml": declared})
    index, _ = knowledge.build(box)
    lines, payload = knowledge.brief(index, ("a.py",), box.project)
    assert knowledge._chars(lines) <= knowledge.BRIEF_CHARS
    assert any("and 9 more entities" in line for line in lines)
    assert len(payload["entities"]) == 12


def test_a_requirement_naming_a_missing_check_is_a_gap(tmp_path: Path) -> None:
    box = make_box(
        tmp_path,
        {
            ".trajan/context.toml": CONTEXT.replace('["tests"]', '["tests", "smoke"]'),
            ".trajan/policy.toml": POLICY,
        },
    )
    index, _ = knowledge.build(box)
    kinds = {(gap.kind, gap.subject) for gap in index.gaps}
    assert ("missing-check", "smoke") in kinds
    assert ("checked_by", "smoke") not in kinds


def test_a_requirement_linked_to_a_real_check_is_not_a_gap(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".trajan/context.toml": CONTEXT, ".trajan/policy.toml": POLICY})
    index, _ = knowledge.build(box)
    assert all(gap.kind != "missing-check" for gap in index.gaps)


def test_an_import_cycle_is_a_gap(tmp_path: Path) -> None:
    files = {
        "a.py": "from b import other\nvalue = 1\n",
        "b.py": "from a import value\nother = 2\n",
    }
    box = make_box(tmp_path, files)
    index, _ = knowledge.build(box)
    cycles = [gap for gap in index.gaps if gap.kind == "cycle"]
    assert cycles
    assert "cycle" in cycles[0].detail


def test_a_declared_module_that_is_not_there_is_a_gap(tmp_path: Path) -> None:
    box = make_box(
        tmp_path,
        {
            ".pantheon/knowledge.toml": MODEL.replace(
                'paths = ["a.py"]', 'paths = ["ghost.py"]'
            )
        },
    )
    index, _ = knowledge.build(box)
    gaps = {(gap.kind, gap.subject) for gap in index.gaps}
    assert ("missing-entity", "a") in gaps


def test_the_architecture_model_adds_layers_as_intent(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/architecture.toml": MODEL_ARCH})
    index, _ = knowledge.build(box)
    part_of = [claim for claim in index.claims if claim.relation == "part_of"]
    assert part_of and part_of[0].target == "core"
    assert part_of[0].evidence == "intent"


def test_impact_lists_who_imports_what(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    index, _ = knowledge.build(box)
    answer = knowledge.impact(index, ("a.py",))
    assert answer["dependants"] == ["b"]
    assert "a" in answer["entities"]


def test_the_counts_never_add_up_a_claim_to_a_fact(tmp_path: Path) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    index, _ = knowledge.build(box)
    counts = index.counts()
    assert counts["facts"] + counts["intents"] + counts["asserted"] == counts["claims"]


def test_the_cli_builds_and_answers(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    box = make_box(tmp_path, {".pantheon/knowledge.toml": MODEL})
    archive(box)
    root = tmp_path / "castra"
    assert main(["--castra", str(root), "know", "build", box.name]) == 0
    built = capsys.readouterr().out
    assert "entities" in built
    assert main(["--castra", str(root), "know", "brief", box.name, "a.py"]) == 0
    brief = capsys.readouterr().out
    assert "KNOWLEDGE" in brief
    assert main(["--castra", str(root), "know", "impact", box.name, "a.py", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dependants"] == ["b"]


def test_the_cli_says_when_nothing_was_built(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    root = tmp_path / "castra"
    assert main(["--castra", str(root), "know", "status", box.name]) == 0
    assert "nothing built yet" in capsys.readouterr().out
    assert main(["--castra", str(root), "know", "brief", box.name, "a.py"]) == 2
    assert "nothing built yet" in capsys.readouterr().out


def test_a_promise_is_reached_through_the_component(tmp_path: Path) -> None:
    declared = """\
schema_version = 1

[project]
name = "probe"

[[entity]]
id = "core"
kind = "component"
title = "Core"
paths = ["a.py"]

[[entity]]
id = "a"
kind = "module"
title = "Module A"
paths = ["a.py"]

[[relation]]
type = "part_of"
from = "a"
to = "core"

[[relation]]
type = "implements"
from = "core"
to = "R1"
"""
    files = {
        ".pantheon/knowledge.toml": declared,
        ".trajan/context.toml": CONTEXT,
        ".trajan/policy.toml": POLICY,
    }
    box = make_box(tmp_path, files)
    index, _ = knowledge.build(box)
    answer = knowledge.impact(index, ("a.py",))
    assert answer["requirements"] == ["R1"]


def test_an_unknown_relation_type_is_an_error(tmp_path: Path) -> None:
    broken = MODEL + '\n[[relation]]\ntype = "describes"\nfrom = "a"\nto = "ghost"\n'
    box = make_box(tmp_path, {".pantheon/knowledge.toml": broken})
    with pytest.raises(boxes.HarnessError, match="relation type"):
        knowledge.build(box)


def test_a_declared_relation_to_nowhere_is_a_gap(tmp_path: Path) -> None:
    dangling = MODEL + '\n[[relation]]\ntype = "described_in"\nfrom = "a"\nto = "ghost"\n'
    box = make_box(tmp_path, {".pantheon/knowledge.toml": dangling})
    index, _ = knowledge.build(box)
    assert any(gap.kind == "dangling" and gap.subject == "ghost" for gap in index.gaps)


def test_a_scope_question_finds_the_module_behind_it(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    archive(box)
    index, _ = knowledge.build(box)
    answer = knowledge.impact(index, ("*.py",))
    assert "a" in answer["entities"]
    line = knowledge.one_line(index, ("*.py",))
    assert line and "changes" in line


def test_the_one_line_names_the_promise_and_stays_short(tmp_path: Path) -> None:
    files = {".pantheon/knowledge.toml": MODEL, ".trajan/context.toml": CONTEXT}
    files[".trajan/policy.toml"] = POLICY
    box = make_box(tmp_path, files)
    archive(box)
    index, _ = knowledge.build(box)
    line = knowledge.one_line(index, ("a.py",))
    assert "Module A" in line
    assert "serves R1" in line
    assert len(line) <= 170


def test_the_context_pack_carries_the_line_and_records_it(tmp_path: Path) -> None:
    files = {".pantheon/knowledge.toml": MODEL, ".trajan/context.toml": CONTEXT}
    files[".trajan/policy.toml"] = POLICY
    box = make_box(tmp_path, files)
    archive(box)
    knowledge.build(box)
    pack = context.build(box, "t-next", ("a.py",))
    text = "\n".join(pack.lines)
    assert "knowledge: " in text
    assert "Module A" in text
    assert pack.knowledge_digest
    assert pack.json()["knowledge"] == {"line": pack.knowledge, "digest": pack.knowledge_digest}
    assert context._chars(pack.lines) <= pack.limit


def test_a_pack_without_a_built_index_says_nothing_about_knowledge(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    pack = context.build(box, "t-next", ("a.py",))
    assert "knowledge:" not in "\n".join(pack.lines)
    assert pack.json()["knowledge"] is None


def _snapshot(root: Path) -> dict[str, tuple[int, int]]:
    """Every file under a tree, by size and modification time: what a dry run must not move."""
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_a_draft_is_built_against_the_code_and_nothing_is_written(tmp_path: Path) -> None:
    """The architect's dry run: gaps and warnings of the draft; the box and project unmoved."""
    box = make_box(tmp_path)
    knowledge.build(box)
    draft = tmp_path / "desk" / "knowledge.toml"
    write(draft.parent, {"knowledge.toml": MODEL})
    before_box, before_project = _snapshot(box.root), _snapshot(box.project)
    official = knowledge.read(box)
    drafted = knowledge.draft(box, draft)
    assert _snapshot(box.root) == before_box and _snapshot(box.project) == before_project
    assert official is not None and official.declared is None
    assert drafted.declared is not None and drafted.project == "probe"
    assert any(
        claim.relation == "implements" and claim.evidence == "intent" for claim in drafted.claims
    )
    assert knowledge.read(box) == official


def test_a_broken_draft_is_refused_in_the_same_words_as_a_declaration(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    draft = tmp_path / "desk" / "knowledge.toml"
    write(draft.parent, {"knowledge.toml": MODEL + "\n[[edge]]\n"})
    with pytest.raises(boxes.HarnessError, match="unknown key"):
        knowledge.draft(box, draft)
    with pytest.raises(boxes.HarnessError, match="no draft"):
        knowledge.draft(box, tmp_path / "missing.toml")


def test_know_build_draft_says_nothing_was_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    draft = tmp_path / "desk" / "knowledge.toml"
    write(draft.parent, {"knowledge.toml": MODEL})
    root = box.root.parent
    knowledge.build(box)  # a box that has built once; its archive index (a cache) exists
    before = _snapshot(box.root)
    assert main(["--castra", str(root), "know", "build", box.name, "--draft", str(draft)]) == 0
    out = capsys.readouterr().out
    assert "nothing written" in out and "gaps" in out
    assert _snapshot(box.root) == before
