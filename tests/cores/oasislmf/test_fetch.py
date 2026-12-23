"""The scripts of the OasisLMF adapter, ``fetch.py`` and ``build_environment.py``, without network.

How a clone is made and checked is tested with the script of GETTSIM and the clip script, how an
environment is built in ``tests/cores/shared/``: the scripts of the cores share that work. Here
stands what this core adds: its addresses and states against the cut rule
(``test_the_clone_ends_where_the_cut_rule_says``), a clone the adapter reads and the clip script
accepts (``test_the_clone_is_the_one_of_the_clip_script``), the lock (``test_the_lock_holds_the_names_of_its_source``),
and the compiled programs from the published wheel (the tests after it). Both scripts are loaded by
path under names of their own, because the scripts of another core have the same names.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

import oasislmf_adapter
from degelmann.deltarecon.protocol import Rejection

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "cores" / "oasislmf"
RULE = ROOT / "cases" / "cut_rule.toml"
PROGRAM = b"\x7fELF\x02\x01\x01 a compiled program"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


fetch = load("oasislmf_fetch", CORE / "fetch.py")
build = load("oasislmf_build_environment", CORE / "build_environment.py")
# Before a fixture replaces them.
SCRIPT_FOLDERS = fetch.REPOSITORIES, build.ENVIRONMENTS / build.PINNED.name
ADAPTER_FOLDERS = oasislmf_adapter.REPOSITORIES, oasislmf_adapter.DEFAULT_ENVIRONMENT


# --- the clone -----------------------------------------------------------------------------


def test_the_clone_ends_where_the_cut_rule_says():
    """The development stretch of the committed rule, and the names the adapter reads the clone by."""
    rule = tomllib.loads(RULE.read_text("utf-8"))["cores"][fetch.CLONE_NAME]
    assert rule["repository"] == fetch.REPOSITORY_URL == oasislmf_adapter.REPOSITORY_URL
    stretch = rule["development"]
    assert (stretch["first"], stretch["last"], stretch["revisions"]) == (fetch.FIRST_STATE, fetch.LAST_STATE, 100)
    assert fetch.CLONE_NAME == oasislmf_adapter.CORE.clone_name
    assert SCRIPT_FOLDERS == ADAPTER_FOLDERS == (ROOT / "repositories", ROOT / "environments" / "oasislmf-development")
    for hint, script in ((oasislmf_adapter.CORE.fetch_hint, "fetch.py"),
                         (oasislmf_adapter.CORE.build_hint, "build_environment.py")):
        assert hint == f"uv run python cores/oasislmf/{script}" and (CORE / script).is_file()


@pytest.fixture
def source(standin, monkeypatch, tmp_path) -> str:
    """The stand-in history as the repository of the fetch script, with ``r4`` as its last state; its URL."""
    url = standin.clone.as_uri()
    monkeypatch.setattr(fetch, "REPOSITORY_URL", url)
    monkeypatch.setattr(fetch, "LAST_STATE", standin.revisions["r4"])
    monkeypatch.setattr(fetch, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    return url


def test_the_clone_is_the_one_of_the_clip_script(standin, source, tmp_path, monkeypatch, capsys):
    """The clone holds the states up to the last one and no later one, the adapter reads it, and each of
    the two scripts accepts the clone of the other without network."""
    last, unreachable = standin.revisions["r4"], (tmp_path / "absent").as_uri()
    by_adapter, by_rule = tmp_path / "by-adapter", tmp_path / "by-rule"

    def clip(url: str, repositories: Path) -> None:
        rule = ['reservation = "Only the target length may change."', "[cores.oasislmf]", f'repository = "{url}"',
                "target_length = 20"]
        for stretch in ("development", "measurement", "acceptance"):
            first = standin.revisions["r0"] if stretch == "development" else last
            rule += [f"[cores.oasislmf.{stretch}]", f'first = "{first}"', f'last = "{last}"',
                     f"revisions = {4 if stretch == 'development' else 1}"]
        (tmp_path / "rule.toml").write_text("\n".join(rule) + "\n", "utf-8")
        done = subprocess.run([sys.executable, str(ROOT / "cases" / "clip_clones.py"), "oasislmf", "--rule",
                               str(tmp_path / "rule.toml"), "--repositories", str(repositories)], capture_output=True,
                              text=True)
        assert done.returncode == 0, done.stderr

    assert fetch.main(["--repositories", str(by_adapter)]) == 0
    assert capsys.readouterr().out == (
        f"oasislmf: fetching {last} and its history from {source}\noasislmf: made {by_adapter / 'oasislmf'}, a "
        f"clipped clone that ends at {last}, the last state of the development stretch\n")
    clip(source, by_rule)
    monkeypatch.setattr(fetch, "REPOSITORY_URL", unreachable)
    clip(unreachable, by_adapter)
    assert fetch.main(["--repositories", str(by_rule)]) == 0
    assert fetch.problem(by_rule / "oasislmf", last) is None

    adapter = oasislmf_adapter.OasislmfAdapter()
    history = adapter.history(standin.release("N", "r0"), standin.release("N", "r4"), by_adapter)
    assert [revision.id for revision in history.revisions] == [
        standin.revisions[name] for name in ("r1", "r2", "r3", "r4")]
    with pytest.raises(Rejection, match="holds no commit"):
        adapter.resolve("oasislmf_issues", standin.release("N", "r5"), by_adapter)


# --- the lock ------------------------------------------------------------------------------


def test_the_lock_holds_the_names_of_its_source():
    """Every name of ``development.in`` is locked with one version and its hashes, and the core itself is
    not in it. The script installs with the time the lock was compiled with."""
    source = [line for line in (CORE / "environment" / "development.in").read_text("utf-8").splitlines()
              if line and not line.startswith("#")]
    lock = build.LOCK.read_text("utf-8")
    entries = re.findall(r"^([a-z0-9-]+)==(\S+) \\\n((?:    --hash=sha256:[0-9a-f]{64}(?: \\)?\n)+)", lock, re.MULTILINE)
    locked = {name: version for name, version, _ in entries}
    assert len(source) == len(set(source)) == 26 and len(entries) == len(locked) == 45
    assert len(re.findall(r"^\S+==", lock, re.MULTILINE)) == len(entries)  # none without a hash
    assert {re.sub(r"[-_.]+", "-", name).lower() for name in source} <= set(locked) and "oasislmf" not in locked
    assert {"numba": "0.52.0", "numpy": "1.20.1", "pandas": "1.2.2"}.items() <= locked.items()
    assert f"--exclude-newer {build.PINNED.cut_off} " in lock and f"--python-version {build.PINNED.python} " in lock


# --- the compiled programs -----------------------------------------------------------------


@pytest.fixture
def wheel(tmp_path, monkeypatch) -> Path:
    """A made-up wheel as the one the script names: two compiled programs and a script, which an install
    puts beside each other, and files of the package, one of them compiled."""
    path = tmp_path / "published.whl"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in (("fmcalc", PROGRAM), ("itemtobin", PROGRAM + b" too"),
                              ("oasislmf", b"#!python\nimport oasislmf\n")):
            archive.writestr(f"oasislmf-1.15.0.data/scripts/{name}", content)
        archive.writestr("oasislmf/__init__.py", "")
        archive.writestr("oasislmf/lib/part.so", PROGRAM)
        archive.writestr("oasislmf-1.15.0.dist-info/METADATA", "Name: oasislmf\n")
    name_wheel(monkeypatch, path)
    return path


def name_wheel(monkeypatch, path: Path) -> None:
    monkeypatch.setattr(build, "WHEEL_URL", path.as_uri())
    monkeypatch.setattr(build, "WHEEL_BYTES", path.stat().st_size)
    monkeypatch.setattr(build, "WHEEL_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())


def test_the_wheel_is_the_published_one_of_the_first_state():
    assert build.WHEEL_URL.startswith("https://files.pythonhosted.org/packages/")
    assert build.WHEEL_URL.endswith(f"/oasislmf-{build.RELEASE}-py3-none-manylinux1_x86_64.whl")
    assert re.fullmatch(r"[0-9a-f]{64}", build.WHEEL_SHA256)
    assert build.PINNED.further == {"release": "1.15.0", "wheel_sha256": build.WHEEL_SHA256}
    assert (build.PINNED.name, build.PINNED.python) == ("oasislmf-development", "3.8.20")
    assert build.PROGRAMS == oasislmf_adapter.PROGRAMS


def test_the_programs_of_the_wheel_alone_are_kept(wheel, tmp_path, capsys):
    """The compiled programs, ready to run; neither the scripts beside them nor the package."""
    folder = tmp_path / "environment"
    folder.mkdir()
    build.add_programs(folder, Path(sys.executable))
    assert [path.relative_to(folder).as_posix() for path in sorted(folder.rglob("*"))] == [
        "programs", "programs/fmcalc", "programs/itemtobin"]
    assert (folder / "programs" / "fmcalc").read_bytes() == PROGRAM
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o755 for path in (folder / "programs").iterdir())
    assert capsys.readouterr().out == "fetching the programs of release 1.15.0\n"


def test_another_wheel_is_refused(wheel, tmp_path, monkeypatch):
    """Longer, shorter, or as long with another content; or none at all."""
    content = wheel.read_bytes()
    for other in (content + b"x", content[:-1], content[:-1] + b"\xff"):
        wheel.write_bytes(other)
        with pytest.raises(SystemExit) as raised:
            build.fetch_wheel(tmp_path / "fetched")
        assert raised.value.code.startswith(f"error: {wheel.as_uri()} is not the wheel this script names: it has ")
    monkeypatch.setattr(build, "WHEEL_URL", (tmp_path / "absent").as_uri())
    with pytest.raises(SystemExit, match="cannot be fetched"):
        build.fetch_wheel(tmp_path / "fetched")


def test_a_wheel_without_programs_is_refused(tmp_path, monkeypatch):
    path = tmp_path / "empty.whl"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("oasislmf-1.15.0.data/scripts/oasislmf", b"#!python\n")
    name_wheel(monkeypatch, path)
    with pytest.raises(SystemExit, match="holds no compiled program"):
        build.add_programs(tmp_path, Path(sys.executable))


def test_an_installed_core_is_refused(wheel, tmp_path):
    """A worker would find it beside the state under test. The script stops before it fetches anything."""
    interpreter = tmp_path / "python"
    interpreter.write_text("#!/bin/sh\necho \"ModuleSpec(name='oasislmf')\"\n", "utf-8")
    interpreter.chmod(0o755)
    wheel.unlink()
    with pytest.raises(SystemExit) as raised:
        build.add_programs(tmp_path, interpreter)
    assert raised.value.code.startswith("error: the environment holds an installed oasislmf (ModuleSpec(name='oasislmf'))")
    assert not (tmp_path / "programs").exists()


@pytest.mark.parametrize("system, machine, compiler, message", [
    ("Darwin", "arm64", "sh", "run on Linux on x86-64 only, not on Darwin on arm64"),
    ("Linux", "aarch64", "sh", "run on Linux on x86-64 only, not on Linux on aarch64"),
    ("Linux", "x86_64", "no-such-compiler -O2", "there is no C compiler"),
    ("Linux", "x86_64", " ", "there is no C compiler"),
    ("Linux", "x86_64", "sh -c", None),
])
def test_a_machine_the_environment_cannot_be_built_on_is_refused(monkeypatch, tmp_path, system, machine, compiler, message):
    """Before anything is created; the compiler is the one the variable ``CC`` names."""
    monkeypatch.setattr(build.platform, "system", lambda: system)
    monkeypatch.setattr(build.platform, "machine", lambda: machine)
    monkeypatch.setenv("CC", compiler)
    if message is None:
        build.require_machine()
        return
    monkeypatch.setattr(build.environment_build, "run", lambda *command: pytest.fail(f"runs {command}"))
    with pytest.raises(SystemExit) as raised:
        build.main(["--environments", str(tmp_path / "environments")])
    assert message in raised.value.code and not (tmp_path / "environments").exists()


def test_the_adapter_names_the_environment_the_script_builds(wheel, tmp_path, monkeypatch):
    """The descriptor holds the release and the hash of the wheel, and the hash is part of every identity.
    The commands that install the lock are not run."""
    run = build.environment_build.run

    def commands(*command: str) -> str:
        if command[:2] == ("uv", "venv"):
            (Path(command[-1]) / "bin").mkdir(parents=True)
            (Path(command[-1]) / "bin" / "python").symlink_to(sys.executable)
        elif build.environment_build.QUESTION in command:
            return json.dumps({"python": "3.8.20", "modules": dict.fromkeys(build.PINNED.modules, "1.0")})
        elif command[0] != "uv":
            return run(*command)
        return ""

    monkeypatch.setattr(build.environment_build, "run", commands)
    monkeypatch.setattr(build.platform, "system", lambda: "Linux")
    monkeypatch.setattr(build.platform, "machine", lambda: "x86_64")
    monkeypatch.setenv("CC", "sh")
    assert build.main(["--environments", str(tmp_path / "environments")]) == 0
    folder = tmp_path / "environments" / "oasislmf-development"
    descriptor = json.loads((folder / "environment.json").read_text("utf-8"))
    assert (descriptor["release"], descriptor["wheel_sha256"]) == ("1.15.0", build.PINNED.further["wheel_sha256"])
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(folder))
    lock = hashlib.sha256(build.LOCK.read_bytes()).hexdigest()
    assert oasislmf_adapter.OasislmfAdapter(1).environment().engine_version == (
        "oasislmf-adapter 1, Python 3.8.20, numpy 1.0, pandas 1.0, numba 1.0, llvmlite 1.0, numexpr 1.0, "
        f"lock {lock[:12]}, wheel {build.PINNED.further['wheel_sha256'][:12]}")
