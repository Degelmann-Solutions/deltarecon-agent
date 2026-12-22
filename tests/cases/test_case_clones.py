"""Tests of the script that makes a clone for each end state of the cases of a case list,
``cases/case_clones.py``.

The script runs on a small history written here and on case lists written by hand, without network
and never on a folder under ``repositories/``. The main line, oldest first, is ``m0`` to ``m6``. The
rule of the core ``alpha`` has the stretches ``m0`` to ``m4``, ``m4`` to ``m5`` and ``m5`` to
``m6``, so its clipped clone ends at ``m4``.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

CASES = Path(__file__).resolve().parents[2] / "cases"


def load(name: str, path: Path):
    """The module at ``path``, under ``name``; ``cases/`` is no package."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cut_rule = load("cut_rule", CASES / "cut_rule.py")  # in the order in which they import each other
clip_clones = load("clip_clones", CASES / "clip_clones.py")
case_clones = load("case_clones", CASES / "case_clones.py")

BRANCH = "refs/heads/case"
STATES = tuple(f"m{number}" for number in range(7))
STRETCHES = {"development": ("m0", "m4", 4), "measurement": ("m4", "m5", 1), "acceptance": ("m5", "m6", 1)}


def git(folder: Path, *arguments: str) -> str:
    """The output of a Git command in ``folder``, with no configuration of the user. Lazy fetching is allowed."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
                   "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, env=environment)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8").strip()


@dataclass(frozen=True)
class History:
    """The states by name, the folder of the clipped clone and that of the full clone."""

    states: dict[str, str]
    clipped: Path
    full: Path

    def __getitem__(self, name: str) -> str:
        return self.states[name]


@pytest.fixture(scope="session")
def history(tmp_path_factory) -> History:
    folder = tmp_path_factory.mktemp("case-clones")
    source, clipped = folder / "history", folder / "clipped" / "alpha"
    source.mkdir()
    git(source, "init", "--quiet", "--initial-branch=main")
    states = {}
    for name in STATES:
        (source / f"{name}.txt").write_text(f"{name}\n", "utf-8")
        git(source, "add", "--all")
        git(source, "commit", "--quiet", "--message", name)
        states[name] = git(source, "rev-parse", "HEAD")
    clipped.mkdir(parents=True)  # as the clip script makes it
    git(clipped, "init", "--quiet", "--initial-branch=main")
    git(clipped, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", source.as_uri(),
        f"{states['m4']}:refs/heads/development")
    git(clipped, "symbolic-ref", "HEAD", "refs/heads/development")
    (folder / "full").mkdir()
    git(folder / "full", "clone", "--quiet", "--no-checkout", source.as_uri(), "alpha")
    return History(states, folder / "clipped", folder / "full")


@pytest.fixture(autouse=True)
def tree(monkeypatch, tmp_path) -> Path:
    """The working tree the script sees, an empty folder: no test reads the committed rule or a folder of this
    repository, and Git runs without the configuration of the user."""
    folder = tmp_path / "tree"
    folder.mkdir()
    monkeypatch.setattr(cut_rule, "WORKING_TREE", folder)
    monkeypatch.setattr(cut_rule, "RULE", tmp_path / "no-rule.toml")
    monkeypatch.setattr(cut_rule, "REPOSITORIES", folder / "repositories")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    return folder


@pytest.fixture
def rule(history, tmp_path) -> Path:
    lines = ['reservation = "Only the target length may change."', "[cores.alpha]",
             'repository = "https://example.org/history"', "target_length = 2"]
    for stretch, (first, last, revisions) in STRETCHES.items():
        lines += [f"[cores.alpha.{stretch}]", f'first = "{history[first]}"', f'last = "{history[last]}"',
                  f"revisions = {revisions}"]
    path = tmp_path / "rule.toml"
    path.write_text("\n".join(lines) + "\n", "utf-8")
    return path


def case(history: History, state: str, stretch: str) -> dict:
    """What the script reads of a case that ends at ``state``."""
    number = STATES.index(state) - STATES.index(STRETCHES[stretch][0])
    return {"id": f"alpha/{stretch}/a", "newer": {"state": number, "commit": history[state]}}


@pytest.fixture
def write_list(history, tmp_path):
    """Write a case list whose cases, and those over merged sections, end at the states named; ``members``
    replace members of the list."""
    def write(ends: tuple[str, ...], merged_ends: tuple[str, ...] = (), stretch: str = "development",
              **members) -> Path:
        document = {"document": "case_list", "core": "alpha", "stretch": stretch,
                    "cases": [case(history, state, stretch) for state in ends],
                    "merged": [case(history, state, stretch) for state in merged_ends], **members}
        path = tmp_path / "list.json"
        path.write_text(json.dumps(document), "utf-8")
        return path
    return write


def command(listed: Path, rule: Path, clones: Path, repositories: Path) -> list[str]:
    return [str(listed), "--rule", str(rule), "--clones", str(clones), "--repositories", str(repositories)]


def failure(arguments: list[str]) -> str:
    with pytest.raises(SystemExit) as raised:
        case_clones.main(arguments)
    message = raised.value.code
    assert isinstance(message, str) and message.startswith("error: "), message
    return message


def assert_ends_at(clone: Path, history: History, last: str) -> None:
    """``clone`` holds the state ``last`` and its ancestors with every file, and nothing later."""
    held = STATES[:STATES.index(last) + 1]
    assert git(clone, "rev-list", BRANCH).split() == [history[name] for name in reversed(held)]
    for name in held:
        assert git(clone, "show", "--format=%s", "--name-only", history[name]).split() == [name, f"{name}.txt"]
        assert git(clone, "show", f"{history[name]}:{name}.txt") == name
    for name in STATES[len(held):]:  # lazy fetching is allowed: there is no remote to ask
        with pytest.raises(AssertionError):
            git(clone, "show", history[name])
    assert git(clone, "for-each-ref", "--format=%(refname) %(objectname)") == f"{BRANCH} {history[last]}"
    assert git(clone, "symbolic-ref", "HEAD") == BRANCH
    assert "remote." not in git(clone, "config", "--local", "--list")
    listed = git(clone, "cat-file", "--batch-all-objects", "--batch-check=%(objecttype)").splitlines()
    assert listed.count("commit") == len(held)


def snapshot(folder: Path) -> dict[str, bytes | None]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
            for path in sorted(folder.rglob("*"))}


def test_there_is_one_clone_per_end_state(history, rule, write_list, tmp_path, capsys):
    """Three cases end at m2 and one at m3, and one over merged sections ends at m4: three clones."""
    clones = tmp_path / "clones"
    listed = write_list(("m2", "m3", "m2", "m2"), ("m4", "m2"))
    assert case_clones.main(command(listed, rule, clones, history.clipped)) == 0
    assert capsys.readouterr().out.splitlines() == [
        *(f"made {clones / 'alpha' / history[name]}, which ends at state {number}"
          for number, name in ((2, "m2"), (3, "m3"), (4, "m4"))), "case clones: 3"]
    assert sorted(os.listdir(clones / "alpha")) == sorted(history[name] for name in ("m2", "m3", "m4"))
    for name in ("m2", "m3", "m4"):
        assert_ends_at(clones / "alpha" / history[name], history, name)


def test_a_right_clone_is_accepted_and_stays_as_it_is(history, rule, write_list, tmp_path, capsys, monkeypatch):
    clones = tmp_path / "clones"
    arguments = command(write_list(("m2",)), rule, clones, history.clipped)
    assert case_clones.main(arguments) == 0
    before = snapshot(clones)
    capsys.readouterr()
    monkeypatch.setattr(clip_clones, "make", None)  # no fetch, from wherever
    assert case_clones.main(arguments) == 0
    assert capsys.readouterr().out == (f"accepted {clones / 'alpha' / history['m2']}, which ends at state 2\n"
                                       "case clones: 1\n")
    assert snapshot(clones) == before


def test_a_later_commit_in_a_clone_is_named_and_the_folder_left(history, rule, write_list, tmp_path):
    clones = tmp_path / "clones"
    arguments = command(write_list(("m2",)), rule, clones, history.clipped)
    assert case_clones.main(arguments) == 0
    clone = clones / "alpha" / history["m2"]
    git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", str(history.clipped / "alpha"),
        f"{history['m3']}:refs/heads/gone")
    git(clone, "update-ref", "-d", "refs/heads/gone")
    before = snapshot(clone)
    assert failure(arguments) == (
        f"error: {clone} is no case clone of alpha and stays as it is; move it away and run the script again. What is "
        "wrong: it holds history after the end state of its cases: 1 commit that is neither that state nor one of its "
        "ancestors")
    assert snapshot(clone) == before


def test_a_clipped_clone_is_no_case_clone(history, rule, write_list, tmp_path):
    """The branch of a case clone has a name of its own, so neither kind is taken for the other."""
    clone = tmp_path / "clones" / "alpha" / history["m4"]
    clone.parent.mkdir(parents=True)
    git(clone.parent, "init", "--quiet", "--initial-branch=main", str(clone))
    git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", str(history.clipped / "alpha"),
        f"{history['m4']}:refs/heads/development")
    git(clone, "symbolic-ref", "HEAD", "refs/heads/development")
    assert clip_clones.problem(clone, history["m4"]) is None
    message = failure(command(write_list(("m4",)), rule, tmp_path / "clones", history.clipped))
    assert message.endswith(f"What is wrong: it has the ref refs/heads/development besides {BRANCH}")


def test_the_folders_of_a_development_stretch_have_defaults(history, rule, write_list, tree, monkeypatch):
    monkeypatch.setattr(cut_rule, "RULE", rule)
    (tree / "repositories").symlink_to(history.clipped)
    assert case_clones.main([str(write_list(("m2",)))]) == 0
    assert_ends_at(tree / "case-clones" / "alpha" / history["m2"], history, "m2")


def test_a_list_without_a_case_needs_no_clone(history, rule, write_list, tmp_path, capsys):
    assert case_clones.main(command(write_list(()), rule, tmp_path / "clones", history.clipped)) == 0
    assert capsys.readouterr().out == "case clones: 0\n" and not (tmp_path / "clones").exists()


# A held-back stretch


def test_the_clones_of_held_back_cases_come_from_the_full_clone_and_are_only_counted(
        history, rule, write_list, tmp_path, capsys):
    clones = tmp_path / "held-back"
    listed = write_list(("m5",), stretch="measurement")
    assert case_clones.main(command(listed, rule, clones, history.full)) == 0
    assert capsys.readouterr().out == "case clones: 1\n"
    assert_ends_at(clones / "alpha" / history["m5"], history, "m5")


def test_neither_the_list_nor_a_clone_of_a_held_back_stretch_lies_inside_the_working_tree(
        history, rule, write_list, tmp_path, tree):
    listed, inside = write_list(("m5",), stretch="measurement"), tree / "case-clones"
    assert failure(command(listed, rule, inside, history.full)) == (
        f"error: {inside} lies inside the working tree; the clones of a held-back stretch must lie outside it")
    copied = tree / "list.json"
    copied.write_bytes(listed.read_bytes())
    assert failure(command(copied, rule, tmp_path / "clones", history.full)) == (
        f"error: {copied} lies inside the working tree; the case list of a held-back stretch must lie outside it")
    assert not inside.exists() and not (tmp_path / "clones").exists()


@pytest.mark.parametrize("option", ["--clones", "--repositories"])
def test_a_held_back_stretch_has_no_default_folders(history, rule, write_list, tmp_path, option):
    arguments = command(write_list(("m6",), stretch="acceptance"), rule, tmp_path / "clones", history.full)
    position = arguments.index(option)
    del arguments[position:position + 2]
    assert failure(arguments) == ("error: the acceptance stretch is held back and has no default folders; name "
                                  "--clones and --repositories")


# What the script refuses


def test_an_end_state_that_is_not_the_one_of_the_rule_is_refused(history, rule, write_list, tmp_path):
    wrong = {"id": "alpha/development/wrong", "newer": {"state": 2, "commit": history["m3"]}}
    beyond = {"id": "alpha/development/beyond", "newer": {"state": 5, "commit": history["m5"]}}
    for entry, number in ((wrong, 2), (beyond, 5)):
        listed = write_list((), cases=[entry])
        assert failure(command(listed, rule, tmp_path / "clones", history.clipped)) == (
            f"error: the case {entry['id']} ends at {entry['newer']['commit']}, which is not state {number} of the "
            "stretch in the rule")
    assert not (tmp_path / "clones").exists()


def test_no_clone_is_made_inside_the_clone_it_comes_from(history, rule, write_list):
    message = failure(command(write_list(("m2",)), rule, history.clipped, history.clipped))
    assert message == (f"error: {history.clipped / 'alpha'} lies inside the clone of alpha the case clones are made "
                       "from; name another folder")
    assert sorted(os.listdir(history.clipped / "alpha")) == [".git"]


def test_the_source_passes_the_checks_of_the_cut_rule(history, rule, write_list, tmp_path):
    """A list of a development stretch is served from a clipped clone, never from a full one."""
    message = failure(command(write_list(("m2",)), rule, tmp_path / "clones", history.full))
    assert "holds history after the last development state" in message


@pytest.mark.parametrize("content, reason", [
    ("no JSON", "is no case list: JSONDecodeError: "),
    ("[]", "is no case list: TypeError: "),
    ('{"document": "walk_result"}', "is no case list: ValueError: its document type is 'walk_result'"),
    ('{"document": "case_list", "core": "alpha"}', "is no case list: KeyError: 'cases'"),
])
def test_another_document_is_refused(history, rule, tmp_path, content, reason):
    listed = tmp_path / "list.json"
    listed.write_text(content, "utf-8")
    assert failure(command(listed, rule, tmp_path / "clones", history.clipped)).startswith(f"error: {listed} {reason}")


def test_a_missing_list_and_an_unknown_core_are_errors(history, rule, write_list, tmp_path):
    absent = tmp_path / "absent.json"
    assert failure(command(absent, rule, tmp_path / "clones", history.clipped)).startswith(
        f"error: the case list {absent} cannot be read: ")
    assert failure(command(write_list(("m2",), core="other"), rule, tmp_path / "clones", history.clipped)) == (
        "error: the rule names no stretch development of a core other")


def test_the_script_imports_the_standard_library_and_the_scripts_beside_it_alone():
    found = set()
    for node in ast.walk(ast.parse((CASES / "case_clones.py").read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module)
    assert found - set(sys.stdlib_module_names) - {"__future__"} == {"cut_rule", "clip_clones"}
