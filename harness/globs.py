"""The one dialect of path patterns: what a declared path means, for every part that reads one.

Caesar's gate, the contours' ``when_paths``, the campaign's kinds and the context pack all
match a project path against a declared pattern; they share this rule so a pattern means the
same thing wherever it is written. It imports nothing from the package.
"""

from __future__ import annotations

import fnmatch


def matches(pattern: str, path: str) -> bool:
    """Does ``path`` fall under ``pattern``? ``**`` crosses directories, ``*`` does not.

    A pattern is matched against the whole relative path, not against its tail: ``*.py``
    covers the top level and nothing else, ``**/*.py`` covers every directory. An allow-list
    that silently matched deeper than it was written would be a wider contract than the one
    somebody reviewed.
    """
    return _match(pattern.split("/"), path.split("/"))


def _match(patterns: list[str], parts: list[str]) -> bool:
    if not patterns:
        return not parts
    head, rest = patterns[0], patterns[1:]
    if head == "**":
        return any(_match(rest, parts[index:]) for index in range(len(parts) + 1))
    if not parts:
        return False
    return fnmatch.fnmatchcase(parts[0], head) and _match(rest, parts[1:])
