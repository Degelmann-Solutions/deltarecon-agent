"""The fetch script of the GETTSIM adapter, ``cores/gettsim/fetch.py``, on the stand-in history.

The script runs without network and on no folder of this repository: its repository is the
stand-in history of ``conftest.py``, named by a ``file:`` URL, and its last state is ``r5``. So
the clipped clone holds ``r0`` to ``r5`` and nothing of ``r6`` to ``r8``, of the branch ``side``
or of the branches beside ``r0``. The tests of the cut rule (``tests/cases/``) hold the same
clone against the one the clip script makes.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import fetch
import gettsim_adapter
from degelmann.deltarecon.protocol import Rejection

BRANCH = "refs/heads/development"
LEAVE = "and stays as it is; move it away and run the script again. What is wrong: "
LATER = ("r6", "r7", "r8", "side", "broken_year", "broken_policy", "broken_value")


def git(folder: Path, *arguments: str, lazy_fetch: bool = True) -> str:
    """The output of a Git command in ``folder``, with no configuration of the user."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull}
    if not lazy_fetch:
        environment["GIT_NO_LAZY_FETCH"] = "1"
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, env=environment)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8").strip()


def succeeds(folder: Path, *arguments: str) -> bool:
    try:
        git(folder, *arguments)
    except AssertionError:
        return False
    return True


def snapshot(folder: Path) -> dict[str, bytes | None]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
            for path in sorted(folder.rglob("*"))}


@pytest.fixture
def source(standin, monkeypatch, tmp_path) -> str:
    """The stand-in history as the repository of the script; its URL."""
    url = standin.clone.as_uri()
    monkeypatch.setattr(fetch, "REPOSITORY_URL", url)
    monkeypatch.setattr(fetch, "FIRST_STATE", standin.revisions["r0"])
    monkeypatch.setattr(fetch, "LAST_STATE", standin.revisions["r5"])
    monkeypatch.setattr(fetch, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    return url


@pytest.fixture
def repositories(tmp_path) -> Path:
    return tmp_path / "repositories"


def make(repositories: Path) -> int:
    return fetch.main(["--repositories", str(repositories)])


def failure(repositories: Path) -> str:
    with pytest.raises(SystemExit) as raised:
        make(repositories)
    message = raised.value.code
    assert isinstance(message, str) and message.startswith("error: "), message
    return message


# K1: no clone yet


def test_the_clone_ends_at_the_last_development_state(standin, source, repositories, capsys):
    assert make(repositories) == 0
    clone, last = repositories / "gettsim", standin.revisions["r5"]
    assert capsys.readouterr().out == (
        f"gettsim: fetching {last} and its history from {source}\n"
        f"gettsim: made {clone}, a clipped clone that ends at {last}, the last state of the development stretch\n")
    assert git(clone, "for-each-ref", "--format=%(refname) %(objectname)") == f"{BRANCH} {last}"
    assert git(clone, "symbolic-ref", "HEAD") == BRANCH
    assert "remote." not in git(clone, "config", "--local", "--list")
    assert git(clone, "rev-parse", "--is-shallow-repository") == "false"
    assert succeeds(clone, "rev-list", "--objects", "--quiet", last)
    listed = git(clone, "cat-file", "--batch-all-objects", "--batch-check=%(objecttype) %(objectname)")
    assert {line.split(" ")[1] for line in listed.splitlines() if line.startswith("commit ")} == \
        {standin.revisions[name] for name in ("r0", "r1", "r2", "r3", "r4", "r5")}
    for name in LATER:
        assert not succeeds(clone, "show", standin.revisions[name])  # lazy fetching allowed
    assert fetch.problem(clone, last) is None
    assert os.listdir(repositories) == ["gettsim"]


def test_the_adapter_reads_the_clipped_clone(standin, source, repositories):
    assert make(repositories) == 0
    adapter = gettsim_adapter.GettsimAdapter()
    adapter.resolve("gettsim_kindergeld", standin.release("N", "r5", "r0"), repositories)
    history = adapter.history(standin.release("N", "r0"), standin.release("N", "r5"), repositories)
    assert [revision.id for revision in history.revisions] == \
        [standin.revisions[name] for name in ("r1", "r2", "r3", "r4", "r5")]
    with pytest.raises(Rejection) as raised:
        adapter.resolve("gettsim_kindergeld", standin.release("N", "r7"), repositories)
    assert raised.value.code == "unknown_reference" and "holds no commit" in raised.value.message


# K2: a right clone exists


def test_a_right_clone_is_accepted_without_network(standin, source, repositories, tmp_path, monkeypatch, capsys):
    assert make(repositories) == 0
    clone = repositories / "gettsim"
    before = snapshot(clone)
    monkeypatch.setattr(fetch, "REPOSITORY_URL", (tmp_path / "absent").as_uri())  # any fetch would fail
    capsys.readouterr()
    assert make(repositories) == 0
    assert capsys.readouterr().out == (
        f"gettsim: {clone} is a clipped clone that ends at {standin.revisions['r5']}; it stays as it is\n")
    assert snapshot(clone) == before


# K3: another folder exists


def full(standin, clone: Path) -> None:
    git(clone.parent, "clone", "--quiet", "--no-checkout", standin.clone.as_uri(), str(clone))


def shallow(standin, clone: Path) -> None:
    git(clone.parent, "clone", "--quiet", "--no-checkout", "--depth", "2", standin.clone.as_uri(), str(clone))


def with_unreachable_later_commit(standin, clone: Path) -> None:
    assert make(clone.parent) == 0
    git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", standin.clone.as_uri(),
        f"{standin.revisions['r8']}:refs/heads/gone")
    git(clone, "update-ref", "-d", "refs/heads/gone")


def empty(standin, clone: Path) -> None:
    clone.mkdir()


@pytest.mark.parametrize("prepare, reason", [
    (full, "it has the remote origin"),
    (shallow, "its history is cut off (a shallow clone)"),
    (with_unreachable_later_commit, "it holds history after the last development state: 4 commits that are neither "
                                    "that state nor one of its ancestors"),
    (empty, "{clone} exists and has no Git folder of its own; it is no clone"),
], ids=["full", "shallow", "unreachable later commit", "empty folder"])
def test_another_folder_is_named_and_left_as_it_is(standin, source, repositories, prepare, reason):
    clone = repositories / "gettsim"
    repositories.mkdir()
    prepare(standin, clone)
    before = snapshot(clone)
    message = failure(repositories)
    assert message == f"error: {clone} is no clipped clone of gettsim {LEAVE}{reason.format(clone=clone)}"
    assert snapshot(clone) == before
    assert os.listdir(repositories) == ["gettsim"]


# K4: the fetch fails


def test_an_unreachable_repository_leaves_nothing(standin, source, repositories, tmp_path, monkeypatch):
    absent = (tmp_path / "absent").as_uri()
    monkeypatch.setattr(fetch, "REPOSITORY_URL", absent)
    message = failure(repositories)
    assert message.startswith(f"error: {standin.revisions['r5']} cannot be fetched from {absent}; nothing is left at "
                              f"{repositories / 'gettsim'}. Git says:\n")
    assert os.listdir(repositories) == []


def test_an_unknown_commit_leaves_nothing(standin, source, repositories, monkeypatch):
    monkeypatch.setattr(fetch, "LAST_STATE", "1" * 40)
    message = failure(repositories)
    assert message.startswith(f"error: {'1' * 40} cannot be fetched from {source}; nothing is left at "
                              f"{repositories / 'gettsim'}. Git says:\n")
    assert os.listdir(repositories) == []
