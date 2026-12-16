"""Tests of the cut rule and of the script that checks it, ``cases/cut_rule.py``.

The script runs on a small history written here, never on a clone under ``repositories/``, and
without network. The main line of the history, oldest first, is ``m0`` to ``m9``; the side line
``s1``, ``s2`` leaves it after ``m2`` and comes back with the merge ``m5``, so ``s1`` and ``s2``
are ancestors of ``m5`` that are not on its first-parent chain. The branch ``later`` adds ``x1``
on top of ``m9``. The rule of the core ``alpha`` has the stretches ``m0`` to ``m2``, ``m3`` to
``m6`` and ``m6`` to ``m9`` at target length 2.

Of the committed rule only the form is tested, and the development stretch of GETTSIM against the
fetch script of its adapter; never its numbers of sections, so that an adjustment of a target
length breaks no test.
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


@pytest.fixture(scope="session")
def history(tmp_path_factory) -> History:
    folder = tmp_path_factory.mktemp("cut-rule") / "history"
    folder.mkdir()
    git(folder, "init", "--quiet", "--initial-branch=main")
    # A clone may ask for part of the history only, and for a single commit later on.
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


def test_stretches_that_share_a_revision_are_refused(history, write_rule, repositories):
    history.clone(repositories)
    rule = write_rule({"alpha": alpha(history, acceptance=("m5", "m9", 4))})
    assert failure(rule, repositories) == (f"error: alpha: the measurement and the acceptance stretch share 1 revision, "
                                           f"the first of them the one to {history['m6']}")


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


def test_a_missing_clone_is_named_with_the_command_that_clones_it(history, write_rule, repositories):
    clone = repositories / "alpha"
    assert failure(write_rule(), repositories) == (
        f"error: there is no clone of alpha: {clone} does not exist; clone it with: "
        f"git clone --filter=blob:none --no-checkout {REPOSITORY} {clone}")


@pytest.mark.parametrize("content, complaint", [
    ("nothing", "exists and has no Git folder of its own; it is no clone"),
    ("file", "exists and has no Git folder of its own; it is no clone"),
    ("empty git folder", "the Git folder of {clone} cannot be read; it is no clone"),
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
    message = failure(write_rule(), repositories)
    assert complaint.format(clone=clone) in message


def test_a_shallow_clone_is_named_with_the_command_that_completes_it(history, write_rule, repositories):
    clone = history.clone(repositories, "alpha", "--depth", "2")
    assert failure(write_rule(), repositories) == (
        f"error: the history of {clone} is cut off (a shallow clone); complete it with: "
        f"git -C {clone} fetch --unshallow")


def test_a_missing_commit_is_named_and_not_fetched(history, write_rule, repositories):
    clone = history.clone(repositories, "alpha", "--filter=blob:none", "--single-branch", "--branch", "main")
    assert git(clone, "config", "remote.origin.promisor") == "true"
    rule = write_rule({"alpha": alpha(history, acceptance=("m6", "x1", 4))})
    message = failure(rule, repositories)
    assert message == (
        f"error: {clone} holds no commit {history['x1']}, the last state of the acceptance stretch of alpha; "
        f"fetch it with: git -C {clone} fetch --filter=blob:none origin {history['x1']}")
    assert not succeeds(clone, "cat-file", "-e", history["x1"], lazy_fetch=False)
    # The command the message names brings the commit into this clone of a single branch.
    command = shlex.split(message.split("fetch it with: ", 1)[1])
    assert command[:3] == ["git", "-C", str(clone)]
    git(clone, *command[3:])
    assert succeeds(clone, "cat-file", "-e", history["x1"], lazy_fetch=False)


# C7: some cores only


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


def test_a_missing_rule_is_an_error(tmp_path, repositories):
    assert "cannot be read" in failure(tmp_path / "absent.toml", repositories)


# The committed rule


def test_the_committed_rule_has_its_form():
    cores = cut_rule.load_rule(COMMITTED_RULE)
    assert list(cores) == ["gettsim", "oasislmf", "delib-testbed"]
    for core in cores.values():
        assert core["repository"].startswith("https://github.com/")
        for stretch in STRETCHES:
            assert all(cut_rule.FULL_HASH.fullmatch(core[stretch][key]) for key in ("first", "last"))


def test_the_development_stretch_of_gettsim_is_the_one_its_adapter_fetches():
    fetch = load("gettsim_fetch", FETCH_SCRIPT)
    gettsim = cut_rule.load_rule(COMMITTED_RULE)["gettsim"]
    assert gettsim["repository"] == fetch.REPOSITORY_URL
    assert (gettsim["development"]["first"], gettsim["development"]["last"]) == (fetch.FIRST_STATE, fetch.LAST_STATE)
