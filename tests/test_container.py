"""The container: pinned image, read-only project, a lifecycle that says what it is.

Docker is faked here (see conftest): these tests are about the compose file the box writes,
the mounts it declares, and the honest difference between "started" and "did not start".
"""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from harness import box as boxes
from harness import container
from harness.cli import main

IMAGE = "nousresearch/hermes-agent@sha256:" + "3e9f" * 16
TASK = (
    'schema_version = 1\nid = "t-1"\ngoal = "x"\nkind = "docs"\n'
    'paths = ["docs/**"]\nexpected = "y"\n'
)


def make_box(tmp_path: Path) -> boxes.Box:
    project = tmp_path / "probe"
    (project / ".trajan").mkdir(parents=True)
    (project / ".trajan" / "policy.toml").write_text('name = "probe"\n', encoding="utf-8")
    return boxes.new_box(tmp_path / "castra", project)


def docker_log(tmp_path: Path) -> list[str]:
    path = tmp_path / "docker.log"
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def test_the_compose_file_declares_the_mounts_and_the_limit(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    text = container.render_compose(box, IMAGE)
    assert IMAGE in text
    assert f"{box.project.as_posix()}:/work/project:ro" in text
    assert f"{(box.root / 'cella').as_posix()}:/opt/data" in text
    assert f"{(box.root / 'tabularium').as_posix()}:/work/tabularium:ro" in text
    assert f"{(box.root / 'desk').as_posix()}:/work/desk" in text
    assert (container.REPO / "harness").as_posix() + ":/work/harness:ro" in text
    assert (container.REPO / "docs").as_posix() + ":/work/docs:ro" in text
    assert (container.REPO / "trajan").as_posix() + ":/work/trajan:ro" in text
    assert container.MEMORY_LIMIT == "1g" and box.mem_limit == "1g"
    assert f"mem_limit: {box.mem_limit}" in text
    assert 'command: ["gateway", "run"]' in text
    assert f"HERMES_UID={os.getuid()}" in text and f"HERMES_GID={os.getgid()}" in text
    assert "HERMES_WRITE_SAFE_ROOT=/opt/data:/work/desk" in text
    assert "DEEPSEEK_API_KEY" not in text and "user:" not in text and "sleep" not in text


def test_the_compose_file_takes_the_kernel_rights_away(tmp_path: Path) -> None:
    """A box reads a read-only tree and writes two directories: it needs no capability.

    The three keys are the lock, not a promise: ``cap_drop: ALL`` takes them away,
    ``no-new-privileges`` keeps a setuid binary from giving them back, and ``pids_limit``
    stops a checking script that forks in a loop from taking the host with it.
    """
    box = make_box(tmp_path)
    text = container.render_compose(box, IMAGE)
    assert "    cap_drop:\n      - ALL\n" in text
    caps = "    cap_add:\n      - SETUID\n      - SETGID\n      - CHOWN\n      - DAC_OVERRIDE\n"
    assert caps in text
    assert '    security_opt:\n      - "no-new-privileges:true"\n' in text
    assert f"    pids_limit: {container.PIDS_LIMIT}\n" in text
    assert container.PIDS_LIMIT >= 64


def test_a_box_that_declares_more_memory_carries_it_into_compose(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    declared = replace(box, mem_limit="3g")
    text = container.render_compose(declared, IMAGE)
    assert "mem_limit: 3g" in text
    assert boxes.render_box(declared).count('mem_limit = "3g"') == 1
    declared.file.write_text(boxes.render_box(declared), encoding="utf-8")
    assert boxes.read_box(declared.file).mem_limit == "3g"


def test_a_memory_size_that_is_not_a_size_is_refused() -> None:
    for value in ("lots", "1 gb", "-1g", "1x", ""):
        with pytest.raises(boxes.HarnessError, match="is not a size"):
            boxes.check_mem_limit(value)
    assert boxes.check_mem_limit("512m") == "512m"
    assert boxes.check_mem_limit(" 3G ") == "3g"


def test_up_needs_an_image_and_says_where_to_pin_one(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    with pytest.raises(boxes.HarnessError, match="no image"):
        container.up(box)
    assert docker_log(tmp_path) == []


def test_up_pins_the_image_writes_compose_and_reports_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv(
        "FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n  Model:        deepseek-flash\n"
    )
    result = container.up(box, IMAGE)
    assert result.running
    assert result.agent is not None and result.agent.running
    assert "gateway up" in result.line and "model deepseek-flash" in result.line
    assert tomllib.loads(box.file.read_text())["image"] == IMAGE
    assert IMAGE in box.compose.read_text()
    log = docker_log(tmp_path)
    assert any("compose" in line and "up -d" in line for line in log), log
    assert any("-p pantheon-probe" in line for line in log), log
    assert any("config set model.provider deepseek" in line for line in log), log
    assert any("config set approvals.single_query_mode approve" in line for line in log), log
    assert any("config set approvals.unattended_mode approve" in line for line in log), log


def test_up_installs_what_the_checks_need_and_the_image_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fresh container must not be a new environment: the box installs what its checks need."""
    box = make_box(tmp_path)
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    monkeypatch.setenv("FAKE_DOCKER_MISSING", "less")
    assert container.up(box, IMAGE).running
    log = docker_log(tmp_path)
    assert any("command -v less" in line for line in log), log
    assert any("apt-get install -y -qq less" in line for line in log), log


def test_up_that_cannot_install_what_the_checks_need_is_not_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    monkeypatch.setenv("FAKE_DOCKER_MISSING", "less")
    monkeypatch.setenv("FAKE_DOCKER_INSTALL_FAIL", "1")
    with pytest.raises(boxes.HarnessError, match="Unable to locate"):
        container.up(box, IMAGE)


def test_up_that_does_not_produce_a_running_container_is_not_success(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    box = make_box(tmp_path)
    assert main(["--castra", str(box.root.parent), "up", "probe", "--image", IMAGE]) == 2
    assert "did not come up" in capsys.readouterr().err


def test_down_removes_the_container_and_says_so(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    box.compose.write_text(container.render_compose(box, IMAGE), encoding="utf-8")
    result = container.down(box)
    assert not result.running
    assert "no container yet" in result.detail
    assert any("down --remove-orphans" in line for line in docker_log(tmp_path))


def test_down_on_a_box_without_a_service_does_nothing(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    result = container.down(box)
    assert "nothing to stop" in result.detail
    assert docker_log(tmp_path) == []


def test_status_shows_the_container_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv(
        "FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n  Model:        deepseek-flash\n"
    )
    container.up(box, IMAGE)
    capsys.readouterr()
    assert main(["--castra", str(box.root.parent), "status", "probe", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["container"]["running"] is True
    assert payload["container"]["image"] == IMAGE
    assert main(["--castra", str(box.root.parent), "status", "probe"]) == 0
    text = capsys.readouterr().out
    assert "container  running" in text and "agent      gateway up" in text


def test_without_docker_the_answer_is_a_reason_not_a_fake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = make_box(tmp_path)
    monkeypatch.setenv("PANTHEON_DOCKER", str(tmp_path / "gone"))
    with pytest.raises(boxes.HarnessError, match="docker is not usable"):
        container.up(box, IMAGE)
    facts = container.state(box)
    assert not facts.running and "cannot be inspected" in facts.detail


def test_the_box_carries_its_agent_profile(tmp_path: Path) -> None:
    box = make_box(tmp_path)
    soul = box.root / "persona" / "SOUL.md"
    assert soul.is_file()
    assert "Augustus" in soul.read_text()
    architect = box.root / "persona" / "AURELIUS.md"
    assert architect.is_file()
    assert "Aurelius" in architect.read_text()


def test_up_seeds_the_agent_home_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    box = make_box(tmp_path)
    container.up(box, IMAGE)
    assert (box.root / "cella" / "SOUL.md").is_file()
    log = (tmp_path / "docker.log").read_text(encoding="utf-8")
    # The seed runs as root on purpose: the image refuses `--user` at boot, and the home
    # still belongs to the caller because compose carries HERMES_UID/HERMES_GID and the
    # image remaps what it writes. A `-u` here is the old attempt at the same thing.
    assert "run --rm --no-deps -T --entrypoint /opt/hermes/.venv/bin/hermes augustus" in log
    assert "config set compression.threshold 0.3" in log
    assert "config set compression.threshold_tokens 150000" in log
    seeds = [line for line in log.splitlines() if "config set" in line]
    assert seeds and all(" -u " not in line for line in seeds), seeds
    assert f"HERMES_UID={os.getuid()}" in (box.root / "compose.yaml").read_text(encoding="utf-8")
    state = box.root / "cella" / "SOUL.md"
    state.write_text("edited by the owner", encoding="utf-8")
    (box.root / "cella" / "config.yaml").write_text("model: fake\n", encoding="utf-8")
    model_sets = log.count("config set model.")
    container.up(box, IMAGE)
    assert state.read_text() == "edited by the owner"
    # The home is seeded once; the approvals are re-asserted on every up on purpose — a
    # recreated container must not come back quieter than the owner asked for.
    again = (tmp_path / "docker.log").read_text(encoding="utf-8").count("config set model.")
    assert again == model_sets


def test_up_gives_the_architect_his_own_home_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    box = make_box(tmp_path)
    container.up(box, IMAGE)
    soul = box.root / "cella" / "profiles" / "aurelius" / "SOUL.md"
    assert soul.is_file()
    assert "Aurelius" in soul.read_text()
    log = (tmp_path / "docker.log").read_text(encoding="utf-8")
    assert "profile create aurelius" in log
    # The architect's home gets the same approvals as the box's own agent (ADR-064, ADR-066).
    assert "--profile aurelius config set approvals.single_query_mode approve" in log
    soul.write_text("edited by the owner", encoding="utf-8")
    (box.root / "cella" / "config.yaml").write_text("model: fake\n", encoding="utf-8")
    container.up(box, IMAGE)
    assert soul.read_text() == "edited by the owner"
    again = (tmp_path / "docker.log").read_text(encoding="utf-8")
    assert again.count("profile create aurelius") == 1


def test_every_named_role_has_his_own_home_and_his_own_rights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    box = make_box(tmp_path)
    container.up(box, IMAGE)
    log = (tmp_path / "docker.log").read_text(encoding="utf-8")
    for role in ("aurelius", "explorator", "censor"):
        home = box.root / "cella" / "profiles" / role
        assert (home / "SOUL.md").is_file(), role
        assert (home / "hooks" / "guard-write.py").is_file(), role
    assert "Explorator" in (box.root / "persona" / "EXPLORATOR.md").read_text()
    assert "Censor" in (box.root / "persona" / "CENSOR.md").read_text()
    # The reproducer and the architect read by running commands; the censor must not have them.
    for role in ("explorator", "aurelius"):
        line = [ln for ln in log.splitlines() if f"profile {role} tools disable" in ln]
        assert line and "terminal" not in line[0].split(), line
        assert "--allow-shell" in (
            box.root / "cella" / "profiles" / role / "config.yaml"
        ).read_text()
    censor = [ln for ln in log.splitlines() if "profile censor tools disable" in ln]
    assert censor and "terminal" in censor[0].split(), censor
    assert "--allow-shell" not in (
        box.root / "cella" / "profiles" / "censor" / "config.yaml"
    ).read_text()


def test_the_architect_has_a_lock_not_a_promise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    box = make_box(tmp_path)
    container.up(box, IMAGE)
    home = box.root / "cella" / "profiles" / "aurelius"
    guard = home / "hooks" / "guard-write.py"
    assert guard.is_file()
    assert "does not write outside his own home" in guard.read_text()
    assert "Secrets are closed" in guard.read_text()
    config = home / "config.yaml"
    text = config.read_text(encoding="utf-8")
    assert "pre_tool_call" in text and "guard-write.py" in text
    assert "hooks_auto_accept: true" in text
    log = (tmp_path / "docker.log").read_text(encoding="utf-8")
    # The owner's decision (2026-11-30): the architect reads everything, so the shell is his; the
    # read-only mounts keep him from writing the project, and the guard keeps him in his home.
    assert "--profile aurelius tools disable terminal code_execution" not in log
    assert "--allow-shell" in config.read_text(encoding="utf-8")
    # The web stays his: he looks things up while the architecture is discussed.
    disabled = [line.split() for line in log.splitlines() if "tools disable" in line]
    assert disabled
    assert "web" not in disabled[0] and "file" not in disabled[0], disabled
    container.up(box, IMAGE)
    again = config.read_text(encoding="utf-8")
    assert again.count("pre_tool_call") == 1


def test_the_architect_gets_a_living_document_that_up_does_not_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    box = make_box(tmp_path)
    container.up(box, IMAGE)
    living = box.root / "cella" / "profiles" / "aurelius" / "ARCHITECTURE.md"
    assert living.is_file()
    assert "living document" in living.read_text(encoding="utf-8").lower()
    # His document, not the box's: a template that rewrote itself would erase his text every up.
    living.write_text("# разговор\n\n- 2026-11-30 — этажи приняты\n", encoding="utf-8")
    container.up(box, IMAGE)
    assert "этажи приняты" in living.read_text(encoding="utf-8")


def test_the_architect_hook_line_is_kept_current_when_his_rights_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setenv("FAKE_DOCKER_AGENT", "  Gateway:      ✓ running\n")
    box = make_box(tmp_path)
    container.up(box, IMAGE)
    config = box.root / "cella" / "profiles" / "aurelius" / "config.yaml"
    text = config.read_text(encoding="utf-8")
    assert "guard-write.py" in text
    # A hook written by an earlier `up`, when the architect had no shell: the flag must be added,
    # not left behind, or the lock would outlive the decision that changed it.
    stale = text.replace(" --allow-shell", "")
    config.write_text(stale, encoding="utf-8")
    container.up(box, IMAGE)
    assert "--allow-shell" in config.read_text(encoding="utf-8")
    assert config.read_text(encoding="utf-8").count("pre_tool_call") == 1


def test_a_container_without_an_answering_agent_is_not_called_working(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_DOCKER_RUNNING", "1")
    monkeypatch.setattr(container, "STARTUP_SECONDS", 0)
    box = make_box(tmp_path)
    result = container.up(box, IMAGE)
    assert result.running and result.agent is None
    assert "did not answer" in result.line


def test_the_agent_status_is_parsed_from_its_own_words(tmp_path: Path) -> None:
    text = (
        "  Model:        deepseek-flash\n"
        "  Provider:     DeepSeek\n"
        "  Gateway:      ✓ running\n"
        "  Platforms:    api_server\n"
    )
    status = container.parse_status(text)
    assert status is not None and status.running
    assert status.model == "deepseek-flash" and status.platforms == "api_server"
    assert "gateway up" in status.line
    assert container.parse_status("nothing here") is None
    assert not container.parse_status("  Gateway:      stopped\n").running  # type: ignore[union-attr]
