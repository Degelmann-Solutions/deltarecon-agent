"""Tests of the script that derives a case list from the walks over a stretch, ``cases/case_list.py``.

DeltaRecon walks a small history written here through the engine of ``small_core.py``, with the
commands the README names. No test reads a clone under ``repositories/`` or uses the network. The
main line, oldest first, is ``m0`` to ``m15``; ``MAIN_LINE`` says what each revision does. The rule
of the core ``small`` has the development stretch ``m0`` to ``m12`` at target length 4, so its
sections are the revisions 1 to 4, 5 to 8 and 9 to 12. The line ``f4`` to ``f12`` leaves the main
line after ``m3``; the core ``fork`` has its development stretch on it.

The model points are ``p1`` with 1 unit and ``p2`` with 2 units, and a walk holds them at the first
state of the stretch. A value of a quantity stands for one unit, so a change by 1 in one period is a sum of 3.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import pytest

from degelmann.deltarecon.__main__ import main as deltarecon
from degelmann.deltarecon.engine_selection import engine_class
from degelmann.deltarecon.protocol import ChangedFile, Rejection, RevisionFiles

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CASES = ROOT / "cases"
ENGINE = ["--engine", "small_core:SmallCore", "--engine-path", str(HERE)]


def load(name: str, path: Path):
    """The module at ``path``, under ``name``; ``cases/`` is no package."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cut_rule = load("cut_rule", CASES / "cut_rule.py")  # before the script, which imports it
case_list = load("case_list", CASES / "case_list.py")


def git(folder: Path, *arguments: str, author: str = "test@example.org") -> str:
    """The output of a Git command in ``folder``, with no configuration of the user."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": author,
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
                   "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, env=environment)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8").strip()


# The history


def members(**values) -> str:
    """A stage file with one line per member, so that a changed value is a changed line."""
    return "{\n" + ",\n".join(f"{json.dumps(name)}: {json.dumps(value)}" for name, value in values.items()) + "\n}\n"


def alpha(claims, premium, runs=True) -> dict[str, str]:
    return {"alpha.json": members(runs=runs, claims=claims, premium=premium)}


def beta(runs=True) -> dict[str, str]:
    return {"beta.json": members(runs=runs, reserve=[1, 1])}


def gamma(cost, runs=True) -> dict[str, str]:
    return {"gamma.json": members(runs=runs, cost=cost)}


TWO_POINTS, THREE_POINTS = "id,units\np1,1\np2,2\n", "id,units\np1,1\np2,2\np3,4\n"
# Per state of the main line: the address of the author, the commit message, and the files it writes; ``None``
# removes a file. ``m3`` is the merge of a side line, which ``write_history`` writes.
MAIN_LINE = {
    "m0": ("ann@example.org", "Start", {**alpha([1, 1], [1, 1]), **beta(), **gamma([1, 1], runs=False),
                                        "points.csv": TWO_POINTS, "notes.csv": "note\none\n"}),
    "m1": ("ann@example.org", "Let gamma run", {**gamma([1, 1]), "notes.csv": "note\ntwo\n"}),
    "m2": ("ann@example.org", "Raise the claims", alpha([2, 2], [1, 1])),
    "m3": ("bob@example.org", "Merge the premium", None),
    "m4": ("Ann@Example.org", "Break alpha and beta", {**alpha([2, 2], [3, 0], runs=False), **beta(runs=False)}),
    "m5": ("cat@example.org", "Repair alpha\n\nThe first claims were naïve.",
           {**alpha([5, 5], [3, 0]), "side.txt": None, "moved.txt": "1\n2\n3\n"}),
    "m6": ("ann@example.org", "Raise the claims once more", {**alpha([6, 6], [3, 0]), "logo.bin": "\0\1\0"}),
    "m7": ("ann@example.org", "Take the raise back", {**alpha([5, 5], [3, 0]), **gamma([2, 2])}),
    "m8": ("ann@example.org", "Repair beta", beta()),
    "m9": ("ann@example.org", "Add a point", {"points.csv": THREE_POINTS}),
    "m10": ("ann@example.org", "Project one more period", alpha([5, 5, 5], [3, 0, 1])),
    "m11": ("ann@example.org", "Remove the point", {"points.csv": TWO_POINTS}),
    "m12": ("ann@example.org", "Break gamma", gamma([2, 2], runs=False)),
    "m13": ("eve@example.org", "Raise the premium", {**alpha([5, 5, 5], [4, 0, 1]), **gamma([2, 2])}),
    "m14": ("eve@example.org", "Say more", {"text.txt": "more\n"}),
    "m15": ("eve@example.org", "Say less", {"text.txt": "less\n"}),
}


def write_history(folder: Path) -> dict[str, str]:
    """Write the history into ``folder``; its states by name."""
    folder.mkdir()
    git(folder, "init", "--quiet", "--initial-branch=main")
    states = {}

    def commit(name: str, author: str, message: str, files: dict[str, str | None]) -> None:
        for file, content in files.items():
            if content is None:
                (folder / file).unlink()
            else:
                (folder / file).write_bytes(content.encode("utf-8"))
        git(folder, "add", "--all")
        git(folder, "commit", "--quiet", "--message", message, author=author)
        states[name] = git(folder, "rev-parse", "HEAD")

    for name, (author, message, files) in MAIN_LINE.items():
        if files is not None:
            commit(name, author, message, files)
            continue
        git(folder, "checkout", "--quiet", "-b", "side")
        commit("s1", "dora@example.org", "Change the premium", alpha([2, 2], [3, 0]))
        commit("s2", "dora@example.org", "Add a text", {"side.txt": "1\n2\n3\n"})
        git(folder, "checkout", "--quiet", "main")
        git(folder, "merge", "--quiet", "--no-ff", "--message", message, "side", author=author)
        states[name] = git(folder, "rev-parse", "HEAD")
    git(folder, "checkout", "--quiet", "-b", "fork", states["m3"])
    for number in range(4, 13):
        commit(f"f{number}", "ann@example.org", f"Fork {number}", {"text.txt": f"{number}\n"})
    return states


def rule_text(states: dict[str, str], target_length: int = 4) -> str:
    lines = ['reservation = "Only the target length may change."']
    for core, last in (("small", "m12"), ("fork", "f12")):
        lines += ["", f"[cores.{core}]", 'repository = "https://example.org/small"', f"target_length = {target_length}"]
        for stretch, first, end, revisions in (("development", "m0", last, 12), ("measurement", "m12", "m14", 2),
                                               ("acceptance", "m14", "m15", 1)):
            lines += [f"[cores.{core}.{stretch}]", f'first = "{states[first]}"', f'last = "{states[end]}"',
                      f"revisions = {revisions}"]
    return "\n".join(lines) + "\n"


# The walks


def run(repositories: Path, folder: Path, stage: str, revision: str, inputs: str | None = None,
        subset: str | None = None, *, fails: bool = False) -> str:
    """Run one state. Even when the first state fails, keep its inputs for every other state."""
    engine = [*ENGINE, "--repositories", str(repositories)]
    request = folder / "request.json"
    selection = ["--subset", subset] if subset else []
    assert deltarecon(["request", "--revision", revision, "--stage", stage, "--label", "first",
                       "--run-id", f"{stage}-first", "--output", str(request), *selection, *engine]) == 0
    if inputs is not None and inputs != revision:
        adapter = engine_class("small_core:SmallCore", str(HERE))()
        document = json.loads(request.read_text("utf-8"))
        document["release"] = adapter.describe(stage, "first", revision, {}, repositories, inputs)
        request.write_text(json.dumps(document), "utf-8")
    assert deltarecon(["run", str(request), *engine]) == int(fails)
    return str(folder / "run-record.json")


def walk(repositories: Path, folder: Path, stage: str, first: str, last: str, *options: str,
         inputs: str | None = None, subset: str | None = None) -> None:
    """The four commands of the README for one stage, the walk with ``options``."""
    engine = [*ENGINE, "--repositories", str(repositories)]
    recorded = run(repositories, folder / "first", stage, first, inputs, subset)
    assert deltarecon(["regression", recorded, "--revision", last, "--label", "last", "--output", str(folder / "last"),
                       *engine]) in (0, 1)
    assert deltarecon(["walk", recorded, str(folder / "last" / "run" / "run-record.json"),
                       "--output", str(folder / "walk"), *options, *engine]) == 0


@dataclass(frozen=True)
class Small:
    """The small core: its states by name, the folder of its clipped clones, that of its full clone, the
    walks of the development stretch and those of the measurement stretch."""

    states: dict[str, str]
    clipped: Path
    full: Path
    walks: Path
    held_back: Path

    def __getitem__(self, name: str) -> str:
        return self.states[name]


@pytest.fixture(scope="session")
def small(tmp_path_factory) -> Small:
    folder = tmp_path_factory.mktemp("case-list")
    states = write_history(folder / "history")
    core = Small(states, folder / "clipped", folder / "full", folder / "walks", folder / "held-back")
    for name, last in (("small", "m12"), ("fork", "f12")):  # as the clip script makes them
        clone = core.clipped / name
        clone.mkdir(parents=True)
        git(clone, "init", "--quiet", "--initial-branch=main")
        git(clone, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", (folder / "history").as_uri(),
            f"{states[last]}:refs/heads/development")
        git(clone, "symbolic-ref", "HEAD", "refs/heads/development")
    core.full.mkdir()
    git(core.full, "clone", "--quiet", "--no-checkout", (folder / "history").as_uri(), "small")
    # The first and the last state of the stretch do not run for gamma, so its walk starts later and ends earlier.
    for stage in ("alpha", "beta"):
        walk(core.clipped, core.walks / stage, stage, states["m0"], states["m12"])
        walk(core.full, core.held_back / stage, stage, states["m12"], states["m14"])
    walk(core.clipped, core.walks / "gamma", "gamma", states["m1"], states["m11"], inputs=states["m0"])
    for number in (0, 12):
        run(core.clipped, core.walks / "gamma" / "did-not-run" / str(number), "gamma", states[f"m{number}"],
            states["m0"], fails=True)
    walk(core.full, core.held_back / "gamma", "gamma", states["m13"], states["m14"], inputs=states["m12"])
    run(core.full, core.held_back / "gamma" / "did-not-run" / "0", "gamma", states["m12"], fails=True)
    return core


@pytest.fixture(scope="session")
def committed_tree(tmp_path_factory) -> Path:
    """A repository that holds the files a list follows from, in one commit."""
    tree = tmp_path_factory.mktemp("tree") / "deltarecon-agent"
    for name in ("cases/case_list.py", "cases/cut_rule.py", "cases/cut_rule.toml", "cores/small/adapter.py",
                 "cores/small/DOMAIN.md", "cores/shared/part.py", "README.md"):
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(f"{name}\n", "utf-8")
    git(tree, "init", "--quiet", "--initial-branch=main")
    git(tree, "add", "--all")
    git(tree, "commit", "--quiet", "--message", "Hold the scripts")
    return tree


@pytest.fixture(autouse=True)
def tree(committed_tree, tmp_path, monkeypatch) -> Path:
    """The working tree the script sees: a copy of that repository, never the real one. No test reads the
    committed rule or a folder under ``repositories/``, and Git runs without the configuration of the user."""
    copy = tmp_path / "tree" / "deltarecon-agent"
    shutil.copytree(committed_tree, copy)
    monkeypatch.setattr(cut_rule, "WORKING_TREE", copy)
    monkeypatch.setattr(cut_rule, "RULE", tmp_path / "no-rule.toml")
    monkeypatch.setattr(cut_rule, "REPOSITORIES", copy / "repositories")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    return copy


@pytest.fixture
def rule(small, tmp_path) -> Path:
    path = tmp_path / "rule.toml"
    path.write_text(rule_text(small.states), "utf-8")
    return path


def arguments(small: Small, rule: Path, output: Path, core: str = "small", stretch: str = "development",
              walks: Path | None = None, repositories: Path | None = None) -> list[str]:
    development = stretch == "development"
    return [core, stretch, *ENGINE, "--rule", str(rule), "--output", str(output),
            "--walks", str(walks or (small.walks if development else small.held_back)),
            "--repositories", str(repositories or (small.clipped if development else small.full))]


def derive(small: Small, rule: Path, output: Path, **options) -> dict:
    assert case_list.main(arguments(small, rule, output, **options)) == 0
    return json.loads(output.read_text("utf-8"))


def failure(command: list[str]) -> str:
    with pytest.raises(SystemExit) as raised:
        case_list.main(command)
    message = raised.value.code
    assert isinstance(message, str) and message.startswith("error: "), message
    return message


@pytest.fixture
def listed(small, rule, tmp_path) -> dict:
    return derive(small, rule, tmp_path / "list.json")


def of_stage(document: dict, stage: str) -> dict:
    (entry,) = [entry for entry in document["stages"] if entry["stage"] == stage]
    return entry


def case(cases: list[dict], identity: str) -> dict:
    (found,) = [entry for entry in cases if entry["id"] == f"small/development/{identity}"]
    return found


# The cases


def summary(cases: list[dict]) -> dict:
    """Per case: the end states, the two sums, and the four counts."""
    return {entry["id"].removeprefix("small/development/"): (
        entry["older"]["state"], entry["newer"]["state"], entry["sum"], entry["absolute_sum"],
        entry["deviating_model_points"], entry["deviating_coordinates"], entry["added_coordinates"],
        entry["removed_coordinates"]) for entry in cases}


def test_a_case_is_a_quantity_that_deviates_between_the_ends_of_a_section(listed):
    """alpha: the claims go from 1 to 5 per unit and the premium from (1, 1) to (3, 0) in section 1; in
    section 3 a third period comes with 5 and 1 per unit. gamma: the cost goes from 1 to 2 in section 2."""
    assert summary(listed["cases"]) == {
        "alpha/section-1/claims": (0, 5, 24.0, 24.0, 2, 4, 0, 0),
        "alpha/section-1/premium": (0, 5, 3.0, 9.0, 2, 4, 0, 0),
        "alpha/section-3/claims": (8, 12, 15.0, 15.0, 0, 0, 2, 0),
        "alpha/section-3/premium": (8, 12, 3.0, 3.0, 0, 0, 2, 0),
        "gamma/section-2/cost": (4, 8, 6.0, 6.0, 2, 4, 0, 0),
    }
    assert listed["counts"] == {"cases": 5, "groups": 3, "merged_cases": 6, "merged_groups": 4}


def test_the_merged_sections_stand_in_a_list_of_their_own(listed):
    assert summary(listed["merged"]) == {
        "alpha/sections-1-2/claims": (0, 8, 24.0, 24.0, 2, 4, 0, 0),
        "alpha/sections-1-2/premium": (0, 8, 3.0, 9.0, 2, 4, 0, 0),
        "alpha/sections-1-3/claims": (0, 12, 39.0, 39.0, 2, 4, 2, 0),
        "alpha/sections-1-3/premium": (0, 12, 6.0, 12.0, 2, 4, 2, 0),
        "gamma/sections-1-2/cost": (1, 8, 6.0, 6.0, 2, 4, 0, 0),
        "gamma/sections-1-3/cost": (1, 11, 6.0, 6.0, 2, 4, 0, 0),
    }


def test_the_quantities_that_deviate_together_share_their_group(listed):
    first, second = listed["cases"][:2]
    assert (first["quantity"], second["quantity"]) == ("claims", "premium")
    assert first["group"] == second["group"] == "small/development/alpha/section-1"
    for entry in (*listed["cases"], *listed["merged"]):
        assert entry["id"] == f"{entry['group']}/{entry['quantity']}" and f"/{entry['stage']}/" in entry["group"]
    assert [entry["sections"] for entry in listed["cases"]] == [[1, 1], [1, 1], [3, 3], [3, 3], [2, 2]]
    assert [entry["sections"] for entry in listed["merged"]] == [[1, 2], [1, 2], [1, 3], [1, 3], [1, 2], [1, 3]]


def test_a_boundary_moves_from_a_state_that_does_not_run(listed, small):
    """m4 does not run for alpha: the boundary between the sections 1 and 2 moves to m5, for both."""
    entry = of_stage(listed, "alpha")
    assert entry["did_not_run"] == [{"state": 4, "commit": small["m4"], "code": "model_point_failed"}]
    assert entry["moves"] == [{"boundary": 1, "from": {"state": 4, "commit": small["m4"]},
                               "to": {"state": 5, "commit": small["m5"]}}]
    assert entry["dropped"] == []
    claims = case(listed["cases"], "alpha/section-1/claims")
    assert claims["older"] == {"state": 0, "commit": small["m0"]}
    assert claims["newer"] == {"state": 5, "commit": small["m5"]}


def test_a_step_can_carry_two_revisions(listed, small):
    claims = case(listed["cases"], "alpha/section-1/claims")
    assert claims["contributing_steps"] == [
        {"revisions": [small["m2"]], "sum": 6.0, "absolute_sum": 6.0},
        {"revisions": [small["m4"], small["m5"]], "sum": 18.0, "absolute_sum": 18.0}]
    assert case(listed["cases"], "alpha/section-1/premium")["contributing_steps"] == [
        {"revisions": [small["m3"]], "sum": 3.0, "absolute_sum": 9.0}]


def test_steps_that_cancel_each_other_give_no_case(listed, small):
    """m6 raises the claims of alpha and m7 takes the raise back: two steps contribute in section 2, and its
    ends do not deviate. Over the sections 1 and 2 both are listed, beside those that explain the case."""
    walked = json.loads((small.walks / "alpha" / "walk" / "walk.result.json").read_text("utf-8"))
    assert [step["to_state"] for step in walked["steps"]
            if any(entry["contributes"] for entry in step["contributions"])] == [2, 3, 5, 6, 7, 10]
    assert not [entry for entry in listed["cases"] if entry["group"] == "small/development/alpha/section-2"]
    claims = case(listed["merged"], "alpha/sections-1-2/claims")
    assert [(step["revisions"][-1], step["sum"]) for step in claims["contributing_steps"]] == [
        (small["m2"], 6.0), (small["m5"], 18.0), (small["m6"], 6.0), (small["m7"], -6.0)]
    assert (claims["absolute_sum"], claims["features"]["steps_absolute_sum"]) == (24.0, 36.0)


def test_a_change_of_the_held_inputs_is_named_and_not_shown(listed, small):
    """m9 adds a model point and m11 removes it. The walk holds the model points, so no result shows either.
    m1 touches a table no stage reads, which is of the same class: the walk names it, not for the stage."""
    assert case(listed["cases"], "alpha/section-3/claims")["not_shown"] == [small["m9"], small["m11"]]
    assert case(listed["cases"], "alpha/section-1/claims")["not_shown"] == []
    assert case(listed["merged"], "gamma/sections-1-3/cost")["not_shown"] == [small["m9"], small["m11"]]


def test_the_tolerance_of_the_walk_decides_what_deviates(listed, small, rule, tmp_path, copied):
    """The cost of gamma goes from 1 to 2 per unit, so by 2 at most for a model point in a period."""
    assert [entry["tolerance"] for entry in listed["stages"]] == [{"per_quantity": {}}] * 3
    limits = {"abs_tol": 2, "rel_tol": 0}
    profile = {"per_quantity": {"cost": {"decimals": 0, "upper": limits, "lower": limits,
                                         "derivation": "A difference of 2 is no deviation in this test."}}}
    (tmp_path / "tolerance.json").write_text(json.dumps(profile), "utf-8")
    walk(small.clipped, tmp_path / "gamma", "gamma", small["m1"], small["m11"],
         "--tolerance", str(tmp_path / "tolerance.json"), inputs=small["m0"])
    shutil.rmtree(copied / "gamma" / "walk")
    (tmp_path / "gamma" / "walk").rename(copied / "gamma" / "walk")
    document = derive(small, rule, tmp_path / "tolerant.json", walks=copied)
    for key in ("cases", "merged"):
        assert document[key] == [entry for entry in listed[key] if entry["stage"] != "gamma"]
    assert of_stage(document, "gamma")["tolerance"] == profile


def test_a_section_without_a_revision_is_dropped(listed, small):
    """The states 4 to 7 do not run for beta: the boundary at 4 moves to 8, the end of section 2."""
    entry = of_stage(listed, "beta")
    assert [state["state"] for state in entry["did_not_run"]] == [4, 5, 6, 7]
    assert [(move["boundary"], move["from"]["state"], move["to"]["state"]) for move in entry["moves"]] == [(1, 4, 8)]
    assert entry["dropped"] == ["section-2"]


def test_merged_sections_without_a_revision_are_dropped(small, tmp_path):
    """At target length 2 the sections 3 and 4 of beta are the revisions 5 to 8, and both boundaries before 8 move
    to 8: each is dropped, and so is their merger. For alpha each of the two holds one of the steps that cancel:
    either is a case, their merger is none."""
    path = tmp_path / "rule-2.toml"
    path.write_text(rule_text(small.states, target_length=2), "utf-8")
    document = derive(small, path, tmp_path / "list-2.json")
    assert document["sections"] == [[1, 2], [3, 4], [5, 6], [7, 8], [9, 10], [11, 12]]
    assert of_stage(document, "beta")["dropped"] == ["section-3", "section-4", "sections-3-4"]
    claims = {tuple(entry["sections"]): entry["sum"] for entry in (*document["cases"], *document["merged"])
              if entry["stage"] == "alpha" and entry["quantity"] == "claims"}
    assert claims == {(1, 1): 6.0, (2, 2): 18.0, (3, 3): 6.0, (4, 4): -6.0, (5, 5): 15.0,
                      (1, 2): 24.0, (5, 6): 15.0, (1, 4): 24.0, (1, 6): 39.0}


def test_a_stage_without_a_case_is_named_with_zero(listed, small):
    assert [entry["stage"] for entry in listed["stages"]] == ["alpha", "beta", "gamma"]
    assert of_stage(listed, "beta")["counts"] == {"cases": 0, "groups": 0, "merged_cases": 0, "merged_groups": 0}
    assert of_stage(listed, "alpha")["counts"] == {"cases": 4, "groups": 2, "merged_cases": 4, "merged_groups": 2}


def test_a_walk_that_starts_later_or_ends_earlier_is_a_move(listed, small):
    """Neither end of the stretch runs for gamma, so its walk leads from m1 to m11."""
    entry = of_stage(listed, "gamma")
    assert entry["walked"] == {"first": {"state": 1, "commit": small["m1"]},
                               "last": {"state": 11, "commit": small["m11"]}}
    assert [(move["boundary"], move["from"]["state"], move["to"]["state"]) for move in entry["moves"]] == [
        (0, 0, 1), (3, 12, 11)]
    assert entry["did_not_run"] == [
        {"state": number, "commit": small[f"m{number}"], "code": "model_point_failed"} for number in (0, 12)]
    assert entry["dropped"] == []


def test_the_features_are_counts_of_the_walk_and_of_the_history(listed, small):
    """The authors of m1 to m5 and of the side line m3 merges are four addresses, one of them written in two ways.
    m3 is compared with its first parent and brings in three commits; m5 also renames a file of three lines; m6
    adds a binary file."""
    features = case(listed["cases"], "alpha/section-1/claims")["features"]
    assert features == {
        "revisions": 5, "authors": 4, "contributing_steps": 2, "steps_absolute_sum": 24.0,
        "contributing_revisions": [
            {"revision": small["m2"], "class": ["code"], "elements": 1, "files": 1, "lines_added": 1,
             "lines_removed": 1, "commits": 1, "message_length": 16},
            {"revision": small["m4"], "class": ["code"], "elements": 1, "files": 2, "lines_added": 2,
             "lines_removed": 2, "commits": 1, "message_length": 20},
            {"revision": small["m5"], "class": ["code"], "elements": 1, "files": 3, "lines_added": 5,
             "lines_removed": 5, "commits": 1, "message_length": len(MAIN_LINE["m5"][1])}]}
    (merge,) = case(listed["cases"], "alpha/section-1/premium")["features"]["contributing_revisions"]
    assert merge == {"revision": small["m3"], "class": ["code"], "elements": 1, "files": 2, "lines_added": 4,
                     "lines_removed": 1, "commits": 3,
                     "message_length": len("Merge the premium" "Change the premium" "Add a text")}
    binary = case(listed["merged"], "alpha/sections-1-2/claims")["features"]["contributing_revisions"][3]
    assert binary == {"revision": small["m6"], "class": ["code"], "elements": 1, "files": 2, "lines_added": 1,
                      "lines_removed": 1, "commits": 1, "message_length": 26}


def test_the_elements_are_the_changes_a_search_inside_the_revision_can_select():
    """Two places of a file of code and an added file of parameters; the table is of the class the walk holds."""
    before = [f"{number}\n" for number in range(30)]
    after = ["first\n", *before[1:-1], "last\n"]
    files = (ChangedFile("core.py", "code", "".join(before).encode(), "".join(after).encode()),
             ChangedFile("rates.yaml", "parameter", None, b"1\n"), ChangedFile("points.csv", "data", b"1\n", b"2\n"))

    class Engine:
        realisations = {"revision_element"}

        def revision_files(self, *asked):
            assert asked == ("alpha", "revision", Path("clones"))
            return RevisionFiles("git", "before", "revision", files, ("text.txt",))

    def counted(*held: str) -> int:
        result = {"held": [{"kind": "input_data", "classes": list(held)}] if held else []}
        return case_list.Walk("alpha", Path("walk"), result, {}, 0, [], Engine(), Path("clones")).elements("revision")

    assert (counted("data"), counted()) == (3, 4)
    files = ()  # a revision of a step that changes no file the stage uses
    assert counted("data") == 0


def test_the_counted_lines_do_not_depend_on_a_working_tree(tmp_path):
    """The attributes of a core may call a text file binary; Git reads them where files are checked out."""
    git(tmp_path, "init", "--quiet", "--initial-branch=main")
    states = []
    for lines in ("1\n2\n", "1\n3\n4\n"):
        (tmp_path / "table.txt").write_text(lines, "utf-8")
        (tmp_path / ".gitattributes").write_text("*.txt binary\n", "utf-8")
        git(tmp_path, "add", "--all")
        git(tmp_path, "commit", "--quiet", "--message", "Write the table")
        states.append(git(tmp_path, "rev-parse", "HEAD"))
    assert git(tmp_path, "diff-tree", "-r", "--numstat", *states) == "-\t-\ttable.txt"
    assert case_list.change_size(tmp_path, *states) == (1, 2, 1)


def test_no_text_of_the_core_enters_the_list(small, rule, tmp_path):
    derive(small, rule, tmp_path / "list.json")
    text = (tmp_path / "list.json").read_text("utf-8").lower()
    side_line = (("dora@example.org", "Change the premium", None), ("dora@example.org", "Add a text", None))
    for author, message, _ in (*MAIN_LINE.values(), *side_line):
        assert author.lower() not in text
        assert not [line for line in message.lower().splitlines() if line and f'"{line}' in text]
    for name in ("points.csv", "alpha.json", "side.txt", "moved.txt", "logo.bin"):
        assert name not in text


# The head


def test_the_head_names_what_the_list_follows_from(listed, small, rule, tree):
    assert {key: value for key, value in listed.items() if key not in ("stages", "cases", "merged", "counts")} == {
        "document": "case_list", "core": "small", "repository": "https://example.org/small", "stretch": "development",
        "first": {"state": 0, "commit": small["m0"]}, "last": {"state": 12, "commit": small["m12"]},
        "target_length": 4, "sections": [[1, 4], [5, 8], [9, 12]],
        "cut_rule_sha256": sha256(rule.read_bytes()).hexdigest(),
        "deltarecon_agent_commit": git(tree, "rev-parse", "HEAD"),
        "deltarecon_commit": tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["uv"]["sources"][
            "degelmann-deltarecon"]["rev"]}
    for entry in listed["stages"]:
        result = small.walks / entry["stage"] / "walk" / "walk.result.json"
        assert entry["walk_result_sha256"] == sha256(result.read_bytes()).hexdigest()


def commit_file(tree: Path, name: str) -> str:
    """Add a line to a file of the tree and commit it; the commit."""
    (tree / name).parent.mkdir(parents=True, exist_ok=True)
    with (tree / name).open("a", encoding="utf-8") as stream:
        stream.write("one more line\n")
    git(tree, "add", "--all")
    git(tree, "commit", "--quiet", "--message", f"Change {name}")
    return git(tree, "rev-parse", "HEAD")


def test_the_commit_a_list_names_is_the_last_one_that_changed_what_it_follows_from(tree):
    for name in ("cases/case_list.py", "cases/cut_rule.py", "cases/cut_rule.toml", "cores/small/adapter.py",
                 "cores/shared/part.py"):
        changed = commit_file(tree, name)
        assert case_list.agent_commit("small") == changed, name
    # The list itself, a text, another core and the texts of the adapter change nothing the list follows from.
    for name in ("cases/small/development.json", "README.md", "cores/other/adapter.py", "cores/small/DOMAIN.md",
                 "cores/small/notes/more.md", "cores/shared/NOTES.md"):
        commit_file(tree, name)
        assert case_list.agent_commit("small") == changed, name


def test_the_folder_of_an_adapter_has_an_underscore_where_the_core_has_a_hyphen(tree):
    changed = commit_file(tree, "cores/two_words/adapter.py")
    assert case_list.agent_commit("two-words") == changed
    commit_file(tree, "cores/two_words/DOMAIN.md")
    assert case_list.agent_commit("two-words") == changed
    (tree / "cores" / "two_words" / "adapter.py").write_text("not committed\n", "utf-8")
    with pytest.raises(SystemExit, match="hold changes that are not committed"):
        case_list.agent_commit("two-words")


def test_a_core_without_a_folder_for_its_adapter_is_an_error(tree):
    """Git finds nothing at a path that does not exist, and would name a commit without the adapter."""
    with pytest.raises(SystemExit, match="there is no folder cores/no_adapter"):
        case_list.agent_commit("no-adapter")


@pytest.mark.parametrize("name", ["cases/case_list.py", "cases/cut_rule.toml", "cores/small/adapter.py",
                                  "cores/small/new.py", "cores/shared/part.py", "cores/shared/new.py"])
def test_a_list_is_not_made_with_a_change_that_is_not_committed(small, rule, tmp_path, tree, name):
    with (tree / name).open("a", encoding="utf-8") as stream:
        stream.write("one more line\n")
    assert "hold changes that are not committed" in failure(arguments(small, rule, tmp_path / "list.json"))
    assert not (tmp_path / "list.json").exists()


def test_a_shallow_repository_cannot_say_which_commit_a_list_follows_from(tree, tmp_path, monkeypatch):
    commit_file(tree, "README.md")
    git(tmp_path, "clone", "--quiet", "--depth", "1", tree.as_uri(), "shallow")
    monkeypatch.setattr(cut_rule, "WORKING_TREE", tmp_path / "shallow")
    with pytest.raises(SystemExit, match="cut off"):
        case_list.agent_commit("small")


# The file


def test_the_same_walks_give_the_same_bytes(small, rule, tmp_path, capsys):
    first, second = tmp_path / "first.json", tmp_path / "new" / "second.json"
    derive(small, rule, first)
    out = capsys.readouterr().out.splitlines()
    assert out[-3:] == [f"made {first}", "cases: 5", f"SHA-256: {sha256(first.read_bytes()).hexdigest()}"]
    derive(small, rule, second)
    assert second.read_bytes() == first.read_bytes()
    capsys.readouterr()
    before = first.stat().st_mtime_ns
    derive(small, rule, first)  # a list that is there is accepted
    assert f"accepted {first}" in capsys.readouterr().out and first.stat().st_mtime_ns == before


def test_another_list_is_never_replaced(small, rule, tmp_path):
    output = tmp_path / "list.json"
    output.write_text("another list\n", "utf-8")
    assert failure(arguments(small, rule, output)).startswith(
        f"error: {output} exists and differs from the list these walks give; it stays as it is.")
    assert output.read_text("utf-8") == "another list\n"


def test_the_report_of_a_development_stretch(small, rule, tmp_path, capsys):
    derive(small, rule, tmp_path / "list.json")
    assert capsys.readouterr().out.splitlines()[:-3] == [
        "alpha: 4 cases in 2 groups; merged sections: 4 cases in 2 groups",
        "  state 4 did not run: model_point_failed",
        "  boundary 1 moved from state 4 to state 5",
        "beta: no case; merged sections: no case",
        *(f"  state {state} did not run: model_point_failed" for state in (4, 5, 6, 7)),
        "  boundary 1 moved from state 4 to state 8",
        "  section-2 dropped: no revision is left in it",
        "gamma: 1 case in 1 group; merged sections: 2 cases in 2 groups",
        "  state 0 did not run: model_point_failed",
        "  state 12 did not run: model_point_failed",
        "  boundary 0 moved from state 0 to state 1",
        "  boundary 3 moved from state 12 to state 11"]


def test_the_folders_of_a_development_stretch_have_defaults(small, rule, tree, monkeypatch):
    monkeypatch.setattr(cut_rule, "RULE", rule)
    (tree / "runs" / "small").mkdir(parents=True)
    (tree / "runs" / "small" / "development").symlink_to(small.walks)
    (tree / "repositories").symlink_to(small.clipped)
    assert case_list.main(["small", "development", *ENGINE]) == 0
    assert json.loads((tree / "cases" / "small" / "development.json").read_text("utf-8"))["counts"]["cases"] == 5


# A held-back stretch


def test_a_held_back_list_prints_the_number_of_cases_and_the_hash_alone(small, rule, tmp_path, capsys):
    """The measurement stretch has two revisions and so one section, which is not merged; m13 raises the premium."""
    output = tmp_path / "held-back" / "small-measurement.json"
    document = derive(small, rule, output, stretch="measurement")
    assert capsys.readouterr().out == f"cases: 1\nSHA-256: {sha256(output.read_bytes()).hexdigest()}\n"
    (found,) = document["cases"]
    assert found["id"] == "small/measurement/alpha/section-1/premium" and found["sum"] == 3.0
    assert found["older"] == {"state": 0, "commit": small["m12"]}
    assert found["newer"] == {"state": 2, "commit": small["m14"]}
    assert document["merged"] == []


@pytest.mark.parametrize("option, what", [("--output", "the case list"), ("--walks", "the walks")])
@pytest.mark.parametrize("through_a_link", [False, True])
def test_nothing_of_a_held_back_stretch_lies_inside_the_working_tree(small, rule, tmp_path, tree, option, what,
                                                                     through_a_link):
    command = arguments(small, rule, tmp_path / "list.json", stretch="measurement")
    folder = tree / "cases"
    if through_a_link:
        folder = tmp_path / "link"
        folder.symlink_to(tree / "cases")
    path = folder / "held-back"
    command[command.index(option) + 1] = str(path)
    assert failure(command) == (f"error: {path} lies inside the working tree; {what} of a held-back stretch must lie "
                                "outside it")
    assert not path.exists() and not (tmp_path / "list.json").exists()


@pytest.mark.parametrize("option", ["--walks", "--output", "--repositories"])
def test_a_held_back_stretch_has_no_default_folders(small, rule, tmp_path, option):
    command = arguments(small, rule, tmp_path / "list.json", stretch="acceptance")
    position = command.index(option)
    del command[position:position + 2]
    assert failure(command) == ("error: the acceptance stretch is held back and has no default folders; name --walks, "
                                "--output and --repositories")


# What the script refuses


def test_a_walk_over_another_line_is_refused(small, rule, tmp_path, tree):
    """The fork leaves the main line after m3; the walks follow the main line."""
    commit_file(tree, "cores/fork/adapter.py")
    message = failure(arguments(small, rule, tmp_path / "list.json", core="fork"))
    assert message == ("error: the revisions of the walk of alpha are not the first-parent chain of the stretch: its "
                       f"state 4 is {small['m4']}, that of the stretch {small['f4']}")
    assert not (tmp_path / "list.json").exists()


def test_a_walk_beyond_the_stretch_is_refused(small, rule, tmp_path):
    message = failure(arguments(small, rule, tmp_path / "list.json", walks=small.held_back))
    assert message == f"error: the walk of alpha goes on after the last state of the stretch, to {small['m13']}"
    message = failure(arguments(small, rule, tmp_path / "list.json", stretch="measurement", walks=small.walks))
    assert message == f"error: the walk of alpha starts at {small['m0']}, which is no state of the stretch"


@pytest.fixture
def copied(small, tmp_path) -> Path:
    """A copy of the walks a test may change."""
    return Path(shutil.copytree(small.walks, tmp_path / "copied"))


def test_a_missing_stage_gives_no_list_and_leaves_an_existing_one_alone(small, rule, tmp_path, copied):
    output = tmp_path / "list.json"
    command = arguments(small, rule, output, walks=copied)
    shutil.rmtree(copied / "alpha")
    assert failure(command) == f"error: {copied} is missing the walks of these stages: alpha"
    assert not output.exists()
    derive(small, rule, output)
    before = output.read_bytes(), output.stat().st_mtime_ns
    assert "missing the walks" in failure(command)
    assert (output.read_bytes(), output.stat().st_mtime_ns) == before


@pytest.mark.parametrize("first, last, omitted", [("m1", "m12", 0), ("m0", "m11", 12)])
def test_a_shorter_walk_is_no_evidence_of_a_failed_run(small, rule, tmp_path, copied, first, last, omitted):
    """Both ends run for alpha. Even a complete walk between two inner states is insufficient."""
    shutil.rmtree(copied / "alpha")
    walk(small.clipped, copied / "alpha", "alpha", small[first], small[last], inputs=small["m0"])
    output = tmp_path / "list.json"
    assert f"omits state {omitted} without a record" in failure(arguments(small, rule, output, walks=copied))
    assert not output.exists()


def test_every_omitted_state_needs_a_record(small, rule, tmp_path, copied):
    """The failed run at m0 does not account for m1, which did run."""
    walk(small.clipped, tmp_path / "short", "gamma", small["m2"], small["m11"], inputs=small["m0"])
    shutil.rmtree(copied / "gamma" / "walk")
    (tmp_path / "short" / "walk").rename(copied / "gamma" / "walk")
    assert "omits state 1 without a record" in failure(arguments(small, rule, tmp_path / "list.json", walks=copied))


@pytest.mark.parametrize("inputs, subset, reason", [
    ("m0", "p1", "must run all model points"),
    ("m9", None, "must hold the input data of state 0"),
])
def test_a_full_length_walk_with_other_model_points_gives_no_list(small, rule, tmp_path, copied, inputs, subset, reason):
    shutil.rmtree(copied / "alpha")
    walk(small.clipped, copied / "alpha", "alpha", small["m0"], small["m12"], inputs=small[inputs], subset=subset)
    output = tmp_path / "list.json"
    assert reason in failure(arguments(small, rule, output, walks=copied))
    assert not output.exists()


def test_the_walk_must_hold_the_inputs_even_when_the_ends_have_the_same_points(small, rule, tmp_path, copied):
    """The inputs move to three points and back if the releases name different input revisions."""
    folder = copied / "alpha"
    shutil.rmtree(folder / "walk")
    other = run(small.clipped, folder / "other", "alpha", small["m12"])
    assert deltarecon(["walk", str(folder / "first" / "run-record.json"), other, "--output", str(folder / "walk"),
                       *ENGINE, "--repositories", str(small.clipped)]) == 0
    assert "must hold the input data of state 0" in failure(arguments(small, rule, tmp_path / "list.json", walks=copied))


def test_a_core_without_input_data_in_its_revisions_has_nothing_to_hold(small, listed, rule, tmp_path, monkeypatch):
    """On the model points of the first state the list is the one of the walks that hold them. No revision is
    named as not shown, since none changes an input."""
    monkeypatch.setattr(sys.modules[__name__], "ENGINE", ["--engine", "small_core:FixedInputs", *ENGINE[2:]])
    walks = tmp_path / "walks"
    for stage in ("alpha", "beta"):
        walk(small.clipped, walks / stage, stage, small["m0"], small["m12"])
    walk(small.clipped, walks / "gamma", "gamma", small["m1"], small["m11"])
    for number in (0, 12):
        run(small.clipped, walks / "gamma" / "did-not-run" / str(number), "gamma", small[f"m{number}"], fails=True)
    document = derive(small, rule, tmp_path / "fixed.json", walks=walks)
    assert any(entry["not_shown"] for entry in listed["cases"] + listed["merged"])
    for held in listed["cases"] + listed["merged"]:
        held["not_shown"] = []
    for part in ("cases", "merged", "counts"):
        assert document[part] == listed[part]


@pytest.mark.parametrize("stage, revision, inputs, subset, fails", [
    ("gamma", "m0", "m0", None, True),     # a failed run of another state
    ("alpha", "m4", "m0", None, True),     # a failed run of another stage
    ("gamma", "m12", "m9", None, True),    # on other input data
    ("gamma", "m12", "m0", "p1", True),    # on one model point
    ("gamma", "m11", "m0", None, False),   # a succeeded run
])
def test_another_run_cannot_account_for_an_omitted_state(small, rule, tmp_path, copied, stage, revision, inputs,
                                                        subset, fails):
    folder = copied / "gamma" / "did-not-run" / "12"
    shutil.rmtree(folder)
    run(small.clipped, folder, stage, small[revision], small[inputs], subset, fails=fails)
    output = tmp_path / "list.json"
    assert str(folder / "run-record.json") in failure(arguments(small, rule, output, walks=copied))
    assert not output.exists()


def test_a_failed_run_must_still_match_its_record(small, rule, tmp_path, copied):
    response = copied / "gamma" / "did-not-run" / "0" / "response.json"
    with response.open("ab") as stream:
        stream.write(b"\n")
    message = failure(arguments(small, rule, tmp_path / "list.json", walks=copied))
    assert "response.json" in message and "another hash" in message


def edit(copied: Path, change) -> None:
    """Change the walk result of alpha and keep the hash in its record in step."""
    path = copied / "alpha" / "walk" / "walk.result.json"
    result = json.loads(path.read_text("utf-8"))
    change(result)
    path.write_text(json.dumps(result), "utf-8")
    record_path = path.with_name("walk.run-record.json")
    record = json.loads(record_path.read_text("utf-8"))
    (output,) = [entry for entry in record["outputs"] if entry["role"] == "result"]
    output["artifact"]["sha256"] = sha256(path.read_bytes()).hexdigest()
    record_path.write_text(json.dumps(record), "utf-8")


def test_a_walk_missing_an_inner_state_is_refused_even_when_its_hash_matches(small, rule, tmp_path, copied):
    edit(copied, lambda result: result["states"].pop(4))
    assert "each once and in order" in failure(arguments(small, rule, tmp_path / "list.json", walks=copied))


def test_every_failed_state_of_the_walk_needs_its_finding(small, rule, tmp_path, copied):
    edit(copied, lambda result: result["findings"].clear())
    assert "do not account for the states" in failure(arguments(small, rule, tmp_path / "list.json", walks=copied))


def test_the_finding_must_match_the_failed_run(small, rule, tmp_path, copied):
    edit(copied, lambda result: result["findings"][0]["diagnostic"].update(code="unknown_reference"))
    assert "failure of state 4 of alpha disagrees" in failure(arguments(small, rule, tmp_path / "list.json",
                                                                      walks=copied))


def test_an_inner_rejection_moves_the_boundary_and_must_name_the_run(small, rule, tmp_path, copied, monkeypatch):
    """DeltaRecon writes a rejection without a release, selection or change set."""
    engine = engine_class("small_core:SmallCore", str(HERE))
    original = engine.open

    def reject_fourth(self, stage, release, enabled, *args, **kwargs):
        if enabled and enabled[-1]["id"] == small["m4"]:
            raise Rejection("invalid_manifest", "This revision cannot be applied.")
        return original(self, stage, release, enabled, *args, **kwargs)

    monkeypatch.setattr(engine, "open", reject_fourth)
    shutil.rmtree(copied / "alpha")
    walk(small.clipped, copied / "alpha", "alpha", small["m0"], small["m12"])
    entry = of_stage(derive(small, rule, tmp_path / "list.json", walks=copied), "alpha")
    assert entry["did_not_run"] == [{"state": 4, "commit": small["m4"], "code": "invalid_manifest"}]
    assert entry["moves"] == [{"boundary": 1, "from": {"state": 4, "commit": small["m4"]},
                               "to": {"state": 5, "commit": small["m5"]}}]
    folder = copied / "alpha" / "walk" / "state-04"
    response = folder / "response.json"
    document = json.loads(response.read_bytes())
    assert document["outcome"] == "rejected" and "release" not in document
    document["run_id"] = "another-run"
    response.write_text(json.dumps(document), "utf-8")
    digest = sha256(response.read_bytes()).hexdigest()
    record = json.loads((folder / "run-record.json").read_bytes())
    record["outputs"][0]["artifact"]["sha256"] = digest
    (folder / "run-record.json").write_text(json.dumps(record), "utf-8")
    edit(copied, lambda result: result["states"][4]["response"].update(sha256=digest))
    assert "disagrees with its recorded run" in failure(arguments(small, rule, tmp_path / "new.json", walks=copied))


@pytest.mark.parametrize("number", [4, 11], ids=["failed", "succeeded"])
@pytest.mark.parametrize("change", ["stage", "outcome", "procedure", "request", "response"])
def test_every_walk_entry_must_agree_with_its_run_record(small, rule, tmp_path, copied, number, change):
    """The record can contradict a state or refer to other files even when every hash is right."""
    folder = copied / "alpha" / "walk" / f"state-{number:02d}"
    path = folder / "run-record.json"
    record = json.loads(path.read_bytes())
    if change in ("request", "response"):
        entries = record["inputs"] if change == "request" else record["outputs"]
        (artifact,) = [item["artifact"] for item in entries if item["role"] == change]
        shutil.copyfile(folder / artifact["path"], folder / "other.json")
        artifact["path"] = "other.json"
    else:
        record[change] = {"stage": "beta", "outcome": "error", "procedure": {"type": "walk"}}[change]
    path.write_text(json.dumps(record), "utf-8")
    output = tmp_path / "list.json"
    assert "disagrees with its recorded run" in failure(arguments(small, rule, output, walks=copied))
    assert not output.exists()


def test_an_end_that_is_not_reproduced_gives_no_list(small, rule, tmp_path, copied):
    edit(copied, lambda result: result["ends"]["n"].update(outcome="not_run"))
    assert failure(arguments(small, rule, tmp_path / "list.json", walks=copied)) == (
        "error: the walk of alpha does not reproduce its newer recorded result (not_run); no case follows from it")


def test_a_finding_without_a_rule_gives_no_list(small, rule, tmp_path, copied):
    finding = {"code": "non_finite_difference", "message": "A sum does not fit.", "quantity": "claims"}
    edit(copied, lambda result: result["findings"].append(finding))
    assert failure(arguments(small, rule, tmp_path / "list.json", walks=copied)) == (
        "error: the walk of alpha has a finding this script has no rule for, non_finite_difference: "
        "A sum does not fit.")


def test_a_walk_that_does_not_name_the_revisions_of_the_stage_gives_those_of_the_class(small, rule, tmp_path, copied):
    """As the walk of an engine without the operation ``stage_classes``: m1 touches a table of the class."""
    edit(copied, lambda result: [held.pop("not_shown_for_stage") for held in result["held"]])
    document = derive(small, rule, tmp_path / "list.json", walks=copied)
    assert case(document["cases"], "alpha/section-1/claims")["not_shown"] == [small["m1"]]


def test_a_changed_result_is_refused(small, rule, tmp_path, copied):
    with (copied / "beta" / "walk" / "state-08" / "results.csv").open("a", encoding="utf-8") as stream:
        stream.write("\n")
    message = failure(arguments(small, rule, tmp_path / "list.json", walks=copied))
    assert message.startswith(f"error: the walk in {copied / 'beta'} cannot be used: The file state-08/results.csv")


def test_a_folder_that_is_no_walk_of_its_stage_is_refused(small, rule, tmp_path, copied):
    command = arguments(small, rule, tmp_path / "list.json", walks=copied)
    shutil.copytree(copied / "beta", copied / "delta")
    assert failure(command) == (f"error: {copied / 'delta'} holds a walk of the stage beta; the folder is named after "
                                "the stage")
    shutil.rmtree(copied / "delta" / "walk")
    assert failure(command).startswith(f"error: {copied / 'delta'} holds no walk: there is no ")
    assert failure(arguments(small, rule, tmp_path / "list.json", walks=tmp_path / "absent")) == (
        f"error: {tmp_path / 'absent'} holds no folder of a stage")


def test_the_clone_passes_the_checks_of_the_cut_rule(small, rule, tmp_path):
    """The development stretch is read from a clipped clone, never from a full one."""
    message = failure(arguments(small, rule, tmp_path / "list.json", repositories=small.full))
    assert "holds history after the last development state" in message


def test_the_adapter_has_to_be_the_one_of_the_walks(small, rule, tmp_path, monkeypatch):
    command = arguments(small, rule, tmp_path / "list.json")
    unknown = ["nothing:Nothing" if argument == "small_core:SmallCore" else argument for argument in command]
    assert failure(unknown).startswith("error: the engine 'nothing:Nothing' cannot be loaded: ")
    engine = engine_class("small_core:SmallCore", str(HERE))
    with monkeypatch.context() as patched:
        patched.delitem(engine.stages, "beta")
        assert failure(command) == ("error: the engine SmallCore has no stage beta; name the adapter the walks ran on "
                                    "with --engine and --engine-path")
    monkeypatch.delattr(engine, "revision_files")
    assert failure(command).startswith(f"error: the elements of the revision {small['m2']} cannot be counted for "
                                       "alpha: the engine does not split a revision into elements")
    assert not (tmp_path / "list.json").exists()


def test_an_unknown_core_is_an_error(small, rule, tmp_path):
    assert failure(arguments(small, rule, tmp_path / "list.json", core="other")) == (
        "error: the rule names no core other; it names small, fork")


# The rule


@pytest.mark.parametrize("count, merged", [
    (1, []),
    (2, [(1, 2)]),
    (3, [(1, 2), (1, 3)]),
    (4, [(1, 2), (3, 4), (1, 4)]),
    (5, [(1, 2), (3, 4), (1, 4), (1, 5)]),
    (7, [(1, 2), (3, 4), (5, 6), (1, 4), (1, 6), (1, 7)]),
])
def test_the_merged_sections_follow_the_header_of_the_rule(count, merged):
    assert case_list.merged_sections(count) == merged


@pytest.mark.parametrize("boundary, ran, place", [
    (4, [0, 3, 4, 5], 4),    # it runs
    (4, [0, 3, 6, 7], 6),    # the next later one, not the nearest
    (4, [0, 2, 3], 3),       # no later one runs
    (0, [2, 3], 2),
])
def test_a_boundary_moves_to_the_next_later_state_that_ran_else_to_the_nearest_earlier_one(boundary, ran, place):
    assert case_list.moved(boundary, ran) == place


# The script


def test_the_script_imports_the_standard_library_the_cut_rule_and_deltarecon_alone():
    found = set()
    for node in ast.walk(ast.parse((CASES / "case_list.py").read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module)
    deltarecon_modules = {f"degelmann.deltarecon.{name}" for name in (
        "compare", "derive", "documents", "elements", "engine_selection", "protocol", "replay", "search", "walk")}
    assert found - set(sys.stdlib_module_names) - {"__future__"} == {"cut_rule", *deltarecon_modules}
