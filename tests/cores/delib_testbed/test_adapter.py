"""The delib-testbed adapter on the small history of modelx models of ``conftest.py``, without the core and
without network.

What the plan of the adapter asks for, by test:

- a stage runs, its export is what the stand-in computes with the months counted from 0, and a replay with
  another number of processes writes the same bytes: ``test_a_stage_runs_and_is_replayed``
- a walk names the revisions of the shared core for every product and those of a product for its own stage:
  ``test_a_walk_names_the_revisions_that_move_a_product``
- every selection of elements gives its own result, in one revision and across several:
  ``test_every_selection_of_the_elements_of_a_revision_gives_its_own_state``,
  ``test_every_selection_over_several_revisions_gives_its_own_state``
- a selection of model points gives the values of the full run: ``test_a_selection_gives_the_values_of_the_full_run``
- a model point that opens later: ``test_a_point_that_opens_later_keeps_its_months_from_zero``
- a model point that fails: ``test_the_failures_of_model_points``, ``test_one_point_that_fails_ends_the_run_without_a_result``;
  a process that dies: ``test_a_process_that_dies_ends_the_run``; a caller that is gone:
  ``test_the_worker_ends_with_its_caller``
- a column the state does not know, and one the points lack: ``test_the_columns_are_those_the_state_declares``
- the links of a product: ``test_a_link_with_another_target_is_refused``
- what else is refused: ``test_a_release_identity_the_adapter_does_not_record_is_refused``,
  ``test_a_commit_without_the_model_is_refused``, ``test_a_state_that_cannot_be_read_ends_with_an_error``,
  ``test_another_environment_ends_the_run``, ``test_an_engine_option_is_a_usage_error``
- the model points are part of the identity: ``test_other_model_points_are_another_identity``; there is no input
  data to hold: ``test_an_input_revision_changes_nothing``
- the parameters: ``test_the_parameters_of_a_run``, ``test_a_parameter_table_finds_its_key``,
  ``test_a_file_that_is_no_table_is_named``
- the model point table: ``test_the_model_point_table_and_a_breakdown``
- the classes: ``test_the_class_of_a_path``, ``test_the_classes_of_the_revisions``
- the declarations and the text: ``test_the_declarations_of_the_adapter``, ``test_the_domain_text_holds_the_declarations``,
  ``test_the_modules_import_what_they_say``
"""
from __future__ import annotations

import ast
import csv
import itertools
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import delib_testbed_adapter
import delib_testbed_stages
from degelmann.deltarecon.elements import split
from degelmann.deltarecon.protocol import ModelPointFailure, Rejection, TableColumn, UsageError

CORE = Path(delib_testbed_adapter.__file__).resolve().parent
STAGES = delib_testbed_stages.STAGES
LATER, DIRECT = "testbed_kapitallebensversicherung", "testbed_sofortrente"
SHARED_CODE, SHARED_TABLE = "core/Core/Projection/__init__.py", "core/Core/Data/param_core.csv"
OWN_CODE = "products/kapitallebensversicherung/KLV_DE_S/Projection/__init__.py"
OWN_TABLE = "products/kapitallebensversicherung/lapse_table.csv"
UNKNOWN = "0123456789abcdef0123456789abcdef01234567"  # no commit of the clone


def stored(path: Path) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


def export(path: Path) -> tuple[list[str], dict[str, list[tuple[int, list[float]]]]]:
    """The quantity names, and the months of each model point with their values."""
    with open(path, newline="", encoding="utf-8") as stream:
        header, *rows = csv.reader(stream)
    assert header[:2] == ["model_point_id", "period"]
    months = {}
    for row in rows:
        months.setdefault(row[0], []).append((int(row[1]), [float(value) for value in row[2:]]))
    return header[2:], months


def recorded(deltarecon, folder: Path, stage: str, revision: str, *options, run=()) -> Path:
    """Request ``revision`` with ``options`` and run it with the options ``run`` in ``folder``; the path of
    the run record."""
    request = folder / "request.json"
    assert deltarecon("request", "--revision", revision, "--stage", stage, "--label", "N", "--run-id", "run",
                      "--output", request, *options) == 0
    deltarecon("run", request, *run)
    return folder / "run-record.json"


def opened(standin, stage: str, release: dict, enabled=(), workers: int = 2):
    return delib_testbed_adapter.DelibTestbedAdapter(workers).open(stage, release, list(enabled), None,
                                                                   standin.repositories)


def state_values(standin, stage: str, release: dict, enabled=()) -> dict[str, list[tuple[int, list[float]]]]:
    with opened(standin, stage, release, enabled) as session:
        ids = session.model_point_ids()
        return dict(zip(ids, session.project_many(ids), strict=True))


def refusal(standin, stage: str, release: dict, enabled=()) -> Exception:
    with pytest.raises((Rejection, UsageError, RuntimeError)) as raised:
        with opened(standin, stage, release, enabled) as session:
            session.project_many(session.model_point_ids())
    return raised.value


# --- runs, walks and selections ------------------------------------------------------------


@pytest.mark.parametrize("stage", [LATER, DIRECT])
def test_a_stage_runs_and_is_replayed(standin, deltarecon, tmp_path, scratch, stage):
    record = recorded(deltarecon, tmp_path / "run", stage, standin.revisions["r0"], run=("--workers", "3"))
    response = stored(record.parent / "response.json")
    assert response["outcome"] == "succeeded" and response["time_basis"] == {"id": "projection_month"}
    assert response["domain_reference"] == {"id": f"deltarecon-agent/{stage}", "version": "1"}
    assert response["release"] == standin.release("N", "r0")
    names, months = export(record.parent / "results.csv")
    assert names == list(STAGES[stage].names) and "liability_cf" not in names
    assert months == standin.expected(stage, "r0")
    assert deltarecon("replay", record, "--workers", "1") == 0
    assert (record.parent / "replay" / "results.csv").read_bytes() == (record.parent / "results.csv").read_bytes()
    assert list(scratch.iterdir()) == []


def test_a_walk_names_the_revisions_that_move_a_product(standin, deltarecon, tmp_path):
    """``r1`` and ``r4`` change the shared core and so both products, ``r2`` and ``r3`` one product alone. No
    input is held, since no revision holds one."""
    def contributing(stage: str) -> list[list[str]]:
        folder = tmp_path / stage
        older = recorded(deltarecon, folder / "first", stage, standin.revisions["r0"])
        assert deltarecon("regression", older, "--revision", standin.revisions["r5"], "--output", folder / "last") == 1
        assert deltarecon("walk", older, folder / "last" / "run" / "run-record.json", "--output", folder / "walk") == 0
        result = stored(folder / "walk" / "walk.result.json")
        assert result["held"] == [] and result["findings"] == [] and result["unattributed"] == []
        for state, name in enumerate(("r0", "r1", "r2", "r3", "r4", "r5")):
            assert export(folder / "walk" / f"state-{state:02d}" / "results.csv")[1] == standin.expected(stage, name), name
        return [step["revisions"] for step in result["steps"]
                if any(contribution["contributes"] for contribution in step["contributions"])]

    assert contributing(LATER) == [[standin.revisions[name]] for name in ("r1", "r2", "r3", "r4")]
    assert contributing(DIRECT) == [[standin.revisions[name]] for name in ("r1", "r4")]


def test_a_selection_gives_the_values_of_the_full_run(standin, deltarecon, tmp_path):
    """Whatever is selected and however many processes compute it."""
    record = recorded(deltarecon, tmp_path / "run", LATER, standin.revisions["r3"], "--subset", "4", "1",
                      run=("--workers", "9"))
    full = standin.expected(LATER, "r3")
    assert export(record.parent / "results.csv")[1] == {point: full[point] for point in ("1", "4")}
    with opened(standin, LATER, standin.release("N", "r3")) as session:
        assert session.project_many(["7", "2"]) == [full["7"], full["2"]]
        assert session.project("4") == full["4"] and session.project_many([]) == []


def test_a_point_that_opens_later_keeps_its_months_from_zero(standin):
    """Point 4 is six months into a policy year. ``r3`` opens it at the valuation month instead of the start
    of the year: its months still count from 0, and its values move as they belong to other months of the
    clock of the core. A point at the start of a year does not move."""
    before, after = (state_values(standin, LATER, standin.release("N", name)) for name in ("r2", "r3"))
    assert {point for point in before if before[point] != after[point]} == {"4"}
    assert [month for month, _ in before["4"]] == [month for month, _ in after["4"]] == [0, 1, 2]
    place = STAGES[LATER].names.index("expenses")
    assert [late[place] - early[place] for (_, early), (_, late) in zip(before["4"], after["4"])] == [6, 6, 6]


# --- elements ------------------------------------------------------------------------------


def split_between(standin, deltarecon, output: Path, stage: str, older: str, newer: str) -> list[dict]:
    """The elements of all revisions between two states, as the command of DeltaRecon gives them."""
    assert deltarecon("elements", "--older", standin.revisions[older], "--newer", standin.revisions[newer],
                      "--stage", stage, "--label", "N", "--output", output) == 0
    return stored(output)["changes"]


def every_selection(standin, stage: str, members: list[tuple[dict, dict]]) -> None:
    """Each subset of the elements gives the state with exactly their effects, and no two the same values.
    ``members`` pairs an element with what it changes of the state ``r0``."""
    release = standin.release("N", "r0")
    chosen = [subset for size in range(len(members) + 1) for subset in itertools.combinations(members, size)]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda subset: state_values(standin, stage, release, [change for change, _ in subset]),
                                chosen))
    seen = []
    for subset, values in zip(chosen, results):
        effects = {}
        for _, effect in subset:
            effects |= effect
        assert values == standin.expected(stage, standin.spec("r0", **effects)), effects
        assert values not in seen, effects
        seen.append(values)


def test_every_selection_of_the_elements_of_a_revision_gives_its_own_state(standin):
    """``parts`` changes code and a table of the core and code and a table of ``LATER``; what it changes of the
    other product is no element of the stage."""
    files = delib_testbed_adapter.DelibTestbedAdapter().revision_files(LATER, standin.revisions["parts"],
                                                                       standin.repositories)
    assert [(file.path, file.change_class) for file in files.files] == [
        (SHARED_TABLE, "parameter"), (SHARED_CODE, "code"), (OWN_CODE, "code"), (OWN_TABLE, "parameter")]
    assert files.left_out == ("products/sofortrente/Sofort_DE_S/Projection/__init__.py",)
    effects = {SHARED_CODE: {"factor": 2}, SHARED_TABLE: {"expense": "8"}, OWN_CODE: {"surcharges": (1, 0)},
               OWN_TABLE: {"lapse": "0.5"}}
    changes = split(files)
    assert len(changes) == 4
    every_selection(standin, LATER, [(change, effects[change["id"].split(":")[1]]) for change in changes])


def test_every_selection_over_several_revisions_gives_its_own_state(standin, deltarecon, tmp_path):
    changes = split_between(standin, deltarecon, tmp_path / "elements.json", LATER, "r0", "r5")
    effects = {"r1": {"factor": 2}, "r2": {"lapse": "0.5"}, "r3": {"at_valuation": True}, "r4": {"expense": "8"}}
    names = {revision: name for name, revision in standin.revisions.items()}
    pairs = [(change, effects[names[change["realisation"]["revision"]]]) for change in changes]
    assert [effect for _, effect in pairs] == list(effects.values())
    every_selection(standin, LATER, pairs)


# --- failures ------------------------------------------------------------------------------


def test_the_failures_of_model_points(standin, failing_environment):
    """Each fails for itself, on one line and without a folder of the run. The others are computed."""
    outcomes = state_values(standin, LATER, standin.release("N", "r0"))
    failed = {point: str(outcome) for point, outcome in outcomes.items() if isinstance(outcome, ModelPointFailure)}
    assert {point: months for point, months in outcomes.items() if point not in failed} == standin.expected(LATER, "r0")
    long = failed.pop("17")
    assert long.startswith("ValueError: long long") and long.endswith(" ...") and len(long) == 516
    assert failed == {
        "11": "ValueError: no rule in <scratch>/state/products/kapitallebensversicherung for point 11",
        "12": "RecursionError: maximum recursion depth exceeded",
        "13": "ValueError: the statement of the core has no month",
        "14": "ValueError: the value of expenses in month 1 is not a finite number: inf",
        "15": "ValueError: the months of the statement of the core do not follow each other",
        "16": "ValueError: the statement of the core has no column zzr"}
    with opened(standin, LATER, standin.release("N", "r0")) as session:
        with pytest.raises(ModelPointFailure, match="no rule in <scratch>"):
            session.project("11")


def test_one_point_that_fails_ends_the_run_without_a_result(standin, failing_environment, deltarecon, tmp_path):
    """The reason for the rule of ``delib_testbed_points``."""
    record = recorded(deltarecon, tmp_path, DIRECT, standin.revisions["r0"], "--subset", "1", "13")
    response = stored(record.parent / "response.json")
    assert response["outcome"] == "failed" and "export" not in response
    assert [entry["model_point_id"] for entry in response["failed_model_points"]] == ["13"]
    assert not (tmp_path / "results.csv").exists()


def test_a_process_that_dies_ends_the_run(standin, monkeypatch, tmp_path):
    """It says nothing about the point it was at, so no point fails: the state has no result."""
    points = {1: ("V1", "2015-01-01", "100", "4", "24", "", "a"), 2: ("V2", "2015-01-01", "1", "4", "24", "dies", "a")}
    folder = tmp_path / "environment"
    (folder / "points").mkdir(parents=True)
    for path in standin.environment.rglob("*.*"):
        (folder / path.relative_to(standin.environment)).write_bytes(path.read_bytes())
    rows = "".join(",".join((str(number), *members)) + "\n" for number, members in points.items())
    path = folder / "points" / "sofortrente.csv"
    path.write_text(path.read_text("utf-8").partition("\n")[0] + "\n" + rows, "utf-8")
    monkeypatch.setenv(delib_testbed_adapter.ENVIRONMENT_VARIABLE, str(folder))
    error = refusal(standin, DIRECT, standin.release("N", "r0"))
    assert type(error) is RuntimeError and str(error) == (
        "the worker cannot compute the state: RuntimeError: 1 of 2 processes ended before their share of the model "
        "points was done, the first with the status 3")


def test_the_worker_ends_with_its_caller(standin, tmp_path):
    """A worker whose caller is another process than the one that started it ends without an answer."""
    with opened(standin, DIRECT, standin.release("N", "r0")) as session:
        session.project("1")
        (job,) = session._scratch.glob("results-1/job")
        results = tmp_path / "results"
        results.mkdir()
        other = stored(job) | {"adapter": os.getppid(), "results": str(results)}
        (results / "job").write_text(json.dumps(other), "utf-8")
        done = subprocess.run([sys.executable, str(delib_testbed_adapter.WORKER), str(results / "job")], timeout=60)
    assert done.returncode == 1 and not (results / "answer.json").exists()


def test_a_state_that_cannot_be_read_ends_with_an_error(standin, deltarecon, tmp_path):
    """A walk goes on after it, and the next state carries the revision."""
    older = recorded(deltarecon, tmp_path / "first", LATER, standin.revisions["r0"])
    assert deltarecon("regression", older, "--revision", standin.revisions["repaired"], "--output",
                      tmp_path / "last") == 1
    assert deltarecon("walk", older, tmp_path / "last" / "run" / "run-record.json", "--output", tmp_path / "walk") == 0
    result = stored(tmp_path / "walk" / "walk.result.json")
    assert [state["outcome"] for state in result["states"]] == ["succeeded", "error", "succeeded"]
    (finding,) = result["findings"]
    assert "the worker cannot compute the state: " in finding["diagnostic"]["message"]
    assert str(tmp_path) not in json.dumps(finding) and [step["revisions"] for step in result["steps"]] == [
        [standin.revisions["broken"], standin.revisions["repaired"]]]


def test_another_environment_ends_the_run(standin, monkeypatch, tmp_path):
    """The descriptor names another version than the worker imports."""
    document = stored(standin.environment / "environment.json")
    folder = tmp_path / "environment"
    (folder / "points").mkdir(parents=True)
    for path in (standin.environment / "points").iterdir():
        (folder / "points" / path.name).write_bytes(path.read_bytes())
    document["modules"]["modelx"] = "0.1"
    (folder / "environment.json").write_text(json.dumps(document), "utf-8")
    monkeypatch.setenv(delib_testbed_adapter.ENVIRONMENT_VARIABLE, str(folder))
    error = refusal(standin, DIRECT, standin.release("N", "r0"))
    assert re.fullmatch(r"the worker imports Python \S+, modelx \S+, pandas \S+; the release identity names Python \S+, "
                        r"modelx 0\.1, pandas \S+", str(error))


# --- the columns and the links ------------------------------------------------------------


def columns_of(standin, stage: str, name: str) -> list[str]:
    (table,) = delib_testbed_adapter.DelibTestbedAdapter().model_point_tables(
        stage, standin.release("N", name), [], None, standin.repositories)
    return [column.name for column in table.columns]


def test_the_columns_are_those_the_state_declares(standin):
    """The models refuse a table with a column more or less. ``declares`` knows a column the others do not;
    ``asks`` one the points lack. Neither concerns the other product."""
    known = ["point_id", "policy_id", "issue_date", "premium", "months", "since", "word"]
    assert columns_of(standin, LATER, "r0") == columns_of(standin, DIRECT, "declares") == known
    assert columns_of(standin, LATER, "declares") == [*known, "later_column"]
    assert state_values(standin, LATER, standin.release("N", "declares")) == standin.expected(LATER, "r0")
    error = refusal(standin, LATER, standin.release("N", "asks"))
    assert type(error) is RuntimeError and "declares the column 'absent_column' of a model point" in str(error)
    assert state_values(standin, DIRECT, standin.release("N", "asks")) == standin.expected(DIRECT, "r0")


def test_a_link_with_another_target_is_refused(standin):
    """The three links of a product may stand in a commit with one target each. The files of a revision are
    those of all products, so a link of another product counts there."""
    error = refusal(standin, LATER, standin.release("N", "relinked"))
    assert error.code == "unknown_reference" and error.message == (
        f"The commit {standin.revisions['relinked']} holds the link products/kapitallebensversicherung/KLV_DE_S/CoreData "
        "with another target than ../../../core/Core/Data, the one the adapter restores.")
    assert state_values(standin, DIRECT, standin.release("N", "relinked")) == standin.expected(DIRECT, "r0")
    with pytest.raises(Rejection, match="with another target"):
        delib_testbed_adapter.DelibTestbedAdapter().revision_files(DIRECT, standin.revisions["relinked"],
                                                                   standin.repositories)


# --- the release identity ------------------------------------------------------------------


@pytest.mark.parametrize("change, message", [
    (lambda references: references.pop(1), "holds exactly one reference of each kind code_state, parameter_set, and "),
    (lambda references: references.append({"kind": "input_data", "value": references[0]["value"]}), "it holds "),
    (lambda references: references[1].update(value=references[1]["value"][:-40] + UNKNOWN), "more than one revision"),
    (lambda references: references[2].update(value="delib-testbed-adapter 0"), "this adapter with its pinned"),
    (lambda references: [reference.update(value=f"{reference['value'][:-40]}{UNKNOWN}") for reference in references[:2]],
     "holds no commit"),
])
def test_a_release_identity_the_adapter_does_not_record_is_refused(standin, change, message):
    release = standin.release("N", "r0")
    change(release["references"])
    error = refusal(standin, LATER, release)
    assert error.code == "unknown_reference" and message in error.message


def test_a_commit_without_the_model_is_refused(standin):
    error = refusal(standin, LATER, standin.release("N", "emptied"))
    assert error.code == "unknown_reference"
    assert error.message.endswith("holds no model products/kapitallebensversicherung/KLV_DE_S.")
    assert state_values(standin, DIRECT, standin.release("N", "emptied")) == standin.expected(DIRECT, "r0")


def test_other_model_points_are_another_identity(standin, failing_environment, monkeypatch):
    """The digest of the points is part of ``engine_version``. The table of a release on other points is
    refused, because the environment does not hold them; another adapter version alone does not matter."""
    adapter, other = delib_testbed_adapter.DelibTestbedAdapter(), standin.release("N", "r0")
    monkeypatch.setenv(delib_testbed_adapter.ENVIRONMENT_VARIABLE, str(standin.environment))
    present = standin.release("N", "r0")
    versions = [release["references"][2]["value"] for release in (present, other)]
    assert versions[0].rpartition(", points ")[0] == versions[1].rpartition(", points ")[0] and versions[0] != versions[1]
    assert refusal(standin, LATER, other).code == "unknown_reference"
    with pytest.raises(Rejection, match="holds other model points, points [0-9a-f]{12}"):
        adapter.model_point_tables(LATER, other, [], None, standin.repositories)
    present["references"][2]["value"] = versions[0].replace("delib-testbed-adapter 1", "delib-testbed-adapter 0")
    (table,) = adapter.model_point_tables(LATER, present, [], None, standin.repositories)
    assert [row[0] for row in table.rows] == ["1", "2", "4", "7"]


def test_an_input_revision_changes_nothing(standin):
    """``regression`` hands over the input revision of the recorded run; the points are the same at every
    state, so the identity stays that of the revision."""
    adapter = delib_testbed_adapter.DelibTestbedAdapter()
    for name in ("main", standin.revisions["r5"][:12]):
        assert adapter.describe(LATER, "N", name, {}, standin.repositories, standin.revisions["r0"]) == \
            standin.release("N", "r5")
    assert adapter.input_revision(standin.release("N", "r5")) == standin.revisions["r5"]
    assert adapter.state_release(standin.release("N", "r0"), standin.revisions["r3"], frozenset(),
                                 standin.repositories) == standin.release("N", "r3")


def test_an_engine_option_is_a_usage_error(deltarecon, tmp_path, capsys):
    assert deltarecon("request", "--revision", "main", "--stage", LATER, "--label", "N", "--run-id", "run", "--output",
                      tmp_path / "request.json", "--engine-option", "path=fast") == 2
    assert "the delib-testbed adapter takes no --engine-option, not 'path'" in capsys.readouterr().err


# --- the parameters and the model point table ----------------------------------------------


def test_the_parameters_of_a_run(standin, deltarecon, tmp_path):
    """The tables of the core and of the product, of the state that is computed; the model point table and
    the schema are none."""
    record = recorded(deltarecon, tmp_path, LATER, standin.revisions["r2"])
    assert stored(record)["parameters"] == [
        {"name": SHARED_TABLE, "type": "keyed_table", "key_columns": ["item"], "value_columns": ["value"],
         "rows": [{"key": ["expense"], "values": [5]}]},
        {"name": OWN_TABLE, "type": "keyed_table", "key_columns": ["policy_year"], "value_columns": ["lapse_rate"],
         "rows": [{"key": [1], "values": [0.5]}]},
        {"name": "products/kapitallebensversicherung/rate_table.csv", "type": "keyed_table",
         "key_columns": ["scenario_id", "t"], "value_columns": ["rate", "label"], "rows": [
             {"key": ["base", 1], "values": [0.01, "flat"]}, {"key": ["base", 2], "values": [0.02, "flat"]},
             {"key": ["low", 1], "values": [-0.001, ""]}]}]


@pytest.mark.parametrize("text, key_columns, rows", [
    ("a,b,c\nx,1,2\nx,2,2\n", ["a", "b"], [(["x", 1], [2]), (["x", 2], [2])]),
    ("a,provenance,b\n01,p,-\n", ["a"], [(["01"], ["-"])]),
    ("a,b\n1,2\n1.0,3\n", ["row"], [([1], [1, 2]), ([2], [1.0, 3])]),  # one number, so no key
    ("a,basis\n5,p\n", ["row"], [([1], [5])]),
    ("a,b\n", ["row"], []),
])
def test_a_parameter_table_finds_its_key(text, key_columns, rows):
    table = delib_testbed_adapter.parameter_table("t.csv", text.encode())
    assert table["key_columns"] == key_columns
    assert [(row["key"], row["values"]) for row in table["rows"]] == rows


@pytest.mark.parametrize("content", [b"", b"a,b\n1\n", b"a,b\n1,2,3\n", b"a,b\n\xff,1\n", b'a,b\n"1,2\n'])
def test_a_file_that_is_no_table_is_named(content):
    with pytest.raises(RuntimeError, match="^t.csv is no table with one field per column in every row"):
        delib_testbed_adapter.parameter_table("t.csv", content)


def test_the_model_point_table_and_a_breakdown(standin, deltarecon, tmp_path):
    """The table passes the checks of DeltaRecon, and a deviation is broken down by its attributes."""
    record = recorded(deltarecon, tmp_path / "run", LATER, standin.revisions["r2"])
    assert deltarecon("regression", record, "--revision", standin.revisions["r3"], "--output", tmp_path / "next") == 1
    assert deltarecon("model-points", record, "--output", tmp_path / "points") == 0
    (table,) = stored(tmp_path / "points" / "model-points.json")["tables"]
    assert (table["name"], table["links"]) == ("points", [])
    assert deltarecon("breakdown", tmp_path / "next" / "compare.run-record.json", "--output",
                      tmp_path / "breakdown.json") == 0
    result = stored(tmp_path / "breakdown.json")
    assert result["compared"] == 4 and [(group["quantities"], group["deviating"]) for group in result["groups"]] == [
        (["expenses", "net_cf"], 1)]
    (given,) = delib_testbed_adapter.DelibTestbedAdapter().model_point_tables(
        LATER, standin.release("N", "r0"), [], None, standin.repositories)
    assert given.columns[:3] == (TableColumn("point_id", "key"), TableColumn("policy_id", "key"),
                                 TableColumn("issue_date", "date"))
    assert given.rows[1] == ("2", "V2", "2016-01-01", "40.5", "3", "0", "")


# --- the classes of paths and revisions ----------------------------------------------------


@pytest.mark.parametrize("path, expected", [
    ("core/Core/__init__.py", "code"), ("core/Core/_system.json", "code"), (SHARED_CODE, "code"),
    ("core/Core/Data/schema_columns.csv", "code"), (SHARED_TABLE, "parameter"),
    ("core/Core/Tables/a.csv", None), ("core/param_usage.py", None), ("core/a.csv", None), ("core/Core/Data/a.md", None),
    ("core/Core2/a.py", None), (OWN_CODE, "code"), (OWN_TABLE, "parameter"),
    ("products/basisrente/Basis_DE_S/_system.json", "code"), ("products/basisrente/KLV_DE_S/a.py", None),
    ("products/basisrente/schema_values.csv", "code"), ("products/basisrente/model_point_table.csv", None),
    ("products/basisrente/run.py", None), ("products/basisrente/Basis_DE_S/a.csv", None),
    ("products/basisrente/Basis_DE_S/CoreData", None), ("products/basisrente/notes.md", None),
    ("products/another/a.csv", None), ("products/a.csv", None), ("tests/a.py", None), ("a.csv", None),
    ("tools/run_baseline.py", None), ("uv.lock", None), ("other/core/Core/a.py", None),
])
def test_the_class_of_a_path(path, expected):
    assert delib_testbed_adapter.path_class(path) == expected


def test_the_classes_of_the_revisions(standin):
    """The classes of every path a revision touches, and those of the paths a stage uses. A text, the model
    points the core ships and its runner have none."""
    adapter, ends = delib_testbed_adapter.DelibTestbedAdapter(), (standin.release("N", "r0"), standin.release("N", "r5"))
    history = adapter.history(*ends, standin.repositories)
    both = {"code", "parameter"}
    assert [(revision.id, set(revision.classes)) for revision in history.revisions] == [
        (standin.revisions[name], classes) for name, classes in (
            ("r1", {"code"}), ("r2", {"parameter"}), ("r3", {"code"}), ("r4", both), ("r5", set()))]
    for stage, classes in ((LATER, {"r1": {"code"}, "r2": {"parameter"}, "r3": {"code"}, "r4": {"parameter"}}),
                           (DIRECT, {"r1": {"code"}, "r4": both})):
        assert adapter.stage_classes(stage, *ends, standin.repositories) == {
            standin.revisions[name]: found for name, found in classes.items()}


# --- the declarations and the text ---------------------------------------------------------


def test_the_declarations_of_the_adapter():
    adapter = delib_testbed_adapter.DelibTestbedAdapter
    assert adapter.realisations == frozenset({"revision", "revision_element"})
    assert adapter.determines == frozenset({"code_state", "parameter_set"}) and adapter.holdable == {}
    assert list(adapter.stages) == list(STAGES) == [f"testbed_{product.folder}" for product in STAGES.values()]
    assert len(STAGES) == 10
    for stage, declaration in adapter.stages.items():
        assert (declaration.domain_reference.id, declaration.domain_reference.version) == (
            f"deltarecon-agent/{stage}", "1")
        assert declaration.quantities == STAGES[stage].names
        assert len(set(declaration.quantities)) == len(declaration.quantities)
        assert {"pols_if", "net_cf"} <= set(declaration.quantities) and "liability_cf" not in declaration.quantities
    assert not hasattr(delib_testbed_adapter.DelibTestbedSession, "project_target")
    assert adapter(4).repositories_folder("elsewhere") == Path("elsewhere")
    assert adapter().repositories_folder(None) == delib_testbed_adapter.REPOSITORIES


def names_in(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def test_the_domain_text_holds_the_declarations():
    """``DOMAIN.md`` names every stage with its model and its quantities in export order, the meaning and the
    unit of every quantity, and the kinds of the columns that are no plain category."""
    text = (CORE / "DOMAIN.md").read_text("utf-8")
    head, *parts = re.split(r"^### `deltarecon-agent/(\w+)`, version 1$", text, flags=re.MULTILINE)
    sections = dict(zip(parts[::2], parts[1::2]))
    assert list(sections) == list(STAGES)
    for stage, section in sections.items():
        line = " ".join(section.split())
        assert f"`products/{STAGES[stage].folder}/{STAGES[stage].model}`" in line, stage
        assert names_in(re.search(r"Quantities: ([^.]+)\.", line).group(1)) == list(STAGES[stage].names), stage
    meanings = re.findall(r"^\| `(\w+)` \| ([^|]+) \| ([^|]+) \|$", head, flags=re.MULTILINE)
    units = {name: unit for name, unit, _ in meanings if unit in ("policies", "EUR", "EUR per policy")}
    declared = {name: unit for product in STAGES.values() for name, unit in product.quantities}
    assert units == declared
    kinds = " ".join(head.split("\n## Model point table\n", 1)[1].split("\n## ", 1)[0].split())
    for kind, names in (("key", delib_testbed_stages.KEYS), ("date", delib_testbed_stages.DATES)):
        assert set(names_in(re.search(rf"`{kind}`: ([^.]+)\.", kinds).group(1))) == names
    assert f"| `{delib_testbed_stages.TIME_BASIS}` |" in head


def imported_modules(path: Path) -> set[str]:
    found, standard = set(), set(sys.stdlib_module_names) | {"__future__"}
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, ast.unparse(node)
            found.add(node.module)
    return {name for name in found if name.partition(".")[0] not in standard}


def test_the_modules_import_what_they_say():
    """The adapter imports the protocol module and the worker count of DeltaRecon, the stage list, the shared
    module ``git_core`` and the standard library; the scripts the modules beside them and the shared one that
    does their work. The worker imports modelx and numpy only when it runs. None imports the agent."""
    assert {path.name: imported_modules(path) for path in CORE.glob("*.py")} == {
        "delib_testbed_adapter.py": {"degelmann.deltarecon.protocol", "degelmann.deltarecon.workers", "git_core",
                                     "delib_testbed_stages"},
        "delib_testbed_stages.py": set(), "delib_testbed_points.py": {"delib_testbed_stages"},
        "delib_testbed_worker.py": {"modelx", "numpy"}, "fetch.py": {"clone_fetch"},
        "build_environment.py": {"environment_build", "delib_testbed_points"},
        "find_points.py": {"delib_testbed_adapter", "delib_testbed_points", "delib_testbed_stages", "fetch"}}
