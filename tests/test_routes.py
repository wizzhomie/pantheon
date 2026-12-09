"""ADR-103: the box declares executor routes, the orchestrator picks one per task.

And the Claude route itself: a subscription call in a throwaway copy, its change read by git.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from harness import augustus, executor
from harness import box as boxes
from harness.executors import claude

PASSING = """\
name = "probe"

[[checks]]
id = "smoke"
argv = ["python", "-c", "print('ok')"]
purpose = "a check that always passes"
"""

TASK = """\
schema_version = 1
id = "t-1"
goal = "change the app value"
kind = "bugfix"
paths = ["src/**"]
expected = "the value is two"

[budget]
max_cents = 5
max_seconds = 60

[contract]
symptom = "the value is one"
visible = "src/app.py says value = 2"
boundaries = "src/**"
missing = ""
"""

def git(project: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(project), *args], capture_output=True, text=True, check=True
    )
    return done.stdout


def make_box(tmp_path: Path) -> tuple[Path, boxes.Box]:
    project = tmp_path / "probe"
    (project / "src").mkdir(parents=True)
    (project / "src" / "app.py").write_text("value = 1\n", encoding="utf-8")
    (project / ".trajan").mkdir()
    (project / ".trajan" / "policy.toml").write_text(PASSING, encoding="utf-8")
    git(project, "init", "-q")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    return project, boxes.new_box(tmp_path / "castra", project)


def write_task(tmp_path: Path, text: str = TASK) -> Path:
    path = tmp_path / "t-1.toml"
    path.write_text(text, encoding="utf-8")
    return path


def fake_executor(tmp_path: Path, body: str, name: str = "fake-executor.py") -> Path:
    script = tmp_path / name
    script.write_text("#!/usr/bin/env python3\nimport json, sys, time\n" + body, encoding="utf-8")
    script.chmod(0o755)
    return script


ANSWER = """\
request = json.load(sys.stdin)
print(json.dumps({
    "patch": "--- a/src/app.py\\n+++ b/src/app.py\\n@@ -1 +1 @@\\n-value = 1\\n+value = 2\\n",
    "model": "fake-model",
    "usage": {"prompt_tokens": 123, "completion_tokens": 45, "cost_cents": 0.5},
    "notes": ["a fake executor"],
}))
"""


ROUTES = """\
schema_version = 1
command = "{api}"
model = "deepseek-flash"
max_seconds = 30
route = "sonnet"

[models.bugfix]
model = "deepseek-pro"

[routes.sonnet]
command = "{sub}"
model = "claude-sonnet-5-5"
billing = "subscription"
note = "the default: everyday work"

[routes.deepseek]
command = "{api}"
model = "deepseek-flash"
price_in = 0.1
price_out = 0.4
note = "paid per call"
"""


def routed_box(tmp_path: Path) -> tuple[boxes.Box, Path, Path]:
    _project, box = make_box(tmp_path)
    api = fake_executor(tmp_path, ANSWER, "api.py")
    sub = fake_executor(tmp_path, ANSWER, "sub.py")
    (box.root / "persona" / "executor.toml").write_text(
        ROUTES.format(api=api, sub=sub), encoding="utf-8"
    )
    return box, api, sub


def with_route(name: str) -> str:
    return TASK.replace('kind = "bugfix"', f'kind = "bugfix"\nroute = "{name}"')


def test_a_task_without_a_route_takes_the_box_default(tmp_path: Path) -> None:
    box, _api, sub = routed_box(tmp_path)
    config = executor.read_config(box.root / "persona" / "executor.toml")
    task = augustus.read_task(write_task(tmp_path))

    chosen = executor.for_task(config, task)

    assert chosen.command == (str(sub),)
    assert chosen.billing == "subscription"
    assert chosen.route_choice == "route sonnet, the box's default"
    model, why = executor.model_for(chosen, task.kind)
    assert model is not None and model.model == "claude-sonnet-5-5", "the kind table yields"
    assert why == "route sonnet, the box's default"
    assert executor.for_task(chosen, task) is chosen, "applying twice changes nothing"


def test_the_task_names_its_route_and_the_record_says_so(tmp_path: Path) -> None:
    box, api, _sub = routed_box(tmp_path)
    config = executor.read_config(box.root / "persona" / "executor.toml")
    task = augustus.read_task(write_task(tmp_path, with_route("deepseek")))
    assert task.route == "deepseek"

    proposal = executor.propose(config, task, box)

    request = json.loads(
        (box.root / "tabularium" / "t-1" / "proposal-1" / "request.json").read_text()
    )
    assert request["model"] == "deepseek-flash"
    assert proposal.model_choice == "route deepseek, named by the task"
    assert executor.for_task(config, task).command == (str(api),)


def test_a_route_the_box_does_not_declare_is_refused_with_the_list(tmp_path: Path) -> None:
    box, _api, _sub = routed_box(tmp_path)
    config = executor.read_config(box.root / "persona" / "executor.toml")
    task = augustus.read_task(write_task(tmp_path, with_route("gpt")))

    with pytest.raises(boxes.HarnessError, match="declares only deepseek, sonnet"):
        executor.for_task(config, task)


def test_the_routes_are_read_strictly(tmp_path: Path) -> None:
    box, _api, _sub = routed_box(tmp_path)
    path = box.root / "persona" / "executor.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('route = "sonnet"', 'route = "opus"'), encoding="utf-8")
    with pytest.raises(boxes.HarnessError, match="not one of the declared routes"):
        executor.read_config(path)
    path.write_text(text.replace('billing = "subscription"', 'billing = "free"'), encoding="utf-8")
    with pytest.raises(boxes.HarnessError, match="billing must be one of"):
        executor.read_config(path)
    path.write_text(text.replace("price_out = 0.4\n", ""), encoding="utf-8")
    with pytest.raises(boxes.HarnessError, match="one half of a rate"):
        executor.read_config(path)


def test_the_routes_read_as_lines_for_the_orchestrator(tmp_path: Path) -> None:
    box, _api, _sub = routed_box(tmp_path)
    config = executor.read_config(box.root / "persona" / "executor.toml")
    assert executor.describe_routes(config) == [
        "deepseek: deepseek-flash, API, money — paid per call",
        "sonnet (default): claude-sonnet-5-5, subscription, tokens — the default: everyday work",
    ]


FAKE_CLAUDE = """\
#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
log = os.environ.get("TMPDIR", "/tmp") + "/claude-args.json"
json.dump({"args": args, "cwd": os.getcwd(), "env": sorted(os.environ)}, open(log, "w"))
mode = open(os.path.join(os.path.dirname(__file__), "mode")).read().strip()
if mode == "edit":
    open("src/app.py", "w").write("value = 2\\n")
    open("src/new.py", "w").write("x = 1\\n")
key = "none" if mode != "key" else "ANTHROPIC_API_KEY"
print(json.dumps({"type": "system", "subtype": "init", "apiKeySource": key}))
print(json.dumps({"type": "result", "is_error": False,
    "result": "DONE" if mode == "done" else "changed app",
    "total_cost_usd": 0.0123,
    "usage": {"input_tokens": 10, "cache_creation_input_tokens": 90,
              "cache_read_input_tokens": 500, "output_tokens": 40}}))
"""

FAKE_SUDO = """\
#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
cut = args.index("--")
os.chdir(args[args.index("-D") + 1])
os.execv(args[cut + 1], args[cut + 1:])
"""


def run_claude(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> tuple[int, dict[str, object], dict[str, object]]:
    project, box = make_box(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    for name, body in (("claude", FAKE_CLAUDE), ("sudo", FAKE_SUDO)):
        (tools / name).write_text(body, encoding="utf-8")
        (tools / name).chmod(0o755)
    (tools / "mode").write_text(mode, encoding="utf-8")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-pass")
    request = {
        "task": {"id": "t-1", "goal": "make it two", "kind": "bugfix", "paths": ["src/**"]},
        "box": {"name": "probe", "root": str(box.root)},
        "project": {"path": str(project)},
        "limits": {"max_seconds": 30},
        "model": "claude-sonnet-5-5",
        "record": {"directory": str(tmp_path / "proposal-1")},
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(request)))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    area = tmp_path / "area"
    code = claude.main(
        [
            "--run-as",
            "agent",
            "--area",
            str(area),
            "--claude",
            str(tools / "claude"),
            "--sudo",
            str(tools / "sudo"),
        ]
    )
    called = json.loads((tmp_path / "claude-args.json").read_text())
    assert list(area.iterdir()) == [], "the copy is removed after the call"
    assert git_clean(project), "the project itself is never touched"
    return code, json.loads(out.getvalue()), called


def git_clean(project: Path) -> bool:
    return (project / "src" / "app.py").read_text() == "value = 1\n"


def test_the_claude_route_reads_the_change_from_its_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, answer, called = run_claude(tmp_path, monkeypatch, "edit")

    assert code == 0
    patch = str(answer["patch"])
    assert "+value = 2" in patch and "src/new.py" in patch, "new files are part of the change"
    assert answer["billing_status"] == "not_billed"
    assert answer["usage"] == {"prompt_tokens": 100, "completion_tokens": 40}
    notes = answer["notes"]
    assert isinstance(notes, list) and any("cache read 500" in str(note) for note in notes)
    args = called["args"]
    assert isinstance(args, list)
    assert args[args.index("--tools") + 1] == "Read,Glob,Grep,Edit,Write"
    assert "--strict-mcp-config" in args and "Bash" not in " ".join(args)
    assert str(called["cwd"]).startswith(str(tmp_path / "area"))
    environment = called["env"]
    assert isinstance(environment, list)
    assert "ANTHROPIC_API_KEY" not in environment, "a key never reaches the child"


def test_the_claude_route_says_done_when_nothing_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, answer, _called = run_claude(tmp_path, monkeypatch, "done")
    assert code == 0
    assert answer["done"] is True and "patch" not in answer


def test_a_call_not_paid_by_the_login_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, answer, _called = run_claude(tmp_path, monkeypatch, "key")
    assert code == 1
    assert "did not go on the subscription" in str(answer["error"])
