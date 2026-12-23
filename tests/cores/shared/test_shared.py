"""The modules every adapter shares, ``cores/shared/``, apart from a core.

What they do for a core is tested with its adapter: the tests of GETTSIM hold the messages, the
order of the checks and the output of the scripts. Here stand the statements about the modules
themselves, and the parts of the environment build that need neither ``uv`` nor the network.
"""
from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path

import pytest

SHARED = Path(__file__).resolve().parents[3] / "cores" / "shared"
if str(SHARED) not in sys.path:
    sys.path.append(str(SHARED))

import environment_build
import git_core
from degelmann.deltarecon.protocol import UsageError

MODULES = ("git_core.py", "clone_fetch.py", "environment_build.py")


def imported_modules(path: Path) -> set[str]:
    """The modules a file imports, without those of the standard library."""
    found, standard = set(), set(sys.stdlib_module_names) | {"__future__"}
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, ast.unparse(node)
            found.add(node.module)
    return {name for name in found if name.partition(".")[0] not in standard}


def test_the_shared_modules_import_what_they_say():
    """``git_core`` imports the protocol and the elements module of DeltaRecon and the standard
    library, the other two the standard library alone. So the scripts run without DeltaRecon."""
    assert sorted(path.name for path in SHARED.glob("*.py")) == sorted(MODULES)
    assert {name: imported_modules(SHARED / name) for name in MODULES} == {
        "git_core.py": {"degelmann.deltarecon.elements", "degelmann.deltarecon.protocol"},
        "clone_fetch.py": set(), "environment_build.py": set()}


@pytest.mark.parametrize("name", MODULES)
def test_a_shared_module_names_no_core(name):
    text = (SHARED / name).read_text("utf-8").lower()
    assert [core for core in ("gettsim", "oasis", "delib") if core in text] == []


def test_the_build_writes_the_descriptor_the_adapter_reads():
    assert git_core.DESCRIPTOR == environment_build.DESCRIPTOR


# The build of an environment, with a stand-in for the commands it runs


@pytest.fixture
def commands(monkeypatch) -> list[tuple[str, ...]]:
    """The commands a build runs, in order. None is run: the new interpreter is a file that is there,
    and it answers with Python 3.8.20 and version 1.0 of every module it is asked for."""
    ran = []

    def run(*command: str) -> str:
        ran.append(command)
        if command[:2] == ("uv", "venv"):
            interpreter = Path(command[-1]) / "bin" / "python"
            interpreter.parent.mkdir(parents=True)
            interpreter.write_text("", "utf-8")
        if environment_build.QUESTION in command:
            asked = command[command.index(environment_build.QUESTION) + 1:]
            return json.dumps({"python": "3.8.20", "modules": dict.fromkeys(asked, "1.0")})
        return ""

    monkeypatch.setattr(environment_build, "run", run)
    return ran


def pinned(tmp_path: Path, lock: str = "one==1.0\n", **members) -> environment_build.Pinned:
    (tmp_path / "some.lock").write_text(lock, "utf-8")
    return environment_build.Pinned(name="some-core", python="3.8.20", modules=("one", "two"),
                                    lock=tmp_path / "some.lock", cut_off="2021-02-28T00:00:00Z", **members)


def test_a_build_installs_the_lock_and_writes_the_descriptor_last(commands, tmp_path, monkeypatch):
    finished = []

    def finish(folder: Path, interpreter: Path) -> None:
        assert not (folder / environment_build.DESCRIPTOR).exists() and interpreter.is_file()
        finished.append(folder)

    build = pinned(tmp_path, exceptions=("two=2021-03-01T00:00:00Z",), further={"extra_sha256": "e" * 64},
                   finish=finish)
    folder = environment_build.build(build, tmp_path / "environments", rebuild=False)
    assert folder == tmp_path / "environments" / "some-core" and finished == [folder]
    interpreter = str(folder / "bin" / "python")
    assert commands[:2] == [
        ("uv", "venv", "--no-project", "--python", "3.8.20", str(folder)),
        ("uv", "pip", "sync", "--python", interpreter, "--require-hashes", "--exclude-newer", "2021-02-28T00:00:00Z",
         "--exclude-newer-package", "two=2021-03-01T00:00:00Z", str(tmp_path / "some.lock"))]
    lock = hashlib.sha256(b"one==1.0\n").hexdigest()
    assert json.loads((folder / environment_build.DESCRIPTOR).read_text("utf-8")) == {
        "name": "some-core", "interpreter": "bin/python", "python": "3.8.20", "modules": {"one": "1.0", "two": "1.0"},
        "lock_sha256": lock, "extra_sha256": "e" * 64}

    # The adapter reads what was built: every hash is part of its version.
    core = git_core.GitCore(
        name="Some", adapter="some-adapter 1", repository_url="https://example.org/some", clone_name="some",
        kinds=("code_state", "input_data"), state_kinds=("code_state",), folders=("some",),
        environment_variable="SOME_ENVIRONMENT", fetch_hint="fetch", build_hint="build",
        digests=(("lock", "lock_sha256"), ("extra", "extra_sha256")))
    monkeypatch.delenv("SOME_ENVIRONMENT", raising=False)
    environment = core.environment(folder)
    assert (environment.folder, environment.interpreter) == (folder, folder / "bin" / "python")
    assert environment.engine_version == (f"some-adapter 1, Python 3.8.20, one 1.0, two 1.0, lock {lock[:12]}, "
                                          f"extra {'e' * 12}")
    (folder / environment_build.DESCRIPTOR).write_text(json.dumps({
        "interpreter": "bin/python", "python": "3.8.20", "modules": {}, "lock_sha256": lock, "extra_sha256": "e"}),
        "utf-8")
    with pytest.raises(UsageError, match="extra_sha256 is the SHA-256 of the extra, 64 lowercase"):
        core.environment(folder)


def test_an_environment_that_exists_is_accepted_or_refused_and_replaced_on_demand(commands, tmp_path, capsys):
    environments, further = tmp_path / "environments", {"extra_sha256": "e" * 64}
    folder = environment_build.build(pinned(tmp_path, further=further), environments, rebuild=False)
    (folder / "kept").write_text("", "utf-8")
    ran = len(commands)
    environment_build.build(pinned(tmp_path, further=further), environments, rebuild=False)
    assert len(commands) == ran and capsys.readouterr().out.endswith(f"up to date: {folder}\n")

    for members, source in (({"further": {"extra_sha256": "f" * 64}}, "extra_sha256"),
                            ({"further": further, "lock": "one==2.0\n"}, "lock")):
        with pytest.raises(SystemExit, match=f"was not built from the present {source}; replace it with --rebuild"):
            environment_build.build(pinned(tmp_path, **members), environments, rebuild=False)
    (folder / environment_build.DESCRIPTOR).unlink()  # as a build that stopped half-way leaves it
    with pytest.raises(SystemExit, match="was not built from the present lock"):
        environment_build.build(pinned(tmp_path, further=further), environments, rebuild=False)
    assert len(commands) == ran and (folder / "kept").exists()

    environment_build.build(pinned(tmp_path, further=further), environments, rebuild=True)
    assert len(commands) > ran and not (folder / "kept").exists()


def test_a_machine_that_lacks_what_the_build_needs_is_refused_before_anything_is_replaced(commands, tmp_path):
    """The check of the script runs when an environment is made or replaced, not for one that is accepted."""
    environments = tmp_path / "environments"

    def lacking() -> None:
        environment_build.fail("there is no compiler")

    with pytest.raises(SystemExit, match="error: there is no compiler"):
        environment_build.build(pinned(tmp_path, require=lacking), environments, rebuild=False)
    assert commands == [] and not environments.exists()
    folder = environment_build.build(pinned(tmp_path), environments, rebuild=False)
    ran = len(commands)
    assert environment_build.build(pinned(tmp_path, require=lacking), environments, rebuild=False) == folder
    with pytest.raises(SystemExit, match="error: there is no compiler"):
        environment_build.build(pinned(tmp_path, require=lacking), environments, rebuild=True)
    assert len(commands) == ran and (folder / environment_build.DESCRIPTOR).is_file()


def test_another_python_is_refused_and_leaves_no_descriptor(commands, tmp_path):
    build = environment_build.Pinned(name="some-core", python="3.8.19", modules=("one",),
                                     lock=pinned(tmp_path).lock, cut_off="2021-02-28T00:00:00Z")
    with pytest.raises(SystemExit, match="the environment runs Python 3.8.20, not 3.8.19"):
        environment_build.build(build, tmp_path / "environments", rebuild=False)
    assert not (tmp_path / "environments" / "some-core" / environment_build.DESCRIPTOR).exists()
