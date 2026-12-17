"""Tests of the clip script, ``cases/clip_clones.py``, and of the clone the fetch script of the
GETTSIM adapter makes.

The script runs on a small history written here, never on a folder under ``repositories/``, and
without network: the rule names the history by a ``file:`` URL. Every commit adds a file of its
own, so the clones hold file contents. The main line, oldest first, is ``m0`` to ``m9``; the side
line ``s1``, ``s2`` leaves it after ``m2`` and comes back with the merge ``m5``; the branch
``later`` adds ``x1`` on top of ``m9``. The rule of the core ``alpha`` has the stretches ``m0``
to ``m2``, ``m3`` to ``m6`` and ``m6`` to ``m9``, so its clipped clone ends at ``m2``; the rule
``shared`` lets the measurement stretch start at ``m3``, the last development state.
"""
from __future__ import annotations

import ast
import importlib.util
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "cases"
FETCH_SCRIPT = ROOT / "cores" / "gettsim" / "fetch.py"


def load(name: str, path: Path):
    """The module at ``path``, under ``name``; ``cases/`` and ``cores/`` are no packages."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cut_rule = load("cut_rule", CASES / "cut_rule.py")  # before the clip script, which imports it
clip_clones = load("clip_clones", CASES / "clip_clones.py")
fetch = load("gettsim_fetch_for_clips", FETCH_SCRIPT)
DEFAULTS = (clip_clones.RULE, clip_clones.REPOSITORIES)  # before ``isolated`` replaces them

STRETCHES = ("development", "measurement", "acceptance")
BRANCH = "refs/heads/development"
LEAVE = "and stays as it is; move it away and run the script again. What is wrong: "


def git(folder: Path, *arguments: str, lazy_fetch: bool = True) -> str:
    """The output of a Git command in ``folder``, with a fixed author and no configuration of the user."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
                   "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}
    if not lazy_fetch:
        environment["GIT_NO_LAZY_FETCH"] = "1"
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, env=environment)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8").strip()


def succeeds(folder: Path, *arguments: str, lazy_fetch: bool = True) -> bool:
    try:
        git(folder, *arguments, lazy_fetch=lazy_fetch)
    except AssertionError:
        return False
    return True


@dataclass(frozen=True)
class History:
    folder: Path
    states: dict[str, str]

    def __getitem__(self, name: str) -> str:
        return self.states[name]

    @property
    def url(self) -> str:
        return self.folder.as_uri()

    def clone(self, repositories: Path, name: str = "alpha", *options: str) -> Path:
        repositories.mkdir(parents=True, exist_ok=True)
        clone = repositories / name
        git(repositories, "clone", "--quiet", "--no-checkout", *options, self.url, str(clone))
        return clone


@pytest.fixture(scope="session")
def history(tmp_path_factory) -> History:
    folder = tmp_path_factory.mktemp("clip") / "history"
    folder.mkdir()
    git(folder, "init", "--quiet", "--initial-branch=main")
    git(folder, "config", "uploadpack.allowFilter", "true")  # for a partial clone
    states = {}

    def commit(name: str) -> None:
        (folder / f"{name}.txt").write_text(f"{name}\n", "utf-8")
        git(folder, "add", f"{name}.txt")
        git(folder, "commit", "--quiet", "--message", name)
        states[name] = git(folder, "rev-parse", "HEAD")

    for name in ("m0", "m1", "m2"):
        commit(name)
    git(folder, "checkout", "--quiet", "-b", "side")
    commit("s1")
    commit("s2")
    git(folder, "checkout", "--quiet", "main")
    commit("m3")
    commit("m4")
    git(folder, "merge", "--quiet", "--no-ff", "--message", "m5", "side")
    states["m5"] = git(folder, "rev-parse", "HEAD")
    for name in ("m6", "m7", "m8", "m9"):
        commit(name)
    git(folder, "checkout", "--quiet", "-b", "later")
    commit("x1")
    git(folder, "checkout", "--quiet", "main")
    return History(folder, states)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """No test reads the committed rule or a folder under ``repositories/`` by default, and Git
    runs without the configuration of the user."""
    monkeypatch.setattr(clip_clones, "RULE", tmp_path / "no-rule.toml")
    monkeypatch.setattr(clip_clones, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setattr(cut_rule, "RULE", tmp_path / "no-rule.toml")
    monkeypatch.setattr(cut_rule, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setattr(fetch, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)


STRETCHES_OF = {
    "alpha": {"development": ("m0", "m2", 2), "measurement": ("m3", "m6", 3), "acceptance": ("m6", "m9", 3)},
    "shared": {"development": ("m0", "m3", 3), "measurement": ("m3", "m6", 3), "acceptance": ("m6", "m9", 3)},
}


def rule_text(history: History, cores: dict[str, tuple[str, str]]) -> str:
    """A rule with a core per name; each names its repository and the stretches of ``alpha`` or
    ``shared``. A state is a name of the history or a full hash."""
    lines = ['reservation = "Only the target length may change."']
    for name, (repository, kind) in cores.items():
        lines += ["", f"[cores.{name}]", f'repository = "{repository}"', "target_length = 2"]
        for stretch in STRETCHES:
            first, last, revisions = STRETCHES_OF[kind][stretch]
            lines += [f"[cores.{name}.{stretch}]", f'first = "{history.states.get(first, first)}"',
                      f'last = "{history.states.get(last, last)}"', f"revisions = {revisions}"]
    return "\n".join(lines) + "\n"


@pytest.fixture
def write_rule(tmp_path, history):
    def write(cores: dict[str, tuple[str, str]] | None = None, text: str | None = None) -> Path:
        path = tmp_path / "rule.toml"
        path.write_text(text if text is not None else rule_text(history, cores or {"alpha": (history.url, "alpha")}),
                        "utf-8")
        return path
    return write


@pytest.fixture
def repositories(tmp_path) -> Path:
    return tmp_path / "repositories"


def clip(rule: Path, repositories: Path, *names: str) -> int:
    return clip_clones.main([*names, "--rule", str(rule), "--repositories", str(repositories)])


def failure(rule: Path, repositories: Path, *names: str) -> str:
    with pytest.raises(SystemExit) as raised:
        clip(rule, repositories, *names)
    message = raised.value.code
    assert isinstance(message, str) and message.startswith("error: "), message
    return message


def snapshot(folder: Path) -> dict[str, bytes | None]:
    """Every file below ``folder`` with its content, and every folder."""
    if not folder.is_dir():
        return {"": folder.read_bytes() if folder.is_file() else None}
    return {path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
            for path in sorted(folder.rglob("*"))}


def commits_in_store(clone: Path) -> set[str]:
    listed = git(clone, "cat-file", "--batch-all-objects", "--batch-check=%(objecttype) %(objectname)")
    return {line.split(" ")[1] for line in listed.splitlines() if line.startswith("commit ")}


def assert_clipped(clone: Path, history: History, last: str) -> None:
    """``clone`` is a right clipped clone that ends at the state ``last``."""
    assert git(clone, "for-each-ref", "--format=%(refname) %(objectname)") == f"{BRANCH} {history[last]}"
    assert git(clone, "symbolic-ref", "HEAD") == BRANCH
    assert git(clone, "config", "--local", "--list").find("remote.") == -1
    assert "alternate:" not in git(clone, "count-objects", "-v")
    assert git(clone, "rev-parse", "--is-shallow-repository") == "false"
    assert succeeds(clone, "rev-list", "--objects", "--quiet", history[last], lazy_fetch=False)
    assert commits_in_store(clone) == set(git(clone, "rev-list", history[last]).split())
    assert clip_clones.problem(clone, history[last]) is None


# K1: no clone yet


def test_the_clipped_clone_ends_at_the_last_development_state(history, write_rule, repositories, capsys):
    rule = write_rule()
    assert clip(rule, repositories) == 0
    clone = repositories / "alpha"
    assert capsys.readouterr().out == (
        f"alpha: fetching {history['m2']} and its history from {history.url}\n"
        f"alpha: made {clone}, a clipped clone that ends at {history['m2']}, the last state of the development stretch\n")
    assert_clipped(clone, history, "m2")
    assert commits_in_store(clone) == {history["m0"], history["m1"], history["m2"]}
    assert git(clone, "show", "--format=%s", "--name-only", history["m2"]).split() == ["m2", "m2.txt"]
    # No later state can be shown, with lazy fetching allowed: the clone has no remote to ask.
    for name in ("m3", "m6", "m9", "s1", "x1"):
        assert not succeeds(clone, "show", history[name])
    assert sorted(os.listdir(repositories)) == ["alpha"]  # no temporary folder is left


def test_the_clipped_clone_holds_a_last_development_state_that_starts_the_measurement_stretch(
        history, write_rule, repositories, capsys):
    rule = write_rule({"shared": (history.url, "shared")})
    assert clip(rule, repositories) == 0
    clone = repositories / "shared"
    assert_clipped(clone, history, "m3")
    assert succeeds(clone, "show", history["m3"])
    for name in ("m4", "m6", "m9", "s1", "s2", "x1"):  # the side line is no ancestor of m3
        assert not succeeds(clone, "show", history[name])
    capsys.readouterr()
    assert cut_rule.main(["--development", "--rule", str(rule), "--repositories", str(repositories)]) == 0
    assert capsys.readouterr().out.endswith(
        "the rule holds for the development stretch of shared; the other stretches were not checked\n")


def test_the_clipped_clone_has_the_permissions_of_a_new_folder(history, write_rule, repositories):
    assert clip(write_rule(), repositories) == 0
    repositories.joinpath("made").mkdir()
    assert (repositories / "alpha").stat().st_mode == (repositories / "made").stat().st_mode


def test_every_core_of_the_rule_or_the_named_ones_are_clipped(history, write_rule, repositories, capsys):
    rule = write_rule({"alpha": (history.url, "alpha"), "shared": (history.url, "shared")})
    assert clip(rule, repositories, "shared") == 0
    assert sorted(os.listdir(repositories)) == ["shared"]
    capsys.readouterr()
    assert clip(rule, repositories) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"alpha: fetching {history['m2']} and its history from {history.url}"
    assert out[-1] == f"shared: {repositories / 'shared'} is a clipped clone that ends at {history['m3']}; it stays as it is"
    assert_clipped(repositories / "alpha", history, "m2")


def test_an_unknown_core_is_an_error(history, write_rule, repositories):
    assert failure(write_rule(), repositories, "gamma") == "error: the rule names no core gamma; it names alpha"
    assert not repositories.exists()


def test_without_options_the_committed_rule_and_repositories_are_used(history, write_rule, repositories,
                                                                      monkeypatch):
    assert DEFAULTS == (CASES / "cut_rule.toml", ROOT / "repositories")
    monkeypatch.setattr(clip_clones, "RULE", write_rule())
    monkeypatch.setattr(clip_clones, "REPOSITORIES", repositories)
    assert clip_clones.main([]) == 0
    assert_clipped(repositories / "alpha", history, "m2")


# K2: a right clone exists


def test_a_right_clone_is_accepted_without_network(history, write_rule, repositories, tmp_path, capsys):
    assert clip(write_rule(), repositories) == 0
    clone = repositories / "alpha"
    before = snapshot(clone)
    capsys.readouterr()
    unreachable = (tmp_path / "absent").as_uri()  # any fetch would fail
    assert clip(write_rule({"alpha": (unreachable, "alpha")}), repositories) == 0
    assert capsys.readouterr().out == (
        f"alpha: {clone} is a clipped clone that ends at {history['m2']}; it stays as it is\n")
    assert snapshot(clone) == before


def test_the_fetch_script_makes_the_same_clone(history, write_rule, tmp_path, monkeypatch):
    by_rule, by_adapter = tmp_path / "by-rule", tmp_path / "by-adapter"
    assert clip(write_rule({"gettsim": (history.url, "alpha")}), by_rule) == 0
    monkeypatch.setattr(fetch, "REPOSITORY_URL", history.url)
    monkeypatch.setattr(fetch, "LAST_STATE", history["m2"])
    assert fetch.main(["--repositories", str(by_adapter)]) == 0
    one, other = by_rule / "gettsim", by_adapter / "gettsim"
    for arguments in (("for-each-ref",), ("symbolic-ref", "HEAD"), ("config", "--local", "--list"),
                      ("cat-file", "--batch-all-objects", "--batch-check")):
        assert git(one, *arguments) == git(other, *arguments), arguments


def test_each_script_accepts_the_clone_of_the_other(history, write_rule, tmp_path, monkeypatch, capsys):
    unreachable = (tmp_path / "absent").as_uri()
    monkeypatch.setattr(fetch, "LAST_STATE", history["m2"])
    by_adapter, by_rule = tmp_path / "by-adapter", tmp_path / "by-rule"
    monkeypatch.setattr(fetch, "REPOSITORY_URL", history.url)
    assert fetch.main(["--repositories", str(by_adapter)]) == 0
    assert clip(write_rule({"gettsim": (unreachable, "alpha")}), by_adapter) == 0
    assert clip(write_rule({"gettsim": (history.url, "alpha")}), by_rule) == 0
    monkeypatch.setattr(fetch, "REPOSITORY_URL", unreachable)
    capsys.readouterr()
    assert fetch.main(["--repositories", str(by_rule)]) == 0
    assert capsys.readouterr().out == (
        f"gettsim: {by_rule / 'gettsim'} is a clipped clone that ends at {history['m2']}; it stays as it is\n")


# K3: another folder exists


def clipped(history: History, clone: Path, last: str = "m2") -> Path:
    """A right clipped clone, made with Git as the script makes it."""
    clone.mkdir(parents=True)
    git(clone, "init", "--quiet", "--initial-branch=main")
    git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", history.url, f"{history[last]}:{BRANCH}")
    git(clone, "symbolic-ref", "HEAD", BRANCH)
    return clone


def full(history: History, clone: Path) -> None:
    history.clone(clone.parent, clone.name)


def partial(history: History, clone: Path) -> None:
    history.clone(clone.parent, clone.name, "--filter=blob:none")


def shallow(history: History, clone: Path) -> None:
    history.clone(clone.parent, clone.name, "--depth", "2")


def with_remote(history: History, clone: Path) -> None:
    git(clipped(history, clone), "remote", "add", "origin", history.url)


def with_other_ref(history: History, clone: Path) -> None:
    git(clipped(history, clone), "update-ref", "refs/heads/other", history["m1"])


def with_tag(history: History, clone: Path) -> None:
    git(clipped(history, clone), "tag", "v1", history["m0"])


def at_another_state(history: History, clone: Path) -> None:
    git(clipped(history, clone), "update-ref", BRANCH, history["m1"])


def with_detached_head(history: History, clone: Path) -> None:
    git(clipped(history, clone), "update-ref", "--no-deref", "HEAD", history["m2"])


def with_alternates(history: History, clone: Path) -> None:
    other = history.clone(clone.parent.parent / "elsewhere", "alpha")
    (clipped(history, clone) / ".git" / "objects" / "info" / "alternates").write_text(
        f"{other / '.git' / 'objects'}\n", "utf-8")


def with_dangling_alternates(history: History, clone: Path) -> None:
    """``git count-objects`` drops an entry whose folder is missing; the script must not."""
    missing = clone.parent.parent / "elsewhere" / "missing" / "objects"
    (clipped(history, clone) / ".git" / "objects" / "info" / "alternates").write_text(f"{missing}\n", "utf-8")


def with_unreachable_later_commit(history: History, clone: Path) -> None:
    clipped(history, clone)
    git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", history.url, f"{history['x1']}:refs/heads/gone")
    git(clone, "update-ref", "-d", "refs/heads/gone")


def with_a_missing_object(history: History, clone: Path) -> None:
    clipped(history, clone)
    blob = git(clone, "rev-parse", f"{history['m0']}:m0.txt")
    loose = clone / ".git" / "objects" / blob[:2] / blob[2:]
    assert loose.is_file()  # a small fetch stores its objects loose
    loose.chmod(0o644)
    loose.unlink()


def empty(history: History, clone: Path) -> None:
    clone.mkdir(parents=True)


def a_file(history: History, clone: Path) -> None:
    clone.parent.mkdir(parents=True)
    clone.write_text("no clone\n", "utf-8")


def git_folder_of_another(history: History, clone: Path) -> None:
    other = history.clone(clone.parent.parent / "elsewhere", "alpha")
    clone.mkdir(parents=True)
    (clone / ".git").write_text(f"gitdir: {other / '.git'}\n", "utf-8")


@pytest.mark.parametrize("make, reason", [
    (full, "it has the remote origin"),
    (partial, "it is a partial clone, which fetches missing objects from its remote origin"),
    (shallow, "its history is cut off (a shallow clone)"),
    (with_remote, "it has the remote origin"),
    (with_other_ref, f"it has the ref refs/heads/other besides {BRANCH}"),
    (with_tag, f"it has the ref refs/tags/v1 besides {BRANCH}"),
    (at_another_state, f"its ref {BRANCH} is not at the last development state {{m2}}"),
    (with_detached_head, f"its HEAD is not on {BRANCH}"),
    (with_alternates, "it borrows objects from {elsewhere}/alpha/.git/objects (alternates)"),
    (with_dangling_alternates, "it borrows objects from {elsewhere}/missing/objects (alternates)"),
    (with_unreachable_later_commit, "it holds history after the last development state: 10 commits that are neither "
                                    "that state nor one of its ancestors"),
    (with_a_missing_object, "it lacks objects of its history; Git says:\n"),
    (empty, "{clone} exists and has no Git folder of its own; it is no clone"),
    (a_file, "{clone} exists and has no Git folder of its own; it is no clone"),
    (git_folder_of_another, "{clone} exists and has no Git folder of its own; it is no clone"),
], ids=lambda value: getattr(value, "__name__", None))
def test_another_folder_is_named_and_left_as_it_is(history, write_rule, repositories, tmp_path, make, reason):
    clone = repositories / "alpha"
    make(history, clone)
    before, names = snapshot(clone), sorted(os.listdir(repositories))
    message = failure(write_rule(), repositories)
    expected = reason.format(clone=clone, m2=history["m2"], elsewhere=tmp_path / "elsewhere")
    assert message.startswith(f"error: {clone} is no clipped clone of alpha {LEAVE}{expected}"), message
    # The fetch script repeats the check and must give the same reason.
    assert fetch.problem(clone, history["m2"]) == clip_clones.problem(clone, history["m2"]) == \
        message.split("What is wrong: ", 1)[1]
    assert snapshot(clone) == before
    assert sorted(os.listdir(repositories)) == names  # nothing was added beside it


def test_the_script_stops_at_the_first_folder_it_refuses(history, write_rule, repositories):
    shallow(history, repositories / "alpha")
    rule = write_rule({"alpha": (history.url, "alpha"), "shared": (history.url, "shared")})
    assert "is no clipped clone of alpha" in failure(rule, repositories)
    assert not (repositories / "shared").exists()


def test_a_clipped_clone_of_another_state_is_refused(history, write_rule, repositories):
    clipped(history, repositories / "shared", "m3")
    message = failure(write_rule({"shared": (history.url, "alpha")}), repositories)
    assert message.endswith(f"its ref {BRANCH} is not at the last development state {history['m2']}")


# K4: the fetch fails


def test_an_unreachable_repository_leaves_nothing(history, write_rule, repositories, tmp_path):
    absent = (tmp_path / "absent").as_uri()
    message = failure(write_rule({"alpha": (absent, "alpha")}), repositories)
    assert message.startswith(f"error: {history['m2']} cannot be fetched from {absent}; nothing is left at "
                              f"{repositories / 'alpha'}. Git says:\n")
    assert "does not appear to be a git repository" in message
    assert os.listdir(repositories) == []


def test_an_unknown_commit_leaves_nothing(history, write_rule, repositories):
    unknown = "1" * 40
    text = rule_text(history, {"alpha": (history.url, "alpha")}).replace(history["m2"], unknown, 1)
    message = failure(write_rule(text=text), repositories)
    assert message.startswith(f"error: {unknown} cannot be fetched from {history.url}; nothing is left at "
                              f"{repositories / 'alpha'}. Git says:\n")
    assert "not our ref" in message
    assert os.listdir(repositories) == []


# The checks of the cut rule on clipped clones


def test_the_remedy_of_the_development_check_makes_a_clone_on_which_it_holds(history, write_rule, repositories,
                                                                             capsys):
    rule = write_rule()
    arguments = ["--development", "--rule", str(rule), "--repositories", str(repositories)]
    with pytest.raises(SystemExit) as raised:
        cut_rule.main(arguments)
    command = shlex.split(raised.value.code.split("make a clipped clone with: ", 1)[1])
    assert command[:4] == ["uv", "run", "python", "cases/clip_clones.py"]
    assert clip_clones.main(command[4:]) == 0
    capsys.readouterr()
    assert cut_rule.main(arguments) == 0
    assert capsys.readouterr().out.endswith("the other stretches were not checked\n")


# The script


def test_the_scripts_import_the_standard_library_and_each_other_alone():
    standard = set(sys.stdlib_module_names) | {"__future__"}

    def imported(path: Path) -> set[str]:
        found = set()
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                found.add(node.module)
        return found

    assert imported(CASES / "clip_clones.py") - standard == {"cut_rule"}
    assert imported(CASES / "cut_rule.py") <= standard
