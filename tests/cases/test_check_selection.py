"""Tests of the script that checks a selection against a case, ``cases/check_selection.py``.

DeltaRecon walks a history written here through the engine of ``small_core.py``, and
``cases/case_list.py`` derives the list from the walks. No test reads a clone under
``repositories/`` or uses the network. The stretch is ``m0`` to ``m6``, one section:

- alpha: ``m1`` and ``m3`` raise the claims on the same line, ``m2`` changes the premium;
- beta: ``m1`` stops every model point from running, ``m2`` takes that back and raises the reserve;
- gamma: ``m3`` takes the cost from (1, 1) to (3, 1), ``m5`` to (2, 2), which has the same sum;
- ``m4`` adds a model point, which the walks hold back.

The model points are ``p1`` with 1 unit and ``p2`` with 2 units.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from degelmann.deltarecon.__main__ import main as deltarecon

HERE = Path(__file__).resolve().parent
CASES = HERE.parents[1] / "cases"
ENGINE = ["--engine", "small_core:SmallCore", "--engine-path", str(HERE)]
STAGES = ("alpha", "beta", "gamma")


def load(name: str, path: Path):
    """The module at ``path``, under ``name``; ``cases/`` is no package."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cut_rule = load("cut_rule", CASES / "cut_rule.py")  # before the scripts, which import it
case_list = load("case_list", CASES / "case_list.py")
check_selection = load("check_selection", CASES / "check_selection.py")


def git(folder: Path, *arguments: str) -> str:
    environment = {"PATH": os.environ.get("PATH", os.defpath), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org"}
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, env=environment, check=True)
    return done.stdout.decode("utf-8").strip()


def stage_file(stage: str, runs: bool = True, **values) -> dict[str, str]:
    """A stage file with one line per member and an empty line between two: an element does not apply when a
    revision left out changed the line beside it."""
    members = {"runs": runs, **values}
    return {f"{stage}.json": "{\n" + ",\n\n".join(f"{json.dumps(name)}: {json.dumps(value)}"
                                                  for name, value in members.items()) + "\n}\n"}


HISTORY = (
    {**stage_file("alpha", claims=[1, 1], premium=[1, 1]), **stage_file("beta", reserve=[1, 1]),
     **stage_file("gamma", cost=[1, 1]), "points.csv": "id,units\np1,1\np2,2\n"},
    {**stage_file("alpha", claims=[2, 2], premium=[1, 1]), **stage_file("beta", runs=False, reserve=[1, 1])},
    {**stage_file("alpha", claims=[2, 2], premium=[3, 0]), **stage_file("beta", reserve=[2, 2])},
    {**stage_file("alpha", claims=[5, 5], premium=[3, 0]), **stage_file("gamma", cost=[3, 1])},
    {"points.csv": "id,units\np1,1\np2,2\np3,4\n"},
    stage_file("gamma", cost=[2, 2]),
    {"text.txt": "more\n"},
)


@pytest.fixture(scope="session")
def small(tmp_path_factory) -> Path:
    """A folder with the clone, the rule, the walks and the list of the small core."""
    folder = tmp_path_factory.mktemp("check-selection")
    clone = folder / "clones" / "small"
    clone.mkdir(parents=True)
    git(clone, "init", "--quiet", "--initial-branch=development")
    states = []
    for number, files in enumerate(HISTORY):
        for name, content in files.items():
            (clone / name).write_text(content, "utf-8")
        git(clone, "add", "--all")
        git(clone, "commit", "--quiet", "--message", f"State {number}")
        states.append(git(clone, "rev-parse", "HEAD"))
    (folder / "states.json").write_text(json.dumps(states))
    stretches = "\n".join(f'[cores.small.{name}]\nfirst = "{states[a]}"\nlast = "{states[b]}"\nrevisions = {b - a}'
                          for name, a, b in (("development", 0, 6), ("measurement", 6, 6), ("acceptance", 6, 6)))
    rule = stretches.replace("revisions = 0", "revisions = 1")
    (folder / "rule.toml").write_text('reservation = "None."\n[cores.small]\nrepository = "https://example.org/small"\n'
                                      f"target_length = 6\n{rule}\n")
    engine = [*ENGINE, "--repositories", str(folder / "clones")]
    for stage in STAGES:
        out = folder / "walks" / stage
        assert deltarecon(["request", "--revision", states[0], "--stage", stage, "--label", "first", "--run-id",
                           f"{stage}-first", "--output", str(out / "first" / "request.json"), *engine]) == 0
        assert deltarecon(["run", str(out / "first" / "request.json"), *engine]) == 0
        assert deltarecon(["regression", str(out / "first" / "run-record.json"), "--revision", states[6], "--label",
                           "last", "--output", str(out / "last"), *engine]) == 1
        assert deltarecon(["walk", str(out / "first" / "run-record.json"),
                           str(out / "last" / "run" / "run-record.json"), "--output", str(out / "walk"), *engine]) == 0
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(case_list, "agent_commit", lambda name: "0" * 40)
        assert case_list.main(["small", "development", *ENGINE, "--walks", str(folder / "walks"), "--output",
                               str(folder / "list.json"), "--repositories", str(folder / "clones"), "--rule",
                               str(folder / "rule.toml")]) == 0
    return folder


@pytest.fixture
def check(small, tmp_path, capsys):
    """Check a selection, its elements given as (state, number of the element in the stage file)."""
    states = json.loads((small / "states.json").read_text())

    def call(stage: str, elements: list, quantity: str = "", older=None, newer=None, **members):
        names = [element if isinstance(element, str) else
                 f"{states[element]}:{stage}.json:1" for element in elements]
        target = f"small/development/{stage}/section-1" + (f"/{quantity}" if quantity else "")
        path = tmp_path / "selection.json"
        path.write_text(json.dumps({"document": "selection", "target": target, "elements": names, **members}))
        walks = small / "walks"
        status = check_selection.main([
            str(small / "list.json"), str(path), *ENGINE, "--rule", str(small / "rule.toml"), "--repositories",
            str(small / "clones"), "--output", str(tmp_path / "out"),
            "--older", str(older or walks / stage / "first" / "run-record.json"),
            "--newer", str(newer or walks / stage / "last" / "run" / "run-record.json")])
        result = tmp_path / "out" / "check.result.json"
        return status, json.loads(result.read_text()) if result.exists() else None, capsys.readouterr()

    call.states = states
    call.output = tmp_path / "out"
    return call


def test_a_selection_over_several_revisions_reproduces_a_group(check):
    status, result, printed = check("alpha", [3, 1, 2])
    assert (status, result["reproduces"], result["minimality"]) == (0, True, "not_checked")
    assert [element.split(":")[0] for element in result["elements"]] == [check.states[n] for n in (1, 2, 3)]
    assert not any(entry["deviates"] for entry in result["left"].values())
    assert "no smaller selection does is not checked" in printed.out


def test_a_case_asks_for_its_own_quantity_alone(check):
    status, result, _ = check("alpha", [1, 3], "claims")
    assert (status, result["reproduces"]) == (0, True)
    assert list(result["left"]) == ["claims"]
    assert result["other_quantities"] == ["premium"]


def test_the_same_selection_does_not_reproduce_the_group(check):
    status, result, _ = check("alpha", [1, 3])
    assert (status, result["reproduces"]) == (1, False)
    assert [name for name, entry in result["left"].items() if entry["deviates"]] == ["premium"]


def test_equal_sums_do_not_reproduce(check):
    status, result, _ = check("gamma", [3])
    assert (status, result["reproduces"]) == (1, False)
    assert result["left"]["cost"]["sum"] == 0 and result["left"]["cost"]["deviating_coordinates"] == 4
    assert result["left"]["cost"]["absolute_sum"] == 6


def test_an_element_without_the_earlier_one_it_needs_does_not_reproduce(check):
    status, result, _ = check("alpha", [3], "claims")
    assert (status, result["reproduces"], result["run"]["outcome"]) == (1, False, "rejected")
    assert result["run"]["diagnostics"][0]["code"] == "elements_not_applicable"


def test_a_selection_the_core_fails_on_does_not_reproduce(check):
    status, result, _ = check("beta", [1])
    assert (status, result["reproduces"], result["run"]["outcome"]) == (1, False, "failed")
    assert result["run"]["failed_model_points"] == 2


def refused(answer, part: str) -> None:
    status, result, printed = answer
    assert (status, result) == (2, None)
    assert printed.err.startswith("error: ") and part in printed.err, printed.err


def test_held_input_data_cannot_be_selected(check):
    refused(check("alpha", [1, f"{check.states[4]}:points.csv:1"]), "which the walk holds")
    assert not check.output.exists()


@pytest.mark.parametrize("elements, members, part", [
    ([], {}, "at least one element"),
    ([1, 1], {}, "more than once"),
    (["0" * 40 + ":alpha.json:1"], {}, "is no element"),
    ([1], {"note": "x"}, "no other"),
    ([1], {"target": "small/development/alpha/section-9"}, "neither a case nor a group"),
])
def test_a_faulty_selection_gets_no_verdict(check, elements, members, part):
    refused(check("alpha", elements, **members), part)


def test_the_records_must_be_the_ends_of_the_case(check, small):
    first = small / "walks" / "alpha" / "first" / "run-record.json"
    refused(check("alpha", [1], newer=first), "the newer record is no run of")
    refused(check("alpha", [1], older=small / "walks" / "gamma" / "first" / "run-record.json"), "is of the stage gamma")


def test_the_ends_must_differ_as_the_list_says(check, small, monkeypatch):
    document = json.loads((small / "list.json").read_text())
    for case in document["cases"]:
        case["sum"] += 1
    read = check_selection.read_json
    monkeypatch.setattr(check_selection, "read_json",
                        lambda path, kind: document if kind == "case_list" else read(path, kind))
    refused(check("alpha", [1]), "do not differ as the list says")


def test_an_unexpected_error_is_no_verdict(check, monkeypatch):
    """Status 1 says that a selection was run and does not reproduce; a crash must not say so."""
    read = check_selection.read_json
    monkeypatch.setattr(check_selection, "read_json", lambda path, kind: {"document": "case_list"}
                        if kind == "case_list" else read(path, kind))
    status, result, printed = check("alpha", [1])
    assert (status, result) == (2, None)
    assert "error: no verdict, KeyError" in printed.err


def test_a_held_back_list_and_an_existing_folder_are_refused(check, small, monkeypatch):
    check.output.mkdir()
    refused(check("alpha", [1]), "exists already")
    check.output.rmdir()
    read = check_selection.read_json
    monkeypatch.setattr(check_selection, "read_json", lambda path, kind: {**read(path, kind), "stretch": "measurement"}
                        if kind == "case_list" else read(path, kind))
    refused(check("alpha", [1]), "only a development stretch")
