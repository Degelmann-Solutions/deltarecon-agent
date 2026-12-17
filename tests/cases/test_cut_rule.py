"""Tests of the cut rule and of the script that checks it, ``cases/cut_rule.py``.

The script runs on a small history written here, never on a clone under ``repositories/``, and
without network. The main line of the history, oldest first, is ``m0`` to ``m9``; the side line
``s1``, ``s2`` leaves it after ``m2`` and comes back with the merge ``m5``, so ``s1`` and ``s2``
are ancestors of ``m5`` that are not on its first-parent chain. The branch ``later`` adds ``x1``
on top of ``m9``. The rule of the core ``alpha`` has the stretches ``m0`` to ``m2``, ``m3`` to
``m6`` and ``m6`` to ``m9`` at target length 2.

The full check runs on full clones of the history. The check of the development stretch alone,
``--development``, runs on clipped clones, which the tests make with Git as the clip script
does: one branch ``development`` at the last development state, fetched without tags into an
empty repository.

Of the committed rule the stretches are pinned, since they never change, and the development stretch
of GETTSIM is compared with the fetch script of its adapter. Target lengths and numbers of sections
are left out, so that an adjustment of a target length breaks no test.
"""
from __future__ import annotations

import importlib.util
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from fractions import Fraction
from math import floor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "cases" / "cut_rule.py"
COMMITTED_RULE = ROOT / "cases" / "cut_rule.toml"
FETCH_SCRIPT = ROOT / "cores" / "gettsim" / "fetch.py"


def load(name: str, path: Path):
    """The module at ``path``, under ``name``; ``cases/`` and ``cores/`` are no packages."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cut_rule = load("cut_rule", SCRIPT)
DEFAULTS = (cut_rule.RULE, cut_rule.REPOSITORIES)  # before ``isolated`` replaces them

STRETCHES = ("development", "measurement", "acceptance")
REPOSITORY = "https://example.org/history"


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

    def clone(self, repositories: Path, name: str = "alpha", *options: str) -> Path:
        repositories.mkdir(parents=True, exist_ok=True)
        clone = repositories / name
        git(repositories, "clone", "--quiet", "--no-checkout", *options, self.folder.as_uri(), str(clone))
        return clone

    def clip(self, repositories: Path, last: str, name: str = "alpha") -> Path:
        """A clipped clone that ends at the state ``last``."""
        clone = repositories / name
        clone.mkdir(parents=True)
        git(clone, "init", "--quiet", "--initial-branch=main")
        git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", self.folder.as_uri(),
            f"{self[last]}:refs/heads/development")
        git(clone, "symbolic-ref", "HEAD", "refs/heads/development")
        return clone


@pytest.fixture(scope="session")
def history(tmp_path_factory) -> History:
    folder = tmp_path_factory.mktemp("cut-rule") / "history"
    folder.mkdir()
    git(folder, "init", "--quiet", "--initial-branch=main")
    # A clone may ask for part of the history only, and a clipped clone for a single commit.
    git(folder, "config", "uploadpack.allowFilter", "true")
    git(folder, "config", "uploadpack.allowAnySHA1InWant", "true")
    states = {}

    def commit(name: str) -> None:
        git(folder, "commit", "--quiet", "--allow-empty", "--message", name)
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
    """No test reads the committed rule or a clone under ``repositories/`` by default, and Git
    runs without the configuration of the user."""
    monkeypatch.setattr(cut_rule, "RULE", tmp_path / "no-rule.toml")
    monkeypatch.setattr(cut_rule, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)


def alpha(history: History, **changes) -> dict:
    """The rule of the core ``alpha``; a stretch is (first, last, revisions) by name of state."""
    core = {"repository": REPOSITORY, "target_length": 2,
            "development": ("m0", "m2", 2), "measurement": ("m3", "m6", 3), "acceptance": ("m6", "m9", 3)}
    core.update(changes)
    return core


def rule_text(history: History, cores: dict[str, dict]) -> str:
    lines = ['reservation = "Only the target length may change."']
    for name, core in cores.items():
        lines += ["", f"[cores.{name}]", f'repository = "{core["repository"]}"',
                  f"target_length = {core['target_length']}"]
        for stretch in STRETCHES:
            first, last, revisions = core[stretch]
            lines += [f"[cores.{name}.{stretch}]", f'first = "{history.states.get(first, first)}"',
                      f'last = "{history.states.get(last, last)}"', f"revisions = {revisions}"]
    return "\n".join(lines) + "\n"


@pytest.fixture
def write_rule(tmp_path, history):
    def write(cores: dict[str, dict] | None = None, text: str | None = None) -> Path:
        path = tmp_path / "rule.toml"
        path.write_text(text if text is not None else rule_text(history, cores or {"alpha": alpha(history)}), "utf-8")
        return path
    return write


@pytest.fixture
def repositories(tmp_path) -> Path:
    return tmp_path / "repositories"


def run(rule: Path, repositories: Path, *names: str) -> int:
    return cut_rule.main([*names, "--rule", str(rule), "--repositories", str(repositories)])


def failure(rule: Path, repositories: Path, *names: str) -> str:
    with pytest.raises(SystemExit) as raised:
        run(rule, repositories, *names)
    message = raised.value.code
    assert isinstance(message, str) and message.startswith("error: "), message
    return message


# C1: the rule holds


def test_the_report_lists_the_sections_and_the_states_of_every_stretch(history, write_rule, repositories, capsys):
    history.clone(repositories)
    assert run(write_rule(), repositories) == 0
    h = history
    assert capsys.readouterr().out == f"""\
alpha  {REPOSITORY}  target length 2
  development  2 revisions, 1 section
    section 1  revisions 1 to 2  {h['m0']} {h['m2']}
    state 0  {h['m0']}
    state 1  {h['m1']}
    state 2  {h['m2']}
  measurement  3 revisions, 2 sections
    section 1  revisions 1 to 1  {h['m3']} {h['m4']}
    section 2  revisions 2 to 3  {h['m4']} {h['m6']}
    state 0  {h['m3']}
    state 1  {h['m4']}
    state 2  {h['m5']}
    state 3  {h['m6']}
  acceptance   3 revisions, 2 sections
    section 1  revisions 1 to 1  {h['m6']} {h['m7']}
    section 2  revisions 2 to 3  {h['m7']} {h['m9']}
    state 0  {h['m6']}
    state 1  {h['m7']}
    state 2  {h['m8']}
    state 3  {h['m9']}

the rule holds for alpha
"""


def test_a_bare_clone_holds_too(history, write_rule, repositories, capsys):
    history.clone(repositories, "alpha", "--bare")
    assert run(write_rule(), repositories) == 0
    assert capsys.readouterr().out.endswith("the rule holds for alpha\n")


# C2: a first state off the chain


def test_a_first_state_on_a_merged_side_line_is_refused(history, write_rule, repositories, capsys):
    assert succeeds(history.folder, "merge-base", "--is-ancestor", history["s1"], history["m6"])
    history.clone(repositories)
    rule = write_rule({"alpha": alpha(history, measurement=("s1", "m6", 3))})
    message = failure(rule, repositories)
    assert message == (f"error: alpha, measurement: the first state {history['s1']} is not on the "
                       f"first-parent chain of the last state {history['m6']}")
    assert capsys.readouterr().out == ""


def test_the_script_stops_at_the_first_error(history, write_rule, repositories):
    history.clone(repositories)
    rule = write_rule({"alpha": alpha(history, measurement=("s1", "m6", 3)),
                       "beta": alpha(history)})  # beta has no clone
    assert "alpha, measurement" in failure(rule, repositories)


def test_the_command_writes_the_error_to_standard_error(history, write_rule, repositories):
    history.clone(repositories)
    rule = write_rule({"alpha": alpha(history, acceptance=("s2", "m9", 3))})
    environment = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    done = subprocess.run([sys.executable, str(SCRIPT), "--rule", str(rule), "--repositories", str(repositories)],
                          capture_output=True, text=True, env=environment)
    assert done.returncode != 0
    assert done.stdout == ""
    assert done.stderr == (f"error: alpha, acceptance: the first state {history['s2']} is not on the "
                           f"first-parent chain of the last state {history['m9']}\n")


# C3: a count that differs


def test_a_count_that_differs_names_both_numbers(history, write_rule, repositories):
    history.clone(repositories)
    rule = write_rule({"alpha": alpha(history, development=("m0", "m2", 3))})
    assert failure(rule, repositories) == (f"error: alpha, development: the first-parent chain from {history['m0']} "
                                           f"to {history['m2']} has 2 revisions, the rule expects 3")


# The stretches of a core follow one another


@pytest.mark.parametrize("changes, earlier, later", [
    ({"measurement": ("m1", "m6", 5)}, "development", "measurement"),
    ({"acceptance": ("m5", "m9", 4)}, "measurement", "acceptance"),
    ({"acceptance": ("m0", "m2", 2)}, "measurement", "acceptance"),
    ({"development": ("m6", "m9", 3), "acceptance": ("m0", "m2", 2)}, "development", "measurement"),
], ids=["development and measurement overlap", "measurement and acceptance overlap",
        "acceptance repeats development", "development and acceptance swapped"])
def test_a_stretch_that_does_not_follow_the_one_before_is_refused(
        history, write_rule, repositories, changes, earlier, later):
    history.clone(repositories)
    core = alpha(history, **changes)
    assert failure(write_rule({"alpha": core}), repositories) == (
        f"error: alpha: the {later} stretch does not follow the {earlier} stretch: its first state "
        f"{history[core[later][0]]} neither is nor descends from the last state {history[core[earlier][1]]}")


def test_a_stretch_that_starts_on_another_line_is_refused(history, write_rule, repositories):
    """``m3`` lies beside ``s1`` and ``s2``: no commit is in both stretches, but the main line can
    hold the changes of the side line as other commits, and the merge ``m5`` brings them in."""
    history.clone(repositories)
    rule = write_rule({"alpha": alpha(history, measurement=("m2", "s2", 2), acceptance=("m3", "m9", 6))})
    assert "the acceptance stretch does not follow the measurement stretch" in failure(rule, repositories)


# C4 and C5: the sections


def test_the_sections_cover_every_revision_once_for_any_length():
    for revisions in range(1, 161):
        for target_length in range(1, 46):
            spans = cut_rule.sections(revisions, target_length)
            cut_rule.check_sections(spans, revisions, "test")
            assert len(spans) == max(1, floor(Fraction(revisions, target_length) + Fraction(1, 2)))
            assert [number for first, last in spans for number in range(first, last + 1)] == \
                list(range(1, revisions + 1))
            assert all(after[0] == before[1] + 1 for before, after in zip(spans, spans[1:]))
            lengths = [last - first + 1 for first, last in spans]
            assert max(lengths) - min(lengths) <= 1


@pytest.mark.parametrize("spans, revisions, complaint", [
    ([(1, 2), (4, 5)], 5, "section 2 covers the revisions 4 to 5"),
    ([(1, 3), (3, 5)], 5, "section 2 covers the revisions 3 to 5"),
    ([(1, 0), (1, 5)], 5, "section 1 covers the revisions 1 to 0"),
    ([(1, 4)], 5, "the sections cover the revisions 1 to 4, not 1 to 5"),
    ([(1, 2), (3, 6)], 5, "the sections cover the revisions 1 to 6, not 1 to 5"),
    ([], 5, "the sections cover the revisions 1 to 0, not 1 to 5"),
    ([(1, 1), (2, 5)], 5, "the sections are 1 to 4 revisions long"),
])
def test_sections_that_break_the_rule_are_refused(spans, revisions, complaint):
    with pytest.raises(SystemExit) as raised:
        cut_rule.check_sections(spans, revisions, "alpha, development")
    assert raised.value.code.startswith(f"error: alpha, development: {complaint}")


def test_a_stretch_shorter_than_half_the_target_length_is_one_section():
    for target_length in range(1, 61):
        for revisions in range(1, (target_length + 1) // 2):
            assert 2 * revisions < target_length
            assert cut_rule.sections(revisions, target_length) == [(1, revisions)]


def test_the_number_of_sections_at_target_length_20():
    counts = {35: 2, 40: 2, 60: 3, 100: 5, 135: 7, 180: 9, 148: 7, 222: 11, 371: 19}
    assert {revisions: cut_rule.section_count(revisions, 20) for revisions in counts} == counts


def test_the_sections_are_counted_from_the_first_state():
    assert cut_rule.sections(35, 20) == [(1, 17), (18, 35)]
    assert cut_rule.sections(135, 20) == [(1, 19), (20, 38), (39, 57), (58, 77), (78, 96), (97, 115), (116, 135)]


# C6: the clone


def full_remedy(url: str, folder: Path, name: str = "alpha") -> str:
    return (f"the full check reads a full clone outside the working tree; make one with: "
            f"git clone --no-checkout {url} {folder / name} and check it with --repositories {folder}; "
            f"a clipped clone is checked with --development")


def test_a_missing_clone_is_named_with_the_command_that_makes_a_full_clone(history, write_rule, repositories):
    """The printed command makes a full clone, and on it the rule holds."""
    clone = repositories / "alpha"
    rule = write_rule({"alpha": alpha(history, repository=history.folder.as_uri())})
    message = failure(rule, repositories)
    assert message == (f"error: there is no clone of alpha: {clone} does not exist; "
                       f"{full_remedy(history.folder.as_uri(), repositories)}")
    command = shlex.split(message.split("make one with: ", 1)[1].split(" and check it with", 1)[0])
    assert command[:3] == ["git", "clone", "--no-checkout"] and not any("--filter" in part for part in command)
    repositories.mkdir()
    git(repositories, *command[1:])
    assert run(rule, repositories) == 0


def test_a_full_clone_is_never_sent_into_the_working_tree(history, write_rule, tmp_path, monkeypatch):
    """When the folder of the clones lies inside the working tree, as ``repositories/`` does, the
    remedy names the folder of the full clones beside the repository."""
    tree, full_clones = tmp_path / "tree", tmp_path / "clones"
    monkeypatch.setattr(cut_rule, "WORKING_TREE", tree)
    monkeypatch.setattr(cut_rule, "FULL_CLONES", full_clones)
    repositories = tree / "repositories"
    history.clip(repositories, "m2")
    message = failure(write_rule(), repositories)
    assert message == (f"error: {repositories / 'alpha'} holds no commit {history['m3']}, the first state of the "
                       f"measurement stretch of alpha; {full_remedy(REPOSITORY, full_clones)}")


def test_a_full_clone_that_is_there_is_named_with_the_check_alone(history, write_rule, tmp_path, monkeypatch, capsys):
    """Git refuses to clone into a folder that exists, so the remedy names only the check."""
    tree, full_clones = tmp_path / "tree", tmp_path / "clones"
    monkeypatch.setattr(cut_rule, "WORKING_TREE", tree)
    monkeypatch.setattr(cut_rule, "FULL_CLONES", full_clones)
    repositories = tree / "repositories"
    history.clip(repositories, "m2")
    history.clone(full_clones)
    rule = write_rule()
    message = failure(rule, repositories)
    assert message == (f"error: {repositories / 'alpha'} holds no commit {history['m3']}, the first state of the "
                       f"measurement stretch of alpha; the full check reads a full clone outside the working tree; "
                       f"check the one at {full_clones / 'alpha'} with --repositories {full_clones}; "
                       f"a clipped clone is checked with --development")
    assert "git clone" not in message
    assert run(rule, full_clones) == 0


def test_the_printed_command_quotes_the_path(history, write_rule, tmp_path):
    repositories = tmp_path / "two words"
    command = failure(write_rule(), repositories).split("make one with: ", 1)[1].split(" and check it with", 1)[0]
    assert shlex.split(command)[-2:] == [REPOSITORY, str(repositories / "alpha")]


def test_a_shallow_clone_is_named_with_the_command_that_makes_a_full_clone(history, write_rule, repositories):
    clone = history.clone(repositories, "alpha", "--depth", "2")
    assert failure(write_rule(), repositories) == (
        f"error: the history of {clone} is cut off (a shallow clone); the full check reads a full clone outside the "
        f"working tree; move {clone} away, then make one with: git clone --no-checkout {REPOSITORY} {clone} and "
        f"check it with --repositories {repositories}; a clipped clone is checked with --development")


def test_a_missing_commit_is_named_and_not_fetched(history, write_rule, repositories):
    clone = history.clone(repositories, "alpha", "--filter=blob:none", "--single-branch", "--branch", "main")
    assert git(clone, "config", "remote.origin.promisor") == "true"
    rule = write_rule({"alpha": alpha(history, acceptance=("m6", "x1", 4))})
    message = failure(rule, repositories)
    assert message == (
        f"error: {clone} holds no commit {history['x1']}, the last state of the acceptance stretch of alpha; "
        f"the full check reads a full clone outside the working tree; move {clone} away, then make one with: "
        f"git clone --no-checkout {REPOSITORY} {clone} and check it with --repositories {repositories}; "
        f"a clipped clone is checked with --development")
    assert not succeeds(clone, "cat-file", "-e", history["x1"], lazy_fetch=False)


def test_the_full_check_refuses_a_clipped_clone(history, write_rule, repositories):
    history.clip(repositories, "m2")
    assert failure(write_rule(), repositories).startswith(
        f"error: {repositories / 'alpha'} holds no commit {history['m3']}, the first state of the measurement stretch")


@pytest.mark.parametrize("content, complaint", [
    ("nothing", "exists and has no Git folder of its own; it is no clone"),
    ("file", "exists and has no Git folder of its own; it is no clone"),
    ("empty git folder", "the Git folder of {clone} cannot be read; Git says:\nfatal: not a git repository"),
    ("git folder of another", "exists and has no Git folder of its own; it is no clone"),
])
def test_a_folder_without_a_git_folder_of_its_own_is_refused(history, write_rule, tmp_path, content, complaint):
    """The folder lies in a repository that holds the whole history: had Git acted on that
    repository, the rule would hold."""
    outer = tmp_path / "outer"
    git(tmp_path, "clone", "--quiet", history.folder.as_uri(), str(outer))
    repositories = outer / "repositories"
    clone = repositories / "alpha"
    if content == "file":
        repositories.mkdir()
        clone.write_text("no clone\n", "utf-8")
    else:
        clone.mkdir(parents=True)
        if content == "empty git folder":
            (clone / ".git").mkdir()
        if content == "git folder of another":
            (clone / ".git").write_text(f"gitdir: {outer / '.git'}\n", "utf-8")
    message = failure(write_rule(), repositories)
    assert complaint.format(clone=clone) in message


def test_a_clone_git_refuses_to_open_is_named_with_the_reason_of_git(
        history, write_rule, repositories, tmp_path, monkeypatch):
    history.clone(repositories, "alpha", "--bare")
    configuration = tmp_path / "configuration"
    configuration.write_text("[safe]\n\tbareRepository = explicit\n", "utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(configuration))
    message = failure(write_rule(), repositories)
    assert f"the Git folder of {repositories / 'alpha'} cannot be read; Git says:\n" in message
    assert "safe.bareRepository" in message and "no clone" not in message


def test_variables_that_name_another_repository_are_ignored(history, write_rule, repositories, tmp_path, monkeypatch):
    history.clone(repositories)
    other, objects = tmp_path / "other", tmp_path / "objects"
    other.mkdir()
    objects.mkdir()
    git(other, "init", "--quiet")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_OBJECT_DIRECTORY", str(objects))
    assert run(write_rule(), repositories) == 0


# The development stretch alone, on a clipped clone


def development(rule: Path, repositories: Path, *names: str) -> int:
    return run(rule, repositories, "--development", *names)


def development_failure(rule: Path, repositories: Path, *names: str) -> str:
    return failure(rule, repositories, "--development", *names)


def test_the_development_check_reports_the_development_stretch_alone(history, write_rule, repositories, capsys):
    history.clip(repositories, "m2")
    assert development(write_rule(), repositories) == 0
    h = history
    assert capsys.readouterr().out == f"""\
alpha  {REPOSITORY}  target length 2
  development  2 revisions, 1 section
    section 1  revisions 1 to 2  {h['m0']} {h['m2']}
    state 0  {h['m0']}
    state 1  {h['m1']}
    state 2  {h['m2']}

the rule holds for the development stretch of alpha; the other stretches were not checked
"""


def test_the_development_check_holds_where_measurement_starts_at_the_last_development_state(
        history, write_rule, repositories, capsys):
    """The clipped clone holds the first state of the measurement stretch, since it is the last
    development state, and no later one."""
    rule = write_rule({"alpha": alpha(history, development=("m0", "m3", 3))})
    clone = history.clip(repositories, "m3")
    assert succeeds(clone, "cat-file", "-e", history["m3"], lazy_fetch=False)
    assert not any(succeeds(clone, "cat-file", "-e", history[name], lazy_fetch=False) for name in ("m4", "m6", "m9"))
    assert development(rule, repositories) == 0
    out = capsys.readouterr().out
    assert "  development  3 revisions, 2 sections\n" in out and "measurement" not in out
    assert out.endswith("\nthe rule holds for the development stretch of alpha; the other stretches were not checked\n")


def clip_remedy(clone: Path, rule: Path, repositories: Path, move: bool = True) -> str:
    first = f"move {clone} away, then " if move else ""
    return (f"{first}make a clipped clone with: uv run python cases/clip_clones.py --rule {rule} "
            f"--repositories {repositories} alpha")


def add_unreachable_later_commit(clone: Path, history: History) -> None:
    git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", history.folder.as_uri(),
        f"{history['x1']}:refs/heads/gone")
    git(clone, "update-ref", "-d", "refs/heads/gone")
    assert git(clone, "for-each-ref") == f"{history['m2']} commit\trefs/heads/development"


def borrow_from_a_full_clone(clone: Path, history: History) -> None:
    full = history.clone(clone.parent.parent / "elsewhere", "alpha")
    (clone / ".git" / "objects" / "info" / "alternates").write_text(f"{full / '.git' / 'objects'}\n", "utf-8")


@pytest.mark.parametrize("make, count", [
    (lambda history, repositories: history.clone(repositories), 10),
    (lambda history, repositories: add_unreachable_later_commit(history.clip(repositories, "m2"), history), 10),
    (lambda history, repositories: borrow_from_a_full_clone(history.clip(repositories, "m2"), history), 10),
], ids=["full clone", "unreachable later commit", "alternates"])
def test_the_development_check_refuses_a_clone_with_later_history(history, write_rule, repositories, make, count):
    """Every commit after ``m2`` counts, reachable or not, in the clone or in its alternates: ``s1``,
    ``s2``, ``m3`` to ``m9`` and ``x1``."""
    make(history, repositories)
    clone, rule = repositories / "alpha", write_rule()
    assert development_failure(rule, repositories) == (
        f"error: {clone} holds history after the last development state {history['m2']}: {count} commits that are "
        f"neither that state nor one of its ancestors; {clip_remedy(clone, rule, repositories)}")


def test_the_later_commits_of_a_clone_are_counted_without_naming_a_later_state(history, repositories):
    clone = history.clip(repositories, "m2")
    assert cut_rule.later_commits(clone, history["m2"]) == 0
    assert cut_rule.later_commits(clone, history["m1"]) == 1  # m2 comes after m1
    add_unreachable_later_commit(clone, history)
    assert cut_rule.later_commits(clone, history["m2"]) == 10


def test_the_development_check_without_a_clone_names_the_clip_script(history, write_rule, repositories):
    rule = write_rule()
    clone = repositories / "alpha"
    assert development_failure(rule, repositories) == (
        f"error: there is no clone of alpha: {clone} does not exist; "
        f"{clip_remedy(clone, rule, repositories, move=False)}")


def test_the_development_check_on_a_shallow_clone_names_the_clip_script(history, write_rule, repositories):
    rule = write_rule()
    clone = history.clone(repositories, "alpha", "--depth", "2")
    assert development_failure(rule, repositories) == (
        f"error: the history of {clone} is cut off (a shallow clone); {clip_remedy(clone, rule, repositories)}")


def test_the_development_check_on_a_clone_without_the_stretch_names_the_clip_script(history, write_rule, repositories):
    rule = write_rule({"alpha": alpha(history, development=("m0", "m3", 3))})
    clone = history.clip(repositories, "m2")
    assert development_failure(rule, repositories) == (
        f"error: {clone} holds no commit {history['m3']}, the last state of the development stretch of alpha; "
        f"{clip_remedy(clone, rule, repositories)}")


def test_the_clip_command_names_only_the_options_that_differ(history, write_rule, repositories, monkeypatch):
    rule = write_rule()
    monkeypatch.setattr(cut_rule, "RULE", rule)
    monkeypatch.setattr(cut_rule, "REPOSITORIES", repositories)
    with pytest.raises(SystemExit) as raised:
        cut_rule.main(["--development"])
    assert raised.value.code.endswith("make a clipped clone with: uv run python cases/clip_clones.py alpha")


def test_no_remedy_makes_a_partial_clone_or_brings_later_history_into_the_clones(
        history, write_rule, tmp_path, monkeypatch):
    """Every remedy either makes a full clone outside the working tree or names the clip script."""
    tree = tmp_path / "tree"
    monkeypatch.setattr(cut_rule, "WORKING_TREE", tree)
    monkeypatch.setattr(cut_rule, "FULL_CLONES", tmp_path / "clones")
    repositories = tree / "repositories"
    rule = write_rule()
    messages = [failure(rule, repositories), development_failure(rule, repositories)]
    history.clone(repositories, "alpha", "--depth", "2")
    messages += [failure(rule, repositories), development_failure(rule, repositories)]
    git(repositories, "clone", "--quiet", "--no-checkout", history.folder.as_uri(), "full")
    (repositories / "alpha").rename(tmp_path / "shallow")
    (repositories / "full").rename(repositories / "alpha")
    messages.append(development_failure(rule, repositories))
    (repositories / "alpha").rename(tmp_path / "full")
    history.clip(repositories, "m2")
    messages.append(failure(rule, repositories))
    for message in messages:
        assert "--filter" not in message and "fetch" not in message and "unshallow" not in message, message
        remedy = message.split("; ", 1)[1]
        assert "make a clipped clone with: uv run python cases/clip_clones.py" in remedy or \
            f"git clone --no-checkout {REPOSITORY} {tmp_path / 'clones' / 'alpha'} " in remedy, message
        assert f"git clone --no-checkout {REPOSITORY} {repositories}" not in remedy, message


# C7: every core of the rule, or some only


def test_every_core_of_the_rule_is_checked(history, write_rule, repositories, capsys):
    history.clone(repositories, "alpha")
    history.clone(repositories, "beta")
    assert run(write_rule({"alpha": alpha(history), "beta": alpha(history)}), repositories) == 0
    out = capsys.readouterr().out
    assert f"alpha  {REPOSITORY}" in out and f"\n\nbeta  {REPOSITORY}" in out
    assert out.endswith("\nthe rule holds for alpha, beta\n")
    wrong = write_rule({"alpha": alpha(history), "beta": alpha(history, acceptance=("m6", "m9", 4))})
    assert failure(wrong, repositories).startswith("error: beta, acceptance: ")
    assert "the rule holds" not in capsys.readouterr().out


def test_without_options_the_committed_rule_and_the_folder_of_the_clones_are_used(
        history, write_rule, repositories, monkeypatch, capsys):
    fetch = load("gettsim_fetch", FETCH_SCRIPT)
    assert DEFAULTS == (COMMITTED_RULE, fetch.REPOSITORIES)
    assert fetch.CLONE_NAME in cut_rule.load_rule(COMMITTED_RULE)
    history.clone(repositories)
    monkeypatch.setattr(cut_rule, "RULE", write_rule())
    monkeypatch.setattr(cut_rule, "REPOSITORIES", repositories)
    assert cut_rule.main([]) == 0
    assert capsys.readouterr().out.endswith("the rule holds for alpha\n")


def test_named_cores_only_are_checked(history, write_rule, repositories, capsys):
    history.clone(repositories, "beta")
    rule = write_rule({"alpha": alpha(history), "beta": alpha(history)})
    assert run(rule, repositories, "beta") == 0
    out = capsys.readouterr().out
    assert out.startswith(f"beta  {REPOSITORY}  target length 2\n")
    assert "alpha" not in out
    assert "there is no clone of alpha" in failure(rule, repositories)


def test_an_unknown_core_is_an_error(history, write_rule, repositories):
    rule = write_rule({"alpha": alpha(history), "beta": alpha(history)})
    assert failure(rule, repositories, "beta", "gamma") == "error: the rule names no core gamma; it names alpha, beta"


# The form of the rule


@pytest.mark.parametrize("edit, complaint", [
    (lambda text: text.replace('reservation = "Only the target length may change."\n', ""),
     "has no key reservation"),
    (lambda text: text.replace("[cores.alpha.acceptance]", "[cores.alpha.later]"),
     "the core alpha of the rule has no key acceptance"),
    (lambda text: text + "colour = 1\n", "the acceptance stretch of alpha has a key colour the rule does not know"),
    (lambda text: text.replace("target_length = 2", "target_length = true"), "the target length of alpha is True"),
    (lambda text: text.replace("target_length = 2", "target_length = 0"), "the target length of alpha is 0"),
    (lambda text: text.replace("revisions = 2", "revisions = 2.0"),
     "the number of revisions of the development stretch of alpha is 2.0"),
    (lambda text: text.replace("cores.alpha", "cores.al_pha/"), "is no valid TOML"),
    (lambda text: text.replace("cores.alpha", 'cores."../alpha"'), "has a name that is no folder name"),
])
def test_a_rule_of_the_wrong_form_is_refused(history, write_rule, repositories, edit, complaint):
    text = edit(rule_text(history, {"alpha": alpha(history)}))
    assert complaint in failure(write_rule(text=text), repositories)


def test_a_state_must_be_a_full_hash(history, write_rule, repositories):
    rule = write_rule({"alpha": alpha(history, development=(history["m0"][:12], "m2", 2))})
    assert failure(rule, repositories) == (f"error: the first state of the development stretch of alpha is "
                                           f"'{history['m0'][:12]}', not a full hash")


def test_a_rule_that_is_not_utf_8_is_an_error(tmp_path, repositories):
    rule = tmp_path / "rule.toml"
    rule.write_bytes(b"# \xff\n")
    assert "is no valid TOML" in failure(rule, repositories)


def test_a_missing_rule_is_an_error(tmp_path, repositories):
    assert "cannot be read" in failure(tmp_path / "absent.toml", repositories)


# The committed rule


def test_the_stretches_of_the_committed_rule_never_change():
    """A failure here means that a boundary moved, which the rule forbids; never adapt these values."""
    cores = cut_rule.load_rule(COMMITTED_RULE)
    assert {name: core["repository"] for name, core in cores.items()} == {
        "gettsim": "https://github.com/ttsim-dev/gettsim",
        "oasislmf": "https://github.com/OasisLMF/OasisLMF",
        "delib-testbed": "https://github.com/Degelmann-Solutions/delib-testbed"}
    keys = ("first", "last", "revisions")
    assert {name: [tuple(core[stretch][key] for key in keys) for stretch in STRETCHES]
            for name, core in cores.items()} == {
        "gettsim": [
            ("1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3", "a915aaed9539b6090d61d357af70584210e50d57", 35),
            ("afb16ed776e60ed9ce07968a349cb1d4db5e835f", "d1f7b3ff464a74600892d8d42bb7635e3d32c575", 40),
            ("d1f7b3ff464a74600892d8d42bb7635e3d32c575", "245ee83f9186e2aecdd787e021e4594e52be8e44", 60),
        ],
        "oasislmf": [
            ("75b1b6bc260c21056d6d03cd0f0b5a0bd34b711b", "1153de88863b2356a900e1249681a5feb086fc61", 100),
            ("94650191371857517f859ebabeb7a8acce3373b7", "9f8a08bf82a319206224b56bd5064a35d2b16a5a", 135),
            ("066586bbe817a4fb2ba0b42b64f61ad6a31fea2c", "5922b7b51a24308008a6178be50f013bc7e16e55", 180),
        ],
        "delib-testbed": [
            ("3efd34e37467ee6fcbce5094d8d8e6e6ad91d8f3", "6c6596c3dfcacf3904ab92d40533413778f33424", 148),
            ("6c6596c3dfcacf3904ab92d40533413778f33424", "822aab0bb75db1714f95111ad4d0bd6a1f099317", 222),
            ("822aab0bb75db1714f95111ad4d0bd6a1f099317", "d04550742f1928d1a2318e7a29c4497eed3c6f84", 371),
        ],
    }


def test_the_development_stretch_of_gettsim_is_the_one_its_adapter_fetches():
    fetch = load("gettsim_fetch", FETCH_SCRIPT)
    gettsim = cut_rule.load_rule(COMMITTED_RULE)["gettsim"]
    assert gettsim["repository"] == fetch.REPOSITORY_URL
    assert (gettsim["development"]["first"], gettsim["development"]["last"]) == (fetch.FIRST_STATE, fetch.LAST_STATE)
