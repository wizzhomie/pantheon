"""The graph is checked against the tree it describes, by a method that shares none of its code.

A graph that says "no gaps" while missing half of the imports is worse than no graph: nobody
looks twice. This test builds the graph of this repository and compares the import edges with
what a second reader finds: the text of the files read with a regular expression (strings
blanked, so code kept inside a string is not an import) and names resolved against the files on
disk, not against the graph's own list of modules. Any difference is a bug in one of the two.
"""

from __future__ import annotations

import io
import re
import tokenize
from pathlib import Path

from harness import box as boxes
from harness import knowledge

ROOT = Path(__file__).resolve().parent.parent

FROM = re.compile(r"^[ \t]*from[ \t]+(\.*)([\w.]*)[ \t]+import[ \t]+(\([^)]*\)|[^\n]*)", re.M)
IMPORT = re.compile(r"^[ \t]*import[ \t]+([\w.]+(?:[ \t]*,[ \t]*[\w.]+)*)", re.M)


def _blank_strings(text: str) -> str:
    """The same text with every string literal replaced by spaces, line breaks kept."""
    lines = text.split("\n")
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type != tokenize.STRING:
                continue
            (first, start), (last, end) = token.start, token.end
            for number in range(first, last + 1):
                line = lines[number - 1]
                left = start if number == first else 0
                right = end if number == last else len(line)
                lines[number - 1] = line[:left] + " " * (right - left) + line[right:]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return text
    return "\n".join(lines)


def _modules_on_disk(root: Path) -> dict[str, tuple[Path, bool]]:
    found: dict[str, tuple[Path, bool]] = {}
    for path in root.rglob("*.py"):
        # A box's scratch keeps symlinks into a working copy that is gone by now; a dangling
        # link is not a module on disk, and reading it would be a FileNotFoundError, not a fact.
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        parts = list(relative.with_suffix("").parts)
        package = parts[-1] == "__init__"
        if package:
            parts = parts[:-1]
        if parts:
            found[".".join(parts)] = (path, package)
    return found


def _edges_on_disk(root: Path) -> set[tuple[str, str]]:
    modules = _modules_on_disk(root)

    def resolve(name: str) -> str | None:
        parts = name.split(".")
        for size in range(len(parts), 0, -1):
            if ".".join(parts[:size]) in modules:
                return ".".join(parts[:size])
        return None

    edges: set[tuple[str, str]] = set()
    for module, (path, package) in modules.items():
        text = _blank_strings(path.read_text(encoding="utf-8", errors="replace"))
        home = module.split(".") if package else module.split(".")[:-1]
        for match in FROM.finditer(text):
            dots, base, names = match.groups()
            if dots:
                anchor = home[: max(len(home) - (len(dots) - 1), 0)]
                full = ".".join([*anchor, *([base] if base else [])])
            else:
                full = base
            for raw in re.split(r"[,\s()]+", names):
                if raw and raw != "as":
                    target = resolve(f"{full}.{raw}" if full else raw)
                    if target:
                        edges.add((module, target))
            target = resolve(full) if full else None
            if target:
                edges.add((module, target))
        for match in IMPORT.finditer(text):
            for name in re.split(r"[,\s]+", match.group(1)):
                target = resolve(name)
                if target:
                    edges.add((module, target))
    return {(source, target) for source, target in edges if source != target}


def test_the_graph_of_this_repository_agrees_with_its_files(tmp_path: Path) -> None:
    box = boxes.new_box(tmp_path / "castra", ROOT)
    index, _ = knowledge.build(box)
    known = {entity.id for entity in index.entities if entity.kind == "module"}
    graph = {
        (claim.subject, claim.target) for claim in index.claims if claim.relation == "depends_on"
    }
    truth = {
        (source, target)
        for source, target in _edges_on_disk(ROOT)
        if source in known and target in known
    }
    assert len(graph) > 100, "the graph is nearly empty: the audit would agree with nothing"
    assert sorted(truth - graph) == [], "imports the files have and the graph lacks"
    assert sorted(graph - truth) == [], "imports the graph states and the files do not have"
    assert known <= set(_modules_on_disk(ROOT)), "a module in the graph that is not on disk"
