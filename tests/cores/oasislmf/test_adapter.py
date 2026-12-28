"""The OasisLMF adapter on the stand-in history of ``conftest.py``.

The behaviours of the adapter, each with the tests that hold it:

- a run at the first state: ``test_a_stage_runs_at_the_first_state``; the loss factors of a folder:
  ``test_a_folder_names_further_loss_factors``, ``test_a_text_that_is_no_loss_factor_ends_the_run``
- held inputs: ``test_a_walk_holds_the_inputs_after_a_revision_that_deletes_a_folder``,
  ``test_the_inputs_are_held_or_move_with_the_revisions``,
  ``test_a_search_finds_the_revisions_that_move_a_value``,
  ``test_a_later_state_is_requested_on_the_inputs_of_a_recorded_run``
- a selection: ``test_a_run_of_a_selection_returns_the_values_of_the_full_run``,
  ``test_a_selection_computes_its_folders_at_its_factors_alone``
- inputs that lack folders of the stage: ``test_a_state_that_lacks_folders_of_the_stage_is_refused``,
  ``test_a_revision_state_that_lacks_folders_ends_with_an_error``,
  ``test_elements_that_delete_an_input_file_end_the_run_with_an_error``
- a call that fails: ``test_a_folder_that_fails_leaves_the_others``,
  ``test_the_text_of_a_failure_is_the_same_in_every_run``; an output that is not one finite row per
  model point: ``test_an_output_without_one_finite_row_fails_the_model_point``. How a call fails is
  tested in ``test_worker.py``.
- other files in a test folder: ``test_a_call_sees_the_input_files_alone``
- another number of processes: ``test_another_number_of_processes_gives_the_same_bytes``
- the files of a revision and a subset of its elements: ``test_the_files_of_a_revision_are_those_the_stage_uses``,
  ``test_every_element_gives_its_own_effect_alone``, ``test_an_input_element_applies_to_the_file_a_call_sees``,
  ``test_a_faulty_set_of_elements_is_refused``, ``test_a_subset_run_is_replayed_exactly``
- the elements of several revisions: ``test_a_selection_over_several_revisions_gives_its_own_state``,
  ``test_an_element_without_the_earlier_one_it_was_made_on_is_refused``
- a foreign or unknown revision, a cut-off clone, an option: ``test_a_foreign_or_unknown_revision_is_refused``,
  ``test_a_shallow_clone_has_no_history``, ``test_an_engine_option_is_a_usage_error``; a release identity
  the adapter does not record: ``test_a_release_identity_the_adapter_does_not_record_is_refused``; a commit
  that cannot be restored: ``test_a_commit_that_cannot_be_restored_is_refused``
- a scratch folder the shell would split: ``test_a_scratch_folder_the_shell_would_split_is_refused``
- a state that cannot be loaded: ``test_a_state_that_cannot_be_loaded_ends_with_an_error``,
  ``test_another_environment_ends_the_run_with_an_error``, ``test_a_module_that_raises_is_told_with_the_versions``,
  ``test_a_walk_goes_on_after_a_state_that_cannot_be_loaded``,
  ``test_an_isolation_goes_on_after_a_subset_that_cannot_be_imported``
- the packages of whole states: ``test_the_package_of_a_state_is_kept_and_used_again``,
  ``test_a_kept_package_that_differs_is_replaced``, ``test_a_subset_of_the_code_leaves_no_package``,
  ``test_two_runs_at_once_share_a_package``
- the model point tables: ``test_the_model_point_tables_of_a_stage``, ``test_a_file_is_read_as_the_core_reads_it``,
  ``test_a_number_is_spelled_as_deltarecon_reads_it``, ``test_a_file_that_cannot_be_read_is_named``,
  ``test_the_tables_are_those_of_the_state``, ``test_the_tables_need_no_environment``,
  ``test_model_points_and_breakdown_through_deltarecon``
- the classes of paths and revisions: ``test_the_class_of_a_path``, ``test_the_classes_of_the_revisions``
- the stage lists and the texts: ``test_the_declarations_of_the_adapter``, ``test_the_stage_lists_agree_with_themselves``,
  ``test_the_domain_text_holds_what_the_stage_lists_hold``, ``test_the_domain_text_holds_the_columns_of_the_tables``,
  ``test_the_modules_import_what_they_say``
"""
from __future__ import annotations

import ast
import csv
import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path

import pytest

import oasislmf_adapter
import oasislmf_stages
from degelmann.deltarecon.elements import split
from degelmann.deltarecon.protocol import ModelPointFailure, Rejection, TableColumn, UsageError

CORE = Path(oasislmf_adapter.__file__).resolve().parent
STAGES = oasislmf_stages.STAGES
CONDITIONS, ISSUES, DIRECT = "oasislmf_insurance_conditions", "oasislmf_issues", "oasislmf_issues_direct"
FOLDER = "issues/710"  # the one folder of the stage DIRECT
LOCATION, ACCOUNT = f"validation/{FOLDER}/location.csv", f"validation/{FOLDER}/account.csv"
FORMULA, RULES = "oasislmf/formula.py", "oasislmf/_data/rules.csv"
UNKNOWN = "0123456789abcdef0123456789abcdef01234567"  # no commit of the clone
HELD = frozenset({"input_data"})


def stored(path: Path) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


def export(path: Path) -> tuple[list[str], dict[str, list[float]], dict[str, int]]:
    """The quantity names, the values by model point, and the period by model point of an export."""
    with open(path, newline="", encoding="utf-8") as stream:
        header, *rows = list(csv.reader(stream))
    assert header[:2] == ["model_point_id", "period"]
    values = {row[0]: [float(value) for value in row[2:]] for row in rows}
    return header[2:], values, {row[0]: int(row[1]) for row in rows}


def recorded(deltarecon, folder: Path, stage: str, revision: str, *options, run=()) -> Path:
    """Request ``revision`` with ``options`` and run it with the options ``run`` in ``folder``; the path of
    the run record."""
    request = folder / "request.json"
    assert deltarecon("request", "--revision", revision, "--stage", stage, "--label", "N", "--run-id", "run",
                      "--output", request, *options) == 0
    deltarecon("run", request, *run)
    return folder / "run-record.json"


def enabled_changes(standin, *names: str) -> list[dict]:
    return [{"id": name, "realisation": {"type": "revision", "source": "git", "revision": standin.revisions[name]}}
            for name in names]


def split_up(standin, stage: str, name: str) -> list[dict]:
    """The elements of the revision ``name`` for ``stage``, as the change entries of a manifest."""
    return split(oasislmf_adapter.OasislmfAdapter().revision_files(stage, standin.revisions[name],
                                                                   standin.repositories))


def element(changes: list[dict], path: str, number: int = 1) -> dict:
    (found,) = [change for change in changes if change["id"].endswith(f":{path}:{number}")]
    return found


def opened(standin, stage: str, release: dict, enabled=(), hold=frozenset(), workers: int = 4, repositories=None):
    return oasislmf_adapter.OasislmfAdapter(workers).open(stage, release, list(enabled), None,
                                                          repositories or standin.repositories, hold)


def session_values(session) -> dict[str, list[float]]:
    ids = session.model_point_ids()
    outcomes = session.project_many(ids)
    assert all(period == 1 for ((period, _),) in outcomes)
    return {model_point: values for model_point, ((_, values),) in zip(ids, outcomes)}


def state_values(standin, stage: str, release: dict, enabled=(), hold=frozenset()) -> dict[str, list[float]]:
    with opened(standin, stage, release, enabled, hold) as session:
        return session_values(session)


def refusal(standin, stage: str, release: dict, enabled=(), hold=frozenset(), repositories=None) -> Exception:
    with pytest.raises((Rejection, UsageError, RuntimeError)) as raised:
        with opened(standin, stage, release, enabled, hold, repositories=repositories):
            pass
    return raised.value


def calls_of(scratch: Path) -> list[list[tuple[str, str]]]:
    """The calls of each start of the worker of the open session, as the number of the test folder in its
    stage and the loss factor."""
    (folder,) = scratch.iterdir()
    jobs = sorted(folder.glob("start-*/job"), key=lambda path: int(path.parent.name.rpartition("-")[2]))
    return [[(Path(call["input"]).name, call["factor"]) for call in stored(job)["calls"]] for job in jobs]


# --- a run at the first state --------------------------------------------------------------


@pytest.mark.parametrize("stage", [CONDITIONS, ISSUES, DIRECT])
def test_a_stage_runs_at_the_first_state(standin, deltarecon, tmp_path, scratch, stage):
    """With reinsurance and without, with a loss of zero and with two rows for one location."""
    record = recorded(deltarecon, tmp_path / "first", stage, standin.revisions["r0"])
    response, declared = stored(tmp_path / "first" / "response.json"), STAGES[stage]
    assert response["outcome"] == "succeeded", response
    assert response["domain_reference"] == {"id": f"deltarecon-agent/{stage}", "version": "1"}
    assert response["time_basis"] == {"id": "single_event"}
    assert response["quantities"] == [{"name": name, "unit": "currency of the folder"} for name in declared.names]
    assert response["release"] == standin.release("N", "r0")
    names, values, periods = export(tmp_path / "first" / "results.csv")
    assert names == ["loss_gul", "loss_il", *(["loss_ri"] if stage == ISSUES else [])]
    assert values == standin.expected(stage, "r0")
    assert set(periods.values()) == {1}
    # Four locations per folder at two factors; one of them has a loss of zero after the terms of its policy.
    assert Counter(model_point.rsplit("/", 4)[0] for model_point in values if not model_point.endswith("/0.5")) == \
        dict.fromkeys(declared.folders, 8)
    assert values[f"{declared.folders[0]}/2/A1/10/1.0"][1] == 0
    assert stored(record)["outcome"] == "succeeded" and stored(record)["parameters"] == []
    assert list(scratch.iterdir()) == []  # the restored state is gone


def test_a_folder_names_further_loss_factors(standin):
    """The table of the folder names 0.5 and 1. The latter is the factor every folder is computed at, and
    counts once."""
    factors = {}
    for model_point in standin.expected(CONDITIONS, "r0"):
        folder, _, _, _, factor = model_point.rsplit("/", 4)
        factors.setdefault(folder, set()).add(factor)
    assert factors.pop("insurance_conditions/sc4") == {"1.0", "0.1", "0.5"}
    assert set(map(frozenset, factors.values())) == {frozenset({"1.0", "0.1"})}
    with opened(standin, CONDITIONS, standin.release("N", "r0")) as session:
        assert sorted(session.model_point_ids()) == sorted(standin.expected(CONDITIONS, "r0"))
    files = {"loss_factors.csv": b"event_id,loss_factor\n1,1\n2,.250\n3,1e-1\n4,0.25\n,\n"}
    assert oasislmf_adapter._factors("a", files) == ["1.0", "0.1", "0.25"]


@pytest.mark.parametrize("text", ["", "nan", "inf", "half"])
def test_a_text_that_is_no_loss_factor_ends_the_run(text):
    with pytest.raises(RuntimeError) as raised:
        oasislmf_adapter._factors("a/b", {"loss_factors.csv": f"loss_factor,event_id\n1,1\n{text},2\n".encode()})
    assert str(raised.value) == f"loss_factors.csv of the test folder a/b holds {text!r}, which is no loss factor"


# --- held inputs ---------------------------------------------------------------------------


def test_a_walk_holds_the_inputs_after_a_revision_that_deletes_a_folder(standin, deltarecon, tmp_path):
    """``r3`` deletes the one folder of the stage. The later code runs on the inputs of the first state,
    and the revisions that touch inputs are named as not shown."""
    line = ["r0", "r1", "r2", "r3", "r4", "r5"]
    older = recorded(deltarecon, tmp_path / "first", DIRECT, standin.revisions["r0"])
    assert deltarecon("regression", older, "--revision", standin.revisions["r5"], "--output", tmp_path / "last") == 1
    newer = tmp_path / "last" / "run" / "run-record.json"
    assert deltarecon("walk", older, newer, "--output", tmp_path / "walk") == 0
    result = stored(tmp_path / "walk" / "walk.result.json")
    assert result["ends"] == {"zero": {"state": 0, "outcome": "reproduced"}, "n": {"state": 5, "outcome": "reproduced"}}
    assert result["findings"] == [] and result["unattributed"] == []
    not_shown = [standin.revisions[name] for name in ("r2", "r3")]
    assert result["held"] == [{"kind": "input_data", "classes": ["data"], "not_shown": not_shown,
                               "not_shown_for_stage": not_shown}]
    for state, name in enumerate(line):
        folder = tmp_path / "walk" / f"state-{state:02d}"
        assert stored(folder / "request.json")["release"] == standin.release("N", "r0")
        assert export(folder / "results.csv")[1] == standin.expected(DIRECT, name, "r0"), name
    contributing = [step["revisions"] for step in result["steps"]
                    if any(contribution["contributes"] for contribution in step["contributions"])]
    assert contributing == [[standin.revisions["r1"]], [standin.revisions["r4"]]]


def test_a_search_finds_the_revisions_that_move_a_value(standin, deltarecon, tmp_path):
    older = recorded(deltarecon, tmp_path / "first", DIRECT, standin.revisions["r0"])
    deltarecon("regression", older, "--revision", standin.revisions["r5"], "--output", tmp_path / "last")
    assert deltarecon("search", older, tmp_path / "last" / "run" / "run-record.json", "--output",
                      tmp_path / "search") == 0
    result = stored(tmp_path / "search" / "search.result.json")
    assert [state["outcome"] for state in result["states"]] == ["succeeded"] * len(result["states"])
    assert [contribution["revisions"] for contribution in result["contributions"]] == [
        [standin.revisions["r1"]], [standin.revisions["r4"]]]


def test_the_inputs_are_held_or_move_with_the_revisions(standin):
    """With enabled revisions the state is that of the last one. The inputs are those of the release when
    ``input_data`` is held, and those of the last revision otherwise."""
    release, enabled = standin.release("N", "r0"), enabled_changes(standin, "r1", "r2")
    held = state_values(standin, CONDITIONS, release, enabled, HELD)
    moved = state_values(standin, CONDITIONS, release, enabled)
    assert held == standin.expected(CONDITIONS, "r2", "r0") and moved == standin.expected(CONDITIONS, "r2")
    assert held != moved


# --- a selection ---------------------------------------------------------------------------


def test_a_run_of_a_selection_returns_the_values_of_the_full_run(standin, deltarecon, tmp_path):
    """A value hangs on the whole folder, so the whole folder is computed for one location."""
    recorded(deltarecon, tmp_path / "full", DIRECT, standin.revisions["r0"])
    selected = [f"{FOLDER}/1/A2/10/0.1", f"{FOLDER}/1/A1/20/1.0"]
    recorded(deltarecon, tmp_path / "subset", DIRECT, standin.revisions["r0"], "--subset", *selected)
    _, full, _ = export(tmp_path / "full" / "results.csv")
    assert export(tmp_path / "subset" / "results.csv")[1] == {point: full[point] for point in selected}
    # A model point the state does not hold is rejected, and nothing runs.
    recorded(deltarecon, tmp_path / "unknown", DIRECT, standin.revisions["r0"], "--subset", f"{FOLDER}/1/A2/10/0.5")
    rejected = stored(tmp_path / "unknown" / "response.json")
    assert (rejected["outcome"], rejected["diagnostics"][0]["code"]) == ("rejected", "unknown_model_point")


def test_a_selection_computes_its_folders_at_its_factors_alone(standin, scratch):
    """Opening a state computes nothing. A folder at a factor is computed once, for whatever location."""
    expected = standin.expected(CONDITIONS, "r0")
    number = {folder: str(position) for position, folder in enumerate(STAGES[CONDITIONS].folders)}
    sc5, sc7 = "insurance_conditions/sc5", "insurance_conditions/sc7"
    with opened(standin, CONDITIONS, standin.release("N", "r0")) as session:
        assert calls_of(scratch) == [[]]
        ids = [f"{sc7}/1/A1/10/0.1", f"{sc5}/1/A2/10/1.0", f"{sc7}/1/A1/20/0.1"]
        assert session.project_many(ids) == [[(1, expected[model_point])] for model_point in ids]
        assert calls_of(scratch)[1:] == [[(number[sc7], "0.1"), (number[sc5], "1.0")]]
        assert session.project(f"{sc7}/2/A1/10/0.1") == [(1, expected[f"{sc7}/2/A1/10/0.1"])]
        assert session.project_many([]) == [] and len(calls_of(scratch)) == 2
        assert session.project(f"{sc7}/2/A1/10/1.0") == [(1, expected[f"{sc7}/2/A1/10/1.0"])]
        assert calls_of(scratch)[2:] == [[(number[sc7], "1.0")]]


# --- inputs that lack folders of the stage -------------------------------------------------


def test_a_state_that_lacks_folders_of_the_stage_is_refused(standin, deltarecon, tmp_path, capsys):
    """A result without these model points would read as a loss of them, so the state is refused, with the
    number of the folders and the first names."""
    lacks = ("lacks input files of 2 of the 5 test folders of the stage oasislmf_insurance_conditions (location.csv, "
             "account.csv): insurance_conditions/sc6, insurance_conditions/sc7.")
    output = tmp_path / "refused" / "request.json"
    assert deltarecon("request", "--revision", standin.revisions["r3"], "--stage", CONDITIONS, "--label", "N",
                      "--run-id", "x", "--output", output) == 1
    assert capsys.readouterr().out == (
        f"request: rejected\ndiagnostic: unknown_reference: The commit {standin.revisions['r3']} {lacks}\n")
    assert not output.parent.exists()
    rejection = refusal(standin, CONDITIONS, standin.release("N", "r1", "r3"))
    assert (rejection.code, rejection.message) == (
        "unknown_reference", f"The commit {standin.revisions['r3']} {lacks}")
    # The code of that state runs on the inputs of an earlier one.
    assert state_values(standin, CONDITIONS, standin.release("N", "r3", "r0")) == standin.expected(CONDITIONS, "r3", "r0")
    # A stage with reinsurance needs four files of each folder; of many folders three are named.
    stage = STAGES[ISSUES]
    assert oasislmf_adapter._lack(stage, oasislmf_adapter._lacking(stage, {
        f"validation/{folder}/{name}" for folder in stage.folders for name in ("location.csv", "account.csv")})) == (
        "input files of 6 of the 6 test folders of the stage oasislmf_issues (location.csv, account.csv, ri_info.csv, "
        "ri_scope.csv): issues/721, issues/721_0, issues/724 and 3 more")


def test_a_revision_state_that_lacks_folders_ends_with_an_error(standin, scratch):
    """The request is accepted, and the state after its last revision cannot be restored."""
    error = refusal(standin, DIRECT, standin.release("N", "r0"), enabled_changes(standin, "r1", "r2", "r3"))
    assert type(error) is RuntimeError and str(error) == (
        f"The commit {standin.revisions['r3']} lacks input files of 1 of the 1 test folders of the stage "
        "oasislmf_issues_direct (location.csv, account.csv): issues/710.")
    assert list(scratch.iterdir()) == []


def test_elements_that_delete_an_input_file_end_the_run_with_an_error(standin, scratch):
    (deleted,) = split_up(standin, DIRECT, "deleted")
    assert deleted["realisation"]["path"] == ACCOUNT
    error = refusal(standin, DIRECT, standin.release("N", "r0"), [deleted])
    assert type(error) is RuntimeError and str(error) == (
        "the enabled elements leave the state without input files of 1 of the 1 test folders of the stage "
        "oasislmf_issues_direct (location.csv, account.csv): issues/710")
    assert list(scratch.iterdir()) == []


# --- a call that fails -----------------------------------------------------------------------


def test_a_folder_that_fails_leaves_the_others(standin, monkeypatch):
    """``fmpy`` raises in one folder. Every model point of the folder fails, at both factors, and the others
    have their values. No exception leaves the session but the failure of a single model point."""
    monkeypatch.setattr(oasislmf_adapter, "GRACE", 1)
    expected, folder = standin.expected(CONDITIONS, "r0"), "insurance_conditions/sc5"
    with opened(standin, CONDITIONS, standin.release("N", "failing")) as session:
        ids = session.model_point_ids()
        outcomes = dict(zip(ids, session.project_many(ids)))
        with pytest.raises(ModelPointFailure, match="no profile"):
            session.project(f"{folder}/1/A1/10/1.0")
    failed = {point: str(outcome) for point, outcome in outcomes.items() if isinstance(outcome, ModelPointFailure)}
    assert failed == {point: "fmpy ended with the status 1: ValueError: no profile in <call>/run"
                      for point in expected if point.startswith(f"{folder}/")} and len(failed) == 8
    assert {point: outcome for point, outcome in outcomes.items() if point not in failed} == {
        point: [(1, values)] for point, values in expected.items() if point not in failed}


def test_the_text_of_a_failure_is_the_same_in_every_run(standin, deltarecon, tmp_path, monkeypatch):
    """In another scratch folder, here one behind a symbolic link, with other processes, and with another
    number of calls at a time."""
    monkeypatch.setattr(oasislmf_adapter, "GRACE", 1)
    responses = []
    for name in ("a", "behind-the-link"):
        (tmp_path / name).mkdir()
    (tmp_path / "another-folder-with-a-longer-name").symlink_to("behind-the-link")
    for name, workers in (("a", 1), ("another-folder-with-a-longer-name", 4)):
        monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / name))
        recorded(deltarecon, tmp_path / f"run-{name}", CONDITIONS, standin.revisions["failing"],
                 run=("--workers", workers))
        responses.append((tmp_path / f"run-{name}" / "response.json").read_bytes())
    assert responses[0] == responses[1]
    response = json.loads(responses[0])
    assert response["outcome"] == "failed" and len(response["failed_model_points"]) == 8


ROW = {"portnumber": "1", "accnumber": "A1", "locnumber": "10", "loss_gul": "5", "loss_il": "3.5"}


@pytest.mark.parametrize("rows, outcome", [
    ([ROW], [(1, [5.0, 3.5])]),
    ([ROW | {"loss_il": "0", "loss_gul": "1e3"}], [(1, [1000.0, 0.0])]),
    ([ROW | {"locnumber": "11"}], "the output of the core has no row for the location"),
    ([], "the output of the core has no row for the location"),
    ([ROW, ROW], "the output of the core has 2 rows for the location"),
    ([ROW | {"loss_il": ""}], "the output of the core has no finite number for loss_il: ''"),
    ([ROW | {"loss_gul": "nan"}], "the output of the core has no finite number for loss_gul: 'nan'"),
    ([ROW | {"loss_il": "-inf"}], "the output of the core has no finite number for loss_il: '-inf'"),
    ([ROW | {"loss_il": "many"}], "the output of the core has no finite number for loss_il: 'many'"),
    ([{name: text for name, text in ROW.items() if name != "loss_il"}], "the output of the core lacks the column loss_il"),
    ([{name: text for name, text in ROW.items() if name != "accnumber"}],
     "the output of the core lacks the column accnumber"),
])
def test_an_output_without_one_finite_row_fails_the_model_point(rows, outcome):
    """A missing row is never read as a loss of zero."""
    header = list(rows[0] if rows else ROW)

    class Worker:
        def compute(self, calls):
            return {call: {"rows": [header, *([row[name] for name in header] for row in rows)]} for call in calls}

    point = oasislmf_adapter.Point(FOLDER, ("1", "A1", "10"), "1.0")
    session = oasislmf_adapter.OasislmfSession(STAGES[DIRECT], [point], Worker())
    (answer,) = session.project_many([point.id])
    assert (str(answer) if isinstance(answer, ModelPointFailure) else answer) == outcome


def test_a_call_sees_the_input_files_alone(standin, scratch):
    """Every test folder of the history also holds a file whose name begins as that of an input file, and an
    expected result. The stand-in refuses a file it does not know."""
    with opened(standin, ISSUES, standin.release("N", "r0")) as session:
        (folder,) = scratch.iterdir()
        assert {path.name for path in folder.glob("input/*/*")} == {"location.csv", "account.csv", "ri_info.csv",
                                                                    "ri_scope.csv"}
        assert session.project("issues/721/1/A1/10/1.0")
    listed = subprocess.run(["git", "-C", str(standin.clone), "ls-tree", "-r", "--name-only", standin.revisions["r0"],
                             "--", "validation/issues/721"], capture_output=True, text=True, check=True).stdout.split()
    assert [path.rpartition("721/")[2] for path in listed] == [
        "account.csv", "expected/loc.csv", "location.csv", "ri_info.csv", "ri_scope.csv", "ri_scope_old.csv"]


def test_another_number_of_processes_gives_the_same_bytes(standin, deltarecon, tmp_path):
    """Also from ``replay``, which runs a request again and compares."""
    record = recorded(deltarecon, tmp_path / "one", CONDITIONS, standin.revisions["r1"], run=("--workers", 1))
    recorded(deltarecon, tmp_path / "many", CONDITIONS, standin.revisions["r1"], run=("--workers", 7))
    assert deltarecon("replay", record, "--workers", 3) == 0
    assert stored(tmp_path / "one" / "replay-record.json")["outcome"] == "reproduced_exactly"
    exports = {(folder / "results.csv").read_bytes()
               for folder in (tmp_path / "one", tmp_path / "one" / "replay", tmp_path / "many")}
    assert len(exports) == 1
    assert oasislmf_adapter.OasislmfAdapter(7).workers == 7


# --- the files of a revision and a subset of its elements ----------------------------------


def test_the_files_of_a_revision_are_those_the_stage_uses(standin):
    """The code, and the input files of the folders of the stage. An input file of another stage or of a
    folder in no stage, an expected result, the output of a run and a text have no part in a run."""
    adapter = oasislmf_adapter.OasislmfAdapter()
    other = "validation/insurance_conditions/sc4/location.csv"
    left_out = {"docs/guide.txt", "validation/insurance_conditions/sc2/location.csv",
                "validation/insurance_conditions/sc4/runs/location.csv",
                *(f"validation/{folder}/expected/loc.csv" for stage in (CONDITIONS, ISSUES, DIRECT)
                  for folder in (*STAGES[stage].folders, "insurance_conditions/sc2"))}
    for stage, own, others in ((DIRECT, [LOCATION], {other}), (CONDITIONS, [other], {LOCATION}),
                               (ISSUES, [], {LOCATION, other})):
        files = adapter.revision_files(stage, standin.revisions["parts"], standin.repositories)
        assert (files.source, files.before, files.revision) == ("git", standin.revisions["r0"],
                                                                standin.revisions["parts"])
        assert [(file.path, file.change_class) for file in files.files] == [
            (RULES, "code"), (FORMULA, "code"), *((path, "data") for path in own)]
        assert all(file.before and file.after and file.before != file.after for file in files.files)
        assert set(files.left_out) == left_out | others
    files = adapter.revision_files(DIRECT, standin.revisions["r3"], standin.repositories)
    assert [(file.path, file.after) for file in files.files] == [(ACCOUNT, None), (LOCATION, None)]


def test_every_element_gives_its_own_effect_alone(standin):
    """Two hunks of a module, a rule table of the package, and an input file; none and all of them give
    the state before and the state after."""
    changes, release = split_up(standin, DIRECT, "parts"), standin.release("N", "r0")
    parts = {(FORMULA, 1): {"factor": 2}, (FORMULA, 2): {"offset": 30}, (RULES, 1): {"surcharge": 8},
             (LOCATION, 1): {"raised": (FOLDER,)}}
    assert len(changes) == len(parts)
    seen = [standin.expected(DIRECT, "r0")]
    assert state_values(standin, DIRECT, release) == seen[0]
    for place, members in parts.items():
        values = state_values(standin, DIRECT, release, [element(changes, *place)])
        assert values == standin.expected(DIRECT, standin.spec("r0", **members)), place
        assert values not in seen, place
        seen.append(values)
    assert state_values(standin, DIRECT, release, changes) == standin.expected(DIRECT, "parts")
    both = [element(changes, FORMULA, 1), element(changes, RULES)]
    assert state_values(standin, DIRECT, release, both) == standin.expected(
        DIRECT, standin.spec("r0", factor=2, surcharge=8))


def test_an_input_element_applies_to_the_file_a_call_sees(standin):
    """The file before the revision is that of the input-data commit, whatever the state commit holds."""
    raised = element(split_up(standin, DIRECT, "parts"), LOCATION)
    values = state_values(standin, DIRECT, standin.release("N", "r2", "r0"), [raised])
    assert values == standin.expected(DIRECT, "r2", standin.spec("r0", raised=(FOLDER,)))
    rejection = refusal(standin, DIRECT, standin.release("N", "r0", "r2"), [raised])
    assert (rejection.code, rejection.change_ids) == ("invalid_manifest", [raised["id"]])
    assert "is not the file before the revision" in rejection.message


def test_a_faulty_set_of_elements_is_refused(standin, scratch):
    """An element with a revision, elements of two revisions, one of another source, one of a file the stage
    does not use, and one on a state whose file is another; before anything is restored."""
    release, parts = standin.release("N", "r0"), split_up(standin, DIRECT, "parts")
    foreign, faulty = (json.loads(json.dumps(parts[1])) for _ in range(2))
    foreign["realisation"]["source"] = "toy_folders"
    faulty["realisation"]["path"] = "validation/insurance_conditions/sc4/location.csv"
    other = split_up(standin, DIRECT, "renamed")[0]
    (revision,) = enabled_changes(standin, "r1")
    for enabled, code, named in (([parts[0], revision], "invalid_manifest", "r1"),
                                 ([parts[0], other], "invalid_manifest", other["id"]),
                                 ([parts[0], foreign], "unsupported_realisation", foreign["id"]),
                                 ([parts[0], faulty], "invalid_manifest", faulty["id"])):
        rejection = refusal(standin, DIRECT, release, enabled)
        assert (rejection.code, rejection.change_ids) == (code, [named])
    rejection = refusal(standin, DIRECT, standin.release("N", "r1"), [element(parts, FORMULA, 1)])
    assert (rejection.code, rejection.change_ids) == ("invalid_manifest", [element(parts, FORMULA, 1)["id"]])
    assert list(scratch.iterdir()) == []


def test_a_subset_run_is_replayed_exactly(standin, deltarecon, tmp_path):
    """Through the commands: ``elements``, a request that enables two of them, ``run`` and ``replay``."""
    folder = tmp_path / "run"
    folder.mkdir()
    assert deltarecon("elements", "--revision", standin.revisions["parts"], "--stage", DIRECT, "--label", "N",
                      "--output", folder / "elements.json") == 0
    ids = [change["id"] for change in stored(folder / "elements.json")["changes"]]
    enabled = [identifier for identifier in ids if FORMULA in identifier or LOCATION in identifier]
    assert len(ids) == 4 and len(enabled) == 3
    record = recorded(deltarecon, folder, DIRECT, standin.revisions["r0"], "--manifest", folder / "elements.json",
                      "--enable", *enabled)
    assert export(folder / "results.csv")[1] == standin.expected(DIRECT, standin.spec("parts", surcharge=0))
    assert deltarecon("replay", record) == 0
    assert (folder / "results.csv").read_bytes() == (folder / "replay" / "results.csv").read_bytes()


def split_between(standin, deltarecon, output: Path, stage: str, older: str, newer: str) -> dict[str, list[dict]]:
    """The elements of every revision after the state ``older`` up to ``newer``, through the command
    ``elements``, which writes the manifest ``output``; by the name of their revision."""
    assert deltarecon("elements", "--older", standin.revisions[older], "--newer", standin.revisions[newer], "--stage",
                      stage, "--label", "N", "--output", output) == 0
    names = {revision: name for name, revision in standin.revisions.items()}
    changes = {}
    for change in stored(output)["changes"]:
        changes.setdefault(names[change["realisation"]["revision"]], []).append(change)
    return changes


def test_a_selection_over_several_revisions_gives_its_own_state(standin, deltarecon, tmp_path):
    """``r1`` changes the code, ``r2`` an input file, ``r3`` deletes two folders of the stage, and ``r4``
    changes a rule table. Any selection without ``r3`` runs on ``r0``; with ``r3`` the state lacks
    folders. All elements but those of the input files give the later code on the inputs of ``r0``."""
    changes = split_between(standin, deltarecon, tmp_path / "elements.json", CONDITIONS, "r0", "r5")
    assert {name: {change["class"] for change in own} for name, own in changes.items()} == {
        "r1": {"code"}, "r2": {"data"}, "r3": {"data"}, "r4": {"code"}}
    members = {"r1": {"factor": 2}, "r2": {"raised": ("insurance_conditions/sc5",)}, "r4": {"surcharge": 8}}
    release, seen = standin.release("N", "r0"), []
    for size in range(4):
        for names in itertools.combinations(members, size):
            state = standin.spec("r0", **{key: value for name in names for key, value in members[name].items()})
            values = state_values(standin, CONDITIONS, release, [change for name in names for change in changes[name]])
            assert values == standin.expected(CONDITIONS, state), names
            assert values not in seen, names
            seen.append(values)
    assert len(seen) == 8
    code = [change for own in changes.values() for change in own if change["class"] == "code"]
    assert state_values(standin, CONDITIONS, release, code) == standin.expected(CONDITIONS, "r5", "r0")
    error = refusal(standin, CONDITIONS, release, [change for own in changes.values() for change in own])
    assert type(error) is RuntimeError and "leave the state without input files of 2 of the 5" in str(error)


def test_an_element_without_the_earlier_one_it_was_made_on_is_refused(standin, deltarecon, tmp_path, scratch):
    """``repaired`` takes the broken line of ``unloadable`` back. Without ``unloadable`` there is no such line."""
    changes = split_between(standin, deltarecon, tmp_path / "elements.json", DIRECT, "r0", "repaired")
    back, release = element(changes["repaired"], "oasislmf/__init__.py"), standin.release("N", "r0")
    rejection = refusal(standin, DIRECT, release, [back])
    assert (rejection.code, rejection.change_ids) == ("elements_not_applicable", [back["id"]])
    assert list(scratch.iterdir()) == []  # nothing was restored
    assert state_values(standin, DIRECT, release, [*changes["unloadable"], *changes["repaired"]]) == \
        standin.expected(DIRECT, "repaired")


def test_a_later_state_is_requested_on_the_inputs_of_a_recorded_run(standin, deltarecon, tmp_path, capsys):
    """``r3`` deletes the one folder of the stage. A request for a later state is refused, and with
    ``--input-data-from`` it takes the input files of the recorded run."""
    first = recorded(deltarecon, tmp_path / "first", DIRECT, standin.revisions["r0"])
    request = tmp_path / "request.json"
    arguments = ["request", "--revision", standin.revisions["r4"], "--stage", DIRECT, "--label", "N", "--run-id",
                 "later", "--output", request]
    capsys.readouterr()
    assert deltarecon(*arguments) == 1
    assert capsys.readouterr().out.startswith("request: rejected\ndiagnostic: unknown_reference: ")
    assert deltarecon(*arguments, "--input-data-from", first) == 0
    assert stored(request)["release"] == standin.release("N", "r4", "r0")
    assert deltarecon("run", request) == 0
    assert export(tmp_path / "results.csv")[1] == standin.expected(DIRECT, "r4", "r0")


# --- a foreign or unknown revision, a cut-off clone, an option ------------------------------


def test_a_foreign_or_unknown_revision_is_refused(standin, deltarecon, tmp_path, monkeypatch, scratch, capsys):
    """In a fixed order, each before anything is restored: a revision of another source, a missing
    environment, an identity the adapter does not record, a missing clone, a commit the clone lacks."""
    foreign = [{"id": "x", "realisation": {"type": "revision", "source": "toy_folders", "revision": "x"}}]
    unrecorded, nowhere = standin.release("N", "r0"), tmp_path / "nowhere"
    unrecorded["references"][2]["value"] = "oasislmf-adapter 0, Python 2.7"
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
    assert refusal(standin, DIRECT, unrecorded, foreign, repositories=nowhere).code == "unsupported_realisation"
    error = refusal(standin, DIRECT, unrecorded, repositories=nowhere)
    assert isinstance(error, UsageError) and "cores/oasislmf/build_environment.py" in str(error)
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(standin.environment))
    assert "names the engine_version" in refusal(standin, DIRECT, unrecorded, repositories=nowhere).message
    rejection = refusal(standin, DIRECT, standin.release("N", "r0"), repositories=nowhere)
    assert "There is no clone" in rejection.message and "cores/oasislmf/fetch.py" in rejection.message
    enabled = enabled_changes(standin, "r1", "r2")
    enabled[0]["realisation"]["revision"] = UNKNOWN
    rejection = refusal(standin, DIRECT, standin.release("N", "r0"), enabled)
    assert (rejection.code, rejection.change_ids) == ("invalid_manifest", ["r1"])
    for name in (UNKNOWN, "no-such-branch"):
        assert deltarecon("request", "--revision", name, "--stage", DIRECT, "--label", "N", "--run-id", "x",
                          "--output", tmp_path / "request.json") == 1
        assert capsys.readouterr().out.startswith("request: rejected\ndiagnostic: unknown_reference: ")
    assert not (tmp_path / "request.json").exists() and list(scratch.iterdir()) == []


def test_a_shallow_clone_has_no_history(standin, tmp_path):
    subprocess.run(["git", "clone", "--quiet", "--depth", "1", f"file://{standin.clone}",
                    str(tmp_path / "oasislmf")], check=True, capture_output=True)
    adapter = oasislmf_adapter.OasislmfAdapter()
    with pytest.raises(UsageError, match="is cut off"):
        adapter.history(standin.release("N", "r4"), standin.release("N", "r5"), tmp_path)
    with pytest.raises(UsageError, match="is cut off"):
        adapter.revision_files(DIRECT, "main", tmp_path)


def test_an_engine_option_is_a_usage_error(deltarecon, tmp_path, monkeypatch, capsys):
    """The option is refused before anything is read: neither the clone nor the environment exists."""
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
    assert deltarecon("request", "--revision", "main", "--stage", DIRECT, "--label", "N", "--run-id", "x",
                      "--output", tmp_path / "request.json", "--engine-option", "factor=0.5",
                      repositories=tmp_path / "nowhere") == 2
    assert capsys.readouterr().err.startswith("error: the OasisLMF adapter takes no --engine-option, not 'factor'")


@pytest.mark.parametrize("change, message", [
    (lambda references: references.pop(), "exactly one reference of each kind"),
    (lambda references: references.append({"kind": "parameter_set", "value": references[0]["value"]}),
     "exactly one reference of each kind code_state, input_data, and engine_version"),
    (lambda references: references[1].update(value=f"git:https://example.org/other@{UNKNOWN}"), "knows no repository"),
    (lambda references: references[0].update(value="main"), "of the form"),
    (lambda references: references[1].update(artifact={"path": "a", "sha256": "0" * 64}), "names an artifact"),
    (lambda references: references[0].update(value=f"git:{oasislmf_adapter.REPOSITORY_URL}@{UNKNOWN}"),
     f"holds no commit {UNKNOWN}"),
], ids=["missing", "surplus", "repository", "no hash", "artifact", "unknown commit"])
def test_a_release_identity_the_adapter_does_not_record_is_refused(standin, change, message):
    release = standin.release("N", "r0")
    change(release["references"])
    with pytest.raises(Rejection) as raised:
        oasislmf_adapter.OasislmfAdapter().resolve(DIRECT, release, standin.repositories)
    assert raised.value.code == "unknown_reference" and message in raised.value.message


def test_a_commit_that_cannot_be_restored_is_refused(standin, tmp_path):
    """A link in the place of a file, no package, and a file whose content the clone does not hold; in the
    package and in the input files."""
    clone, first = tmp_path / "copy" / "oasislmf", standin.revisions["r0"]
    shutil.copytree(standin.clone, clone)

    def git(*arguments: str) -> str:
        return subprocess.run(["git", "-C", str(clone), "-c", "user.name=Test", "-c", "user.email=test@example.org",
                               *arguments], check=True, capture_output=True, text=True).stdout.strip()

    def refused(code: str, data: str) -> str:
        release = standin.release("N", "r0")
        for reference, revision in zip(release["references"], (code, data)):
            reference["value"] = f"git:{oasislmf_adapter.REPOSITORY_URL}@{revision}"
        with pytest.raises(Rejection) as raised:
            oasislmf_adapter.OasislmfAdapter().resolve(DIRECT, release, clone.parent)
        assert raised.value.code == "unknown_reference"
        return raised.value.message

    git("checkout", "--quiet", first)
    for path, target in ((LOCATION, "account.csv"), (FORMULA, "manager.py")):
        (clone / path).unlink()
        (clone / path).symlink_to(target)
    git("commit", "--quiet", "--all", "--message", "Test")
    linked = git("rev-parse", "HEAD")
    assert refused(first, linked).startswith(f"The commit {linked} holds {LOCATION}, which is not a regular file")
    assert refused(linked, first).startswith(f"The commit {linked} holds {FORMULA}, which is not a regular file")
    shutil.rmtree(clone / "oasislmf")
    git("commit", "--quiet", "--all", "--message", "Test")
    bare = git("rev-parse", "HEAD")
    assert refused(bare, first) == f"The commit {bare} holds no package oasislmf/."
    for missing, path in enumerate((FORMULA, LOCATION), 1):
        blob = git("rev-parse", f"{first}:{path}")
        (clone / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        message = refused(first, first)
        assert f" does not hold the content of {missing} files of the commits {first} and {first};" in message


# --- the scratch folder --------------------------------------------------------------------


def test_a_scratch_folder_the_shell_would_split_is_refused(standin, deltarecon, tmp_path, monkeypatch, capsys):
    """The core does not quote the paths it hands to the shell. The run ends with a usage error that names
    the folder, nothing is computed and nothing stays."""
    folder = tmp_path / "with a blank"
    folder.mkdir()
    assert deltarecon("request", "--revision", standin.revisions["r0"], "--stage", DIRECT, "--label", "N", "--run-id",
                      "x", "--output", tmp_path / "request.json") == 0
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    capsys.readouterr()
    assert deltarecon("run", tmp_path / "request.json") == 2
    error = capsys.readouterr().err
    assert error.startswith(f"error: the scratch folder {folder}/") and "TMPDIR" in error
    assert list(folder.iterdir()) == [] and not (tmp_path / "response.json").exists()
    for character in "\t\n\"'`$&|;<>()*?[]{}!#~\\:^":
        assert not oasislmf_adapter.PLAIN_PATH.fullmatch(f"/tmp/a{character}b"), character
    assert oasislmf_adapter.PLAIN_PATH.fullmatch("/tmp/größe_1/a.b,c+d@e%f=g-h")


# --- a state that cannot be loaded ---------------------------------------------------------


def test_a_state_that_cannot_be_loaded_ends_with_an_error(standin, deltarecon, tmp_path, scratch):
    """The package raises when it is imported: the run has a response and a record, and no result."""
    record = recorded(deltarecon, tmp_path / "run", DIRECT, standin.revisions["unloadable"])
    response = stored(tmp_path / "run" / "response.json")
    assert (response["outcome"], stored(record)["outcome"]) == ("error", "error")
    assert response["diagnostics"] == [{"code": "state_not_readable", "message": (
        "RuntimeError: the core cannot be loaded: RuntimeError: the package of this state is broken")}]
    assert not (tmp_path / "run" / "results.csv").exists() and list(scratch.iterdir()) == []


def test_another_environment_ends_the_run_with_an_error(standin, own_environment, deltarecon, tmp_path):
    """The descriptor names versions the interpreter does not have. The identity names them, the worker
    reports what it imports, and the run names both; a module it cannot import is named as such."""
    path = own_environment / "environment.json"
    descriptor = stored(path)
    imported = f"Python {descriptor['python']}, yaml {descriptor['modules']['yaml']}"
    path.write_text(json.dumps(descriptor | {"modules": {"yaml": "1.0"}}), "utf-8")
    recorded(deltarecon, tmp_path / "run", DIRECT, standin.revisions["r0"])
    response = stored(tmp_path / "run" / "response.json")
    assert response["outcome"] == "error"
    assert response["diagnostics"] == [{"code": "state_not_readable", "message": (
        f"RuntimeError: the worker imports {imported}; the release identity names Python {descriptor['python']}, yaml "
        "1.0")}]
    path.write_text(json.dumps(descriptor | {"modules": {"no_such_module": "1.0"}}), "utf-8")
    assert "no_such_module not importable; the release identity names" in str(
        refusal(standin, DIRECT, standin.release("N", "r0")))


def test_a_module_that_raises_is_told_with_the_versions(standin, own_environment, tmp_path, monkeypatch):
    """A module of the descriptor raises when it is imported, as one does whose compiled library is missing. The
    list of the worker ends before it, so what was raised is named first and then both lists."""
    (tmp_path / "unlinked.py").write_text("raise OSError('cannot load the library')\n", "utf-8")
    # The worker finds a module beside its script.
    monkeypatch.setattr(oasislmf_adapter, "WORKER", Path(shutil.copy(oasislmf_adapter.WORKER, tmp_path)))
    path = own_environment / "environment.json"
    descriptor = stored(path)
    path.write_text(json.dumps(descriptor | {"modules": descriptor["modules"] | {"unlinked": "1.0"}}), "utf-8")
    imported = f"Python {descriptor['python']}, yaml {descriptor['modules']['yaml']}"
    assert str(refusal(standin, DIRECT, standin.release("N", "r0"))) == (
        f"the core cannot be loaded: OSError: cannot load the library; the worker imports {imported}; the release "
        f"identity names {imported}, unlinked 1.0")


def test_another_wheel_or_lock_is_another_identity(standin, own_environment):
    before, path = standin.release("N", "r0"), own_environment / "environment.json"
    descriptor = stored(path)
    assert before["references"][2]["value"] == (
        f"oasislmf-adapter 1, Python {descriptor['python']}, yaml {descriptor['modules']['yaml']}, "
        f"lock {descriptor['lock_sha256'][:12]}, wheel {descriptor['wheel_sha256'][:12]}")
    for member in ("lock_sha256", "wheel_sha256"):
        path.write_text(json.dumps(descriptor | {member: "f" * 64}), "utf-8")
        assert "names the engine_version" in refusal(standin, DIRECT, before).message
        path.write_text(json.dumps({key: value for key, value in descriptor.items() if key != member}), "utf-8")
        assert isinstance(refusal(standin, DIRECT, before), UsageError)


def test_a_walk_goes_on_after_a_state_that_cannot_be_loaded(standin, deltarecon, tmp_path):
    older = recorded(deltarecon, tmp_path / "first", DIRECT, standin.revisions["r0"])
    deltarecon("regression", older, "--revision", standin.revisions["repaired"], "--output", tmp_path / "last")
    assert deltarecon("walk", older, tmp_path / "last" / "run" / "run-record.json", "--output", tmp_path / "walk") == 0
    result = stored(tmp_path / "walk" / "walk.result.json")
    assert [state["outcome"] for state in result["states"]] == ["succeeded", "error", "succeeded"]
    assert [step["revisions"] for step in result["steps"]] == [
        [standin.revisions["unloadable"], standin.revisions["repaired"]]]


def test_an_isolation_goes_on_after_a_subset_that_cannot_be_imported(standin, deltarecon, tmp_path):
    """``renamed`` raises the surcharge and renames a constant in three modules. A subset with a part of the
    new name leaves a package that cannot be imported: its run ends with an error, and the search finds
    the one element that moves a value."""
    changes = split_up(standin, DIRECT, "renamed")
    assert {change["realisation"]["path"] for change in changes} == {
        RULES, FORMULA, "oasislmf/manager.py", "oasislmf/pytools/fmpy.py"}
    error = refusal(standin, DIRECT, standin.release("N", "r0"), [element(changes, FORMULA)])
    assert type(error) is RuntimeError
    assert str(error).startswith("the core cannot be loaded: ImportError: cannot import name 'FACTOR' from")
    assert "<state>/oasislmf/formula.py" in str(error)
    older = recorded(deltarecon, tmp_path / "first", DIRECT, standin.revisions["r0"])
    deltarecon("regression", older, "--revision", standin.revisions["renamed"], "--output", tmp_path / "last")
    assert deltarecon("walk", older, tmp_path / "last" / "run" / "run-record.json", "--output", tmp_path / "walk") == 0
    assert deltarecon("isolate", tmp_path / "walk", "--revision", standin.revisions["renamed"], "--output",
                      tmp_path / "isolation") == 0
    result = stored(tmp_path / "isolation" / "isolate.result.json")
    assert {run["outcome"] for run in result["runs"]} == {"error", "succeeded"}
    assert result["selected"] == [element(changes, RULES)["id"]]


# --- the packages of whole states ----------------------------------------------------------


def packages(environment: Path) -> list[Path]:
    return sorted(path for path in (environment / "packages").glob("*") if path.is_dir())


def test_the_package_of_a_state_is_kept_and_used_again(standin, own_environment, monkeypatch):
    """One folder per content: ``r1``, ``r2`` and ``r3`` hold the same code. What numba stores beside the
    source stays there. Under other settings of numba the functions are others, so the folder is, too."""
    for state in ("r1", "r2"):
        state_values(standin, DIRECT, standin.release("N", state, "r0"))
    (kept,) = packages(own_environment)
    assert re.fullmatch(r"[0-9a-f]{64}", kept.name)
    stored_function = kept / "oasislmf" / "pytools" / "__pycache__" / "fm.compute-1.py38.nbi"
    stored_function.write_bytes(b"compiled")
    changed = kept.stat().st_mtime_ns
    assert state_values(standin, DIRECT, standin.release("N", "r3", "r0")) == standin.expected(DIRECT, "r3", "r0")
    assert packages(own_environment) == [kept] and stored_function.read_bytes() == b"compiled"
    assert kept.stat().st_mtime_ns == changed
    state_values(standin, DIRECT, standin.release("N", "r4", "r0"))
    assert len(packages(own_environment)) == 2
    monkeypatch.setitem(oasislmf_adapter.NUMBA, "NUMBA_BOUNDSCHECK", "0")
    state_values(standin, DIRECT, standin.release("N", "r4", "r0"))
    assert len(packages(own_environment)) == 3


def changed_file(package: Path) -> None:
    (package / "formula.py").write_text("FACTOR = 5\nOFFSET = 0\n", "utf-8")


def missing_file(package: Path) -> None:
    (package / "formula.py").unlink()


def surplus_file(package: Path) -> None:
    (package / "yaml.py").write_text("", "utf-8")


def linked(name: str):
    """What stands at ``name`` lies in the folder of the environment, and a symbolic link to it in its place."""
    def change(package: Path) -> None:
        away = package.parents[2] / name
        (package / name).rename(away)
        (package / name).symlink_to(away)
    return change


@pytest.mark.parametrize("change", [changed_file, missing_file, surplus_file, linked("formula.py"), linked("_data")],
                         ids=["changed", "missing", "surplus", "linked file", "linked folder"])
def test_a_kept_package_that_differs_is_replaced(standin, own_environment, change):
    """As a whole and with the functions stored in it, never repaired; also what a run that was stopped
    while it replaced one has left."""
    release = standin.release("N", "r0")
    state_values(standin, DIRECT, release)
    (kept,) = packages(own_environment)
    before = {path.relative_to(kept): path.read_bytes() for path in kept.rglob("*")
              if path.is_file() and "__pycache__" not in path.parts}
    (kept / "oasislmf" / "pytools" / "__pycache__" / "fm.compute-1.py38.nbi").write_bytes(b"compiled")
    change(kept / "oasislmf")
    for left in ("new", "old"):
        (own_environment / "packages" / left).mkdir()
        (own_environment / "packages" / left / "part").write_text("", "utf-8")
    assert state_values(standin, DIRECT, release) == standin.expected(DIRECT, "r0")
    assert packages(own_environment) == [kept] and list(kept.rglob("*.nbi")) == []
    assert {path.relative_to(kept): path.read_bytes() for path in kept.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts} == before


def test_a_subset_of_the_code_leaves_no_package(standin, own_environment, scratch):
    """It is restored in the scratch folder. A subset of input files alone runs with the kept package."""
    changes, release = split_up(standin, DIRECT, "parts"), standin.release("N", "r0")
    state_values(standin, DIRECT, release, [element(changes, RULES), element(changes, LOCATION)])
    assert not (own_environment / "packages").exists() and list(scratch.iterdir()) == []
    state_values(standin, DIRECT, release, [element(changes, LOCATION)])
    assert len(packages(own_environment)) == 1


def test_two_runs_at_once_share_a_package(standin, own_environment):
    adapter = oasislmf_adapter.OasislmfAdapter()
    git_dir = oasislmf_adapter.CORE.clone(standin.repositories)
    revision = standin.revisions["r0"]
    package, folders = adapter.locate(git_dir, DIRECT, revision, revision).package, []
    runs = [threading.Thread(target=lambda: folders.append(
        oasislmf_adapter._stored(git_dir, adapter.environment(), package))) for _ in range(8)]
    for run in runs:
        run.start()
    for run in runs:
        run.join(60)
    assert len(folders) == 8 and set(folders) == set(packages(own_environment)) and len(set(folders)) == 1


# --- the model point tables ----------------------------------------------------------------


def tables_of(standin, stage: str, release: dict, enabled=(), hold=frozenset()) -> dict:
    return {table.name: table for table in oasislmf_adapter.OasislmfAdapter().model_point_tables(
        stage, release, list(enabled), None, standin.repositories, hold)}


def filled(table) -> list[dict[str, str]]:
    """The rows of a table without the columns that are empty in the row."""
    return [{column.name: value for column, value in zip(table.columns, row) if value} for row in table.rows]


def test_the_model_point_tables_of_a_stage(standin):
    """One table of the model points and one per input file, linked by the test folder and, where a row names
    them, the portfolio, the account and the location. A location and an account can have several rows."""
    tables = tables_of(standin, ISSUES, standin.release("N", "r0"))
    assert list(tables) == ["points", "location", "account", "ri_info", "ri_scope"]
    assert list(tables_of(standin, DIRECT, standin.release("N", "r0"))) == ["points", "location", "account"]
    assert [table.links for table in tables.values()] == [
        (), ("folder", "PortNumber", "AccNumber", "LocNumber"), ("folder", "PortNumber", "AccNumber"), ("folder",),
        ("folder",)]
    points = tables["points"]
    assert points.columns == tuple(TableColumn(name, kind) for name, kind in (
        ("model_point_id", "key"), ("folder", "key"), ("PortNumber", "key"), ("AccNumber", "key"), ("LocNumber", "key"),
        ("test_folder", "category"), ("loss_factor", "number")))
    with opened(standin, ISSUES, standin.release("N", "r0")) as session:
        assert [row[0] for row in points.rows] == session.model_point_ids()
    assert points.rows[1] == ("issues/721/1/A1/10/0.1", "issues/721", "1", "A1", "10", "issues/721", "0.1")
    for name, declared in zip(tables, (None, *oasislmf_stages.TABLES)):
        if declared:
            assert tables[name].columns == tuple(TableColumn(*column) for column in declared.columns)
    own = {name: [row for row in filled(table) if row.pop("folder") == "issues/721"] for name, table in tables.items()}
    assert own["location"] == [
        {"PortNumber": "1", "AccNumber": "A1", "LocNumber": "10", "CondNumber": "1", "BuildingTIV": "6000",
         "ContentsTIV": "0.50"},
        {"PortNumber": "1", "AccNumber": "A1", "LocNumber": "20", "CondNumber": "1", "BuildingTIV": "2000",
         "ContentsTIV": "0"},
        {"PortNumber": "1", "AccNumber": "A1", "LocNumber": "20", "CondNumber": "2", "BuildingTIV": "2000",
         "ContentsTIV": "0"},
        {"PortNumber": "2", "AccNumber": "A1", "LocNumber": "10", "CondNumber": "1", "BuildingTIV": "8000",
         "ContentsTIV": "7"},
        {"PortNumber": "1", "AccNumber": "A2", "LocNumber": "10", "CondNumber": "1", "BuildingTIV": "4000.0"}]
    assert [(row["PolNumber"], row["PolDed6All"], row.get("PolLimit6All")) for row in own["account"]] == [
        ("P1", "100", None), ("P2", "200", None), ("P1", "300", None), ("P1", "0", "0")]
    assert [(row["ReinsNumber"], row["InuringPriority"], row["CededPercent"]) for row in own["ri_info"]] == [
        ("1", "2", "0.5"), ("2", "1", "0.25")]
    assert own["ri_scope"] == [{"ReinsNumber": "1", "PortNumber": "1", "AccNumber": "A1", "RiskLevel": "ACC"},
                               {"ReinsNumber": "2", "RiskLevel": "SEL"}]


def files_of(**files: str | bytes) -> dict[str, dict[str, bytes]]:
    """The input files of the one folder of the stage DIRECT; a file that is not named has its key alone."""
    given = {"location": "PortNumber,AccNumber,LocNumber\n1,1,1\n", "account": "PortNumber,AccNumber\n1,1\n"} | files
    return {FOLDER: {f"{name}.csv": text if isinstance(text, bytes) else text.encode("utf-8")
                     for name, text in given.items()}}


def test_a_file_is_read_as_the_core_reads_it():
    """The first column of a name the header names twice; an optional byte order mark; quoted fields; no row
    for a line without any value; a column the file does not have and a field a row lacks are empty; the
    labels of the tests and a column without a name are not given."""
    points, location, account = oasislmf_adapter.model_point_tables(STAGES[DIRECT], files_of(
        location=("\ufeffLocName,PortNumber,AccNumber,LocNumber,PortNumber,BuildingTIV,FlexiLocTestCase,\r\n"
                  '"a, ""b""\nc",01,A 1, 7,2,100,label,x\r\n'
                  ",,,,,,,\r\n"
                  "\r\n"
                  "d,02,A 1,7\r\n"),
        account="AccNumber,PortNumber,PolNumber,PolDed6All\nA 1,01,P 1, 5\nA 1,01,P 2,.5 "))
    assert [row[1:5] for row in points.rows] == [(FOLDER, "01", "A 1", " 7")] * 2 + [(FOLDER, "02", "A 1", "7")] * 2
    assert points.rows[0][0] == f"{FOLDER}/01/A 1/ 7/1.0"
    assert filled(location) == [
        {"folder": FOLDER, "PortNumber": "01", "AccNumber": "A 1", "LocNumber": " 7", "LocName": 'a, "b"\nc',
         "BuildingTIV": "100"},
        {"folder": FOLDER, "PortNumber": "02", "AccNumber": "A 1", "LocNumber": "7", "LocName": "d"}]
    assert filled(account) == [
        {"folder": FOLDER, "PortNumber": "01", "AccNumber": "A 1", "PolNumber": "P 1", "PolDed6All": "5"},
        {"folder": FOLDER, "PortNumber": "01", "AccNumber": "A 1", "PolNumber": "P 2", "PolDed6All": "0.5"}]
    given = {column.name for table in (location, account) for column in table.columns}
    assert not given & {name for table in oasislmf_stages.TABLES for name in table.left_out}


@pytest.mark.parametrize("text, spelled", [
    ("0 ", "0"), (" 12.50 ", "12.50"), (".50", "0.50"), ("-.5", "-0.5"), (" .5", "0.5"), ("", ""),
    # Nothing else is rewritten, whatever DeltaRecon says to it.
    ("5.", "5."), ("+.5", "+.5"), ("1,000", "1,000"), ("1e3", "1e3"), ("007", "007"), ("5%", "5%"), (".", "."),
    ("  ", "  "), (".n/a", ".n/a"), (" 1,000 ", " 1,000 "),
])
def test_a_number_is_spelled_as_deltarecon_reads_it(text, spelled):
    """In a number column blanks around a number are dropped and a zero is put before its point; a text that is no
    number stays as it is, and so does every text of a category and a key."""
    _, location, _ = oasislmf_adapter.model_point_tables(STAGES[DIRECT], files_of(
        location=f'PortNumber,AccNumber,LocNumber,LocName,BuildingTIV\n1,1,1,"{text}","{text}"\n'))
    row = dict(zip((column.name for column in location.columns), location.rows[0]))
    assert (row["LocName"], row["BuildingTIV"]) == (text, spelled)


@pytest.mark.parametrize("files, message", [
    ({"location": "PortNumber,AccNumber\n1,1\n"}, "location.csv of the test folder issues/710 lacks the column LocNumber"),
    ({"location": ""}, "location.csv of the test folder issues/710 lacks the column PortNumber"),
    ({"location": b"PortNumber,AccNumber,LocNumber\n1,1,\xff\n"}, "location.csv of the test folder issues/710 is not UTF-8"),
    ({"account": b"PortNumber,AccNumber\n1,\xff\n"}, "account.csv of the test folder issues/710 is not UTF-8"),
    ({"loss_factors": "factor\n0.5\n"}, "loss_factors.csv of the test folder issues/710 lacks the column loss_factor"),
])
def test_a_file_that_cannot_be_read_is_named(files, message):
    with pytest.raises(RuntimeError) as raised:
        oasislmf_adapter.model_point_tables(STAGES[DIRECT], files_of(**files))
    assert str(raised.value).startswith(message)


def test_the_tables_are_those_of_the_state(standin):
    """With revisions they are held or move, and an element of an input file is laid over them, as in a run;
    what a run cannot restore has no tables."""
    def insured(tables: dict) -> str:
        return filled(tables["location"])[0]["BuildingTIV"]

    release, enabled = standin.release("N", "r0"), enabled_changes(standin, "r1", "r2")
    assert insured(tables_of(standin, DIRECT, release)) == "12000"
    assert insured(tables_of(standin, DIRECT, release, enabled, HELD)) == "12000"
    assert insured(tables_of(standin, DIRECT, release, enabled)) == "12500"
    raised = element(split_up(standin, DIRECT, "parts"), LOCATION)
    assert insured(tables_of(standin, DIRECT, release, [raised])) == "12500"
    with pytest.raises(RuntimeError, match="lacks input files of 1 of the 1 test folders"):
        tables_of(standin, DIRECT, release, enabled_changes(standin, "r3"))
    with pytest.raises(RuntimeError, match="the enabled elements leave the state without input files"):
        tables_of(standin, DIRECT, release, split_up(standin, DIRECT, "deleted"))


def test_the_tables_need_no_environment(standin, tmp_path, monkeypatch, scratch):
    """No environment is read, no worker is started and nothing is written, also for an identity of another
    ``engine_version``."""
    release = standin.release("N", "r0")
    before = tables_of(standin, DIRECT, release)
    release["references"][2]["value"] = "oasislmf-adapter 0, Python 2.7"
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
    monkeypatch.setattr(oasislmf_adapter, "Worker", lambda *_: pytest.fail("a worker is started"))
    assert tables_of(standin, DIRECT, release) == before and list(scratch.iterdir()) == []


def test_model_points_and_breakdown_through_deltarecon(standin, deltarecon, tmp_path):
    """The tables pass the checks of DeltaRecon with the spelling of the numbers, and a deviation is broken
    down by the attributes of its location, its account and its contracts."""
    record = recorded(deltarecon, tmp_path / "run", ISSUES, standin.revisions["r0"])
    assert deltarecon("regression", record, "--revision", standin.revisions["r1"], "--output", tmp_path / "next") == 1
    for call in ("first", "second"):
        assert deltarecon("model-points", record, "--output", tmp_path / call) == 0
        assert deltarecon("breakdown", tmp_path / "next" / "compare.run-record.json", "--output",
                          tmp_path / f"{call}.json") == 0
    names = ["account.csv", "location.csv", "model-points.json", "points.csv", "response.json", "ri_info.csv",
             "ri_scope.csv"]
    assert sorted(path.name for path in (tmp_path / "first").iterdir()) == names
    assert all((tmp_path / "first" / name).read_bytes() == (tmp_path / "second" / name).read_bytes() for name in names)
    assert (tmp_path / "first.json").read_bytes() == (tmp_path / "second.json").read_bytes()
    document, result = stored(tmp_path / "first" / "model-points.json"), stored(tmp_path / "first.json")
    assert "left_out" not in document
    assert [(table["name"], table["links"]) for table in document["tables"]] == [
        (table.name, list(table.links)) for table in tables_of(standin, ISSUES, standin.release("N", "r0")).values()]
    assert result["compared"] == 48 and [(group["quantities"], group["deviating"]) for group in result["groups"]] == [
        (["loss_il", "loss_ri"], 36)]  # three of four locations; the policy of the fourth pays nothing
    assert result["differing"] == []


# --- the classes of paths and revisions ----------------------------------------------------


@pytest.mark.parametrize("path, expected", [
    ("oasislmf/__init__.py", "code"), ("oasislmf/pytools/fm/compute.py", "code"),
    ("oasislmf/_data/defaults/profile.json", "code"), ("oasislmf/_data/rules.csv", "code"),
    ("oasislmf/_data/a.yaml", None), ("oasislmf/README.md", None), ("oasislmf", None), ("setup.py", None),
    ("tests/test_a.py", None), ("other/oasislmf/a.py", None), ("requirements.in", None),
    ("validation/a/location.csv", "data"), ("validation/a/b/account.csv", "data"), ("validation/a/ri_info.csv", "data"),
    ("validation/a/ri_scope.csv", "data"), ("validation/a/loss_factors.csv", "data"),
    ("validation/a/expected/location.csv", None), ("validation/a/runs/b/location.csv", None),
    ("validation/a/ri_scope_old.csv", None), ("validation/a/keys.csv", None), ("validation/run.py", None),
    ("a/validation/b/location.csv", None),
])
def test_the_class_of_a_path(path, expected):
    assert oasislmf_adapter.path_class(path) == expected


def test_the_classes_of_the_revisions(standin, deltarecon, tmp_path):
    """The rule table in the package is code; a text, an expected result and the output of a run have no
    class. Of a stage only the revisions count that change a file it uses."""
    older = recorded(deltarecon, tmp_path / "first", DIRECT, standin.revisions["r0"])
    deltarecon("regression", older, "--revision", standin.revisions["r5"], "--output", tmp_path / "last")
    assert deltarecon("derive", older, tmp_path / "last" / "run" / "run-record.json", "--output",
                      tmp_path / "changes.json") == 0
    manifest = stored(tmp_path / "changes.json")
    assert manifest["history"]["determines"] == ["code_state", "input_data"]
    assert [(change["id"], change["class"]) for change in manifest["changes"]] == [
        (standin.revisions[name], classes) for name, classes in (
            ("r1", ["code"]), ("r2", ["data"]), ("r3", ["data"]), ("r4", ["code"]), ("r5", []))]
    adapter = oasislmf_adapter.OasislmfAdapter()
    ends = standin.release("N", "r0"), standin.release("N", "r5")
    for stage, names in ((DIRECT, "r1 r2 r3 r4"), (CONDITIONS, "r1 r2 r3 r4"), (ISSUES, "r1 r4")):
        assert adapter.stage_classes(stage, *ends, standin.repositories) == {
            standin.revisions[name]: frozenset({"data"} if name in ("r2", "r3") else {"code"}) for name in names.split()}


# --- the stage lists and the texts ---------------------------------------------------------


def test_the_declarations_of_the_adapter(standin):
    adapter = oasislmf_adapter.OasislmfAdapter
    assert adapter.realisations == frozenset({"revision", "revision_element"})
    assert adapter.determines == frozenset({"code_state", "input_data"})
    assert adapter.holdable == {"input_data": frozenset({"data"})}
    assert list(adapter.stages) == list(STAGES) and len(STAGES) == 9
    for stage, declaration in adapter.stages.items():
        assert re.fullmatch(r"oasislmf_[a-z0-9_]+", stage)
        assert (declaration.domain_reference.id, declaration.domain_reference.version) == (
            f"deltarecon-agent/{stage}", "1")
        assert declaration.quantities == STAGES[stage].names
    assert not hasattr(oasislmf_adapter.OasislmfSession, "project_target")
    assert adapter(4).repositories_folder("elsewhere") == Path("elsewhere")
    assert adapter().repositories_folder(None) == oasislmf_adapter.REPOSITORIES
    # A revision is named as Git reads it, and the input data can be that of another commit.
    for name in ("main", standin.revisions["r5"][:12], "main~0"):
        assert adapter(1).describe(DIRECT, "N", name, {}, standin.repositories, standin.revisions["r0"]) == \
            standin.release("N", "r5", "r0")


def test_the_stage_lists_agree_with_themselves():
    """235 folders in nine stages, none twice, and none that fails or repeats another one; a column stands
    in one place, and none that is given holds a label of the tests."""
    folders = [folder for stage in STAGES.values() for folder in stage.folders]
    assert len(folders) == len(set(folders)) == 235
    assert len(oasislmf_stages.FAILING) == 10 and len(oasislmf_stages.COPIES) == 12
    assert not set(folders) & {*oasislmf_stages.FAILING, *oasislmf_stages.COPIES}
    assert set(oasislmf_stages.COPIES.values()) <= {*folders, *oasislmf_stages.FAILING}
    assert [stage.id for stage in STAGES.values()] == list(STAGES)
    assert [len(stage.folders) for stage in STAGES.values()] == [23, 5, 6, 6, 1, 156, 1, 15, 22]
    assert [stage.id for stage in STAGES.values() if not stage.reinsurance] == [
        "oasislmf_insurance", "oasislmf_insurance_conditions", "oasislmf_insurance_step", "oasislmf_issues_direct",
        "oasislmf_reinsurance1_direct"]
    assert [f"{table.name}.csv" for table in oasislmf_stages.TABLES] + ["loss_factors.csv"] == list(
        oasislmf_stages.INPUT_FILES)
    for table in oasislmf_stages.TABLES:
        names = [name for name, _ in table.columns]
        assert len(names) == len(set(names)) and not set(names) & set(table.left_out)
        assert not [name for name in names if name.startswith("Flexi")]
        assert all(name.startswith("Flexi") or not name for name in table.left_out)
    assert sum(len(table.columns) - 1 for table in oasislmf_stages.TABLES) == 129
    assert sum(len(table.left_out) for table in oasislmf_stages.TABLES) == 11


def domain_text() -> tuple[str, dict[str, str]]:
    """What ``DOMAIN.md`` says of all stages, and the section of each stage."""
    head, *parts = re.split(r"^### `deltarecon-agent/(\w+)`, version 1$", (CORE / "DOMAIN.md").read_text("utf-8"),
                            flags=re.MULTILINE)
    return head, dict(zip(parts[::2], parts[1::2]))


def names_in(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def listed_folders(section: str) -> list[str]:
    """The test folders the section of a stage names. Those behind "below `<parent>/`" lie below it."""
    listed = re.search(r"^The test folders? (?:is|are)\b.*?(?=\n\n|\Z)", section, flags=re.MULTILINE | re.DOTALL).group()
    alone, _, below = listed.partition("below `")
    parent, _, names = below.partition("/`")
    return [*names_in(alone), *(f"{parent}/{name}" for name in names_in(names))]


def test_the_domain_text_holds_what_the_stage_lists_hold():
    """``DOMAIN.md`` names every stage with its test folders and its quantities in export order; and the
    folders that belong to no stage, the unit, the loss factors, the time basis and the input files."""
    head, sections = domain_text()
    assert list(sections) == list(STAGES)
    for stage, section in sections.items():
        declared, line = STAGES[stage], " ".join(section.split())
        assert f"Folders: {len(declared.folders)}." in line, stage
        assert names_in(re.search(r"Quantities: ([^.]+)\.", line).group(1)) == list(declared.names), stage
        if stage != "oasislmf_reinsurance1":
            assert listed_folders(section) == list(declared.folders), stage
    # Its 154 units are counted by the letters their names begin with, not listed.
    units = [folder for folder in STAGES["oasislmf_reinsurance1"].folders if folder.startswith("reinsurance1/units/")]
    kinds = re.findall(r"^\| `(\w+)…` \| (\d+) \|", sections["oasislmf_reinsurance1"], flags=re.MULTILINE)
    assert {kind: int(number) for kind, number in kinds} == Counter(folder.rpartition("/")[2][:2] for folder in units)
    assert set(STAGES["oasislmf_reinsurance1"].folders) - set(units) == {"reinsurance1", "reinsurance1/issue"}
    assert f"`reinsurance1`, `reinsurance1/issue` and {len(units)} folders" in sections["oasislmf_reinsurance1"]

    assert dict(re.findall(r"^\| `([^`]+)` \| ([^|`]+) \|$", head, flags=re.MULTILINE)) == oasislmf_stages.FAILING
    first, *_, last = oasislmf_stages.COPIES.items()
    assert f"`{first[0]}` to `{last[0]}` those of `{first[1]}` to `{last[1]}`" in " ".join(head.split())
    assert re.findall(r"^\| (\d) \| `(\w+)` \|", head, flags=re.MULTILINE) == [
        (str(number), name) for number, name in enumerate(oasislmf_stages.QUANTITIES, 1)]
    assert f"Every quantity has the unit `{oasislmf_stages.UNIT}`" in head
    assert f"| `{oasislmf_stages.TIME_BASIS}` | One event. | None. The event has no date. | Always " \
           f"{oasislmf_stages.PERIOD}. |" in head
    assert "computed at {}, a total loss, and at {}.".format(*oasislmf_stages.LOSS_FACTORS) in " ".join(head.split())
    seen = re.search(r"A call sees the five input files (.+?) of its folder", " ".join(head.split())).group(1)
    assert names_in(seen) == list(oasislmf_stages.INPUT_FILES)


def test_the_domain_text_holds_the_columns_of_the_tables():
    """``DOMAIN.md`` names the kind of every column of the model point tables, and the columns that are left
    out because they hold labels of the tests and expected losses."""
    head, _ = domain_text()
    section = head.split("\n## Model point tables\n", 1)[1].split("\n## ", 1)[0]
    declared = {(table.name, kind): [name for name, of_kind in table.columns if of_kind == kind]
                for table in oasislmf_stages.TABLES for kind in ("key", "category", "number")}
    points = oasislmf_adapter.model_point_tables(oasislmf_stages.Stage("empty", (), reinsurance=False), {})[0]
    declared |= {("points", kind): [column.name for column in points.columns if column.kind == kind]
                 for kind in ("key", "category", "number")}
    rows = re.findall(r"^\| `(\w+)` \| `(key|category|number)` \| (.+) \|$", section, flags=re.MULTILINE)
    assert len(rows) == len(declared) == 15
    assert {(table, kind): names_in(names) for table, kind, names in rows} == declared
    left_out = re.findall(r"^\| `(\w+)` \| (`Flexi.+) \|$", section, flags=re.MULTILINE)
    assert {table: names_in(names) + [""] * ("a column without a name" in names) for table, names in left_out} == {
        table.name: list(table.left_out) for table in oasislmf_stages.TABLES if table.left_out}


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
    """The adapter imports the protocol module and the worker count of DeltaRecon, the stage lists, the shared
    module ``git_core`` and the standard library; the fetch script and the build script the standard library
    and the shared module that does their work; the stage lists and the three scripts of the worker the
    standard library alone. The worker names the core and numba only when it runs. None imports the agent."""
    assert {path.name: imported_modules(path) for path in CORE.glob("*.py")} == {
        "oasislmf_adapter.py": {"degelmann.deltarecon.protocol", "degelmann.deltarecon.workers", "git_core",
                                "oasislmf_stages"},
        "oasislmf_stages.py": set(), "fetch.py": {"clone_fetch"}, "build_environment.py": {"environment_build"},
        "oasislmf_worker.py": set(), "oasislmf_fmpy.py": set(), "oasislmf_tee.py": set()}
