"""The GETTSIM adapter on the stand-in history of ``conftest.py``.

The behaviours of the adapter, each with the tests that hold it:

- a run at the first state: ``test_every_stage_runs_at_the_first_state``
- renamed names: ``test_a_later_state_runs_on_the_inputs_of_the_first_state``,
  ``test_a_later_state_runs_on_its_own_tables``, ``test_without_the_renames_a_later_state_fails``
- held inputs: ``test_a_walk_holds_the_inputs_while_code_and_parameters_move``,
  ``test_the_table_is_held_or_moves_with_the_revisions``; the revisions that change what a stage
  uses: ``test_the_classes_a_revision_changes_for_a_stage``,
  ``test_the_classes_of_a_stage_are_those_of_its_files``,
  ``test_the_classes_of_a_stage_refuse_what_the_history_refuses``
- the search within a revision: ``test_an_isolation_finds_the_elements_that_move_a_value``,
  ``test_an_isolation_leaves_out_a_rename_that_runs_only_as_a_whole``
- a subset: ``test_a_subset_run_returns_the_values_of_the_full_run``
- a foreign or unknown revision: ``test_a_revision_of_another_source_is_rejected``,
  ``test_an_unknown_revision_is_rejected``, ``test_an_enabled_revision_the_clone_lacks_does_not_apply``
- a cut-off history: ``test_a_shallow_clone_has_no_history``
- an option of the adapter: ``test_an_engine_option_is_a_usage_error``
- another environment: ``test_another_environment_ends_the_run_with_an_error``
- an environment named by a relative path: ``test_a_relative_environment_folder_runs``
- a failing group or value: ``test_a_group_that_raises_fails_its_model_points``,
  ``test_a_policy_environment_that_raises_fails_its_model_points``,
  ``test_a_value_that_is_not_finite_fails_its_model_point``,
  ``test_the_message_of_an_exception_stands_on_one_line``
- the Python of the worker: ``test_the_worker_is_written_for_python_3_8``
- prepared inputs: ``test_every_stage_runs_at_the_first_state`` computes its expectation
  from the preparation written out in ``conftest.PREPARATION``;
  ``test_the_preparation_of_the_first_state_is_declared`` holds the stage lists against it.
- the files of a revision: ``test_the_files_of_a_revision_are_those_the_stage_uses``,
  ``test_paths_the_stage_does_not_use_are_left_out``,
  ``test_a_revision_without_a_state_before_it_is_an_unknown_reference``,
  ``test_a_shallow_clone_has_no_files_of_a_revision``,
  ``test_a_revision_whose_content_the_clone_lacks_is_refused``
- a subset of the elements of a revision:
  ``test_the_empty_set_gives_the_state_before_and_the_full_set_the_state_after``,
  ``test_part_of_a_revision_gives_its_own_effect_alone``, ``test_an_added_and_a_deleted_module``,
  ``test_a_subset_run_is_replayed_exactly``; its table:
  ``test_a_table_element_applies_to_the_table_the_worker_reads``,
  ``test_a_table_element_on_another_table_is_refused``,
  ``test_a_table_file_only_deleted_or_only_added``; its names:
  ``test_a_full_rename_runs_under_the_new_names``,
  ``test_half_a_rename_passes_the_name_of_the_base_release``,
  ``test_code_and_table_may_use_different_names``; a set that does not apply:
  ``test_a_mixed_or_faulty_set_of_elements_is_refused``
- the elements of several revisions: ``test_any_selection_over_several_revisions_gives_its_own_state``,
  ``test_all_elements_between_two_states_give_the_newer_one``,
  ``test_an_element_without_the_earlier_one_it_was_made_on_is_refused``
- the order of the refusals of ``open``: ``test_open_refuses_in_a_fixed_order``
- the model point tables: of a whole state ``test_the_model_point_table_of_a_whole_state``; of a
  revision state ``test_the_table_of_a_revision_state_is_held_or_moves``; of a subset state
  ``test_the_table_of_a_subset_state_has_the_elements_applied``; renamed names
  ``test_a_renamed_column_or_table_file_keeps_the_names_of_the_first_state``,
  ``test_a_breakdown_compares_a_renamed_column_across_the_two_sides``; the identity and the
  environment ``test_the_operation_reads_a_release_of_another_engine_version``,
  ``test_the_operation_reads_no_environment_and_starts_no_worker``; refusals
  ``test_the_operation_refuses_what_open_refuses``, ``test_a_table_the_operation_cannot_give_raises``,
  ``test_a_table_without_a_read_column_or_not_in_utf8_is_refused``; lines, rows and values
  ``test_the_table_is_read_as_the_worker_reads_it``,
  ``test_a_row_without_a_whole_person_or_year_has_no_id``; the kinds ``test_the_kinds_of_the_columns``,
  ``test_the_domain_text_holds_the_kinds_of_the_columns``; through DeltaRecon
  ``test_model_points_and_breakdown_through_deltarecon``,
  ``test_a_table_the_operation_cannot_give_ends_the_command``,
  ``test_the_rows_of_a_repeated_model_point_are_left_out``,
  ``test_a_row_without_an_id_is_left_out_unless_the_run_holds_its_point``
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
from dataclasses import replace
from pathlib import Path

import pytest

import gettsim_adapter
import gettsim_stages
import gettsim_worker
from degelmann.deltarecon.compare import compare_request_document
from degelmann.deltarecon.documents import CHANGES_SCHEMA, artifact_reference, document_bytes, schema_errors
from degelmann.deltarecon.elements import split
from degelmann.deltarecon.protocol import ModelPointFailure, Rejection, TableColumn, UsageError

CORE = Path(gettsim_adapter.__file__).resolve().parent
STAGES = list(gettsim_stages.STAGES)
CHILD_BENEFIT, RENT, FAVORABILITY, HOUSING = ("gettsim_kindergeld", "gettsim_alg2", "gettsim_favorability_check",
                                              "gettsim_wg")


def stored(path: Path) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


def export(path: Path) -> tuple[list[str], dict[str, list[float]], dict[str, int]]:
    """The quantity names, the values by model point, and the period by model point of an export."""
    with open(path, newline="", encoding="utf-8") as stream:
        header, *rows = list(csv.reader(stream))
    assert header[:2] == ["model_point_id", "period"]
    values = {row[0]: [float(value) for value in row[2:]] for row in rows}
    return header[2:], values, {row[0]: int(row[1]) for row in rows}


def recorded(deltarecon, folder: Path, stage: str, revision: str, *options) -> Path:
    """Request and run ``revision`` in ``folder``; the path of the run record."""
    request = folder / "request.json"
    assert deltarecon("request", "--revision", revision, "--stage", stage, "--label", "N", "--run-id",
                      f"run-{folder.name}", "--output", request, *options) == 0
    deltarecon("run", request)
    return folder / "run-record.json"


def git(clone: Path, *arguments: str) -> str:
    """The output of a Git command in ``clone``, a copy a test made, with a fixed author."""
    return subprocess.run(["git", "-C", str(clone), "-c", "user.name=Test", "-c", "user.email=test@example.org",
                           *arguments], check=True, capture_output=True, text=True).stdout.strip()


def copied(standin, tmp_path: Path) -> Path:
    """A copy of the clone of the stand-in, for a test that adds a commit to it."""
    clone = tmp_path / "copy" / "gettsim"
    shutil.copytree(standin.clone, clone)
    return clone


@pytest.fixture
def scratch(monkeypatch, tmp_path) -> Path:
    """The temporary folder of the process, empty: a state that is restored shows there."""
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


# --- a run at the first state --------------------------------------------------------------


@pytest.mark.parametrize("stage", STAGES)
def test_every_stage_runs_at_the_first_state(standin, deltarecon, tmp_path, scratch, stage):
    record = recorded(deltarecon, tmp_path / "first", stage, standin.revisions["r0"])
    response = stored(tmp_path / "first" / "response.json")
    declared = gettsim_stages.STAGES[stage]
    assert response["outcome"] == "succeeded"
    assert response["domain_reference"] == {"id": f"deltarecon-agent/{stage}", "version": "1"}
    assert response["time_basis"] == {"id": "calendar_year"}
    assert response["quantities"] == [{"name": name, "unit": gettsim_stages.UNITS[name]}
                                      for name in declared.targets]
    assert response["release"] == standin.release("N", "r0")
    names, values, periods = export(tmp_path / "first" / "results.csv")
    assert names == list(declared.targets)
    assert values == standin.expected(stage, "r0")
    # One row per model point: the id names the table, the person and the year, and the one
    # period is that year.
    assert sorted(periods) == sorted(f"{declared.table}/{person}/{year}" for person, year in
                                     ((1, 2010), (2, 2010), (3, 2010), (4, 2010), (5, 2011), (6, 2011)))
    assert all(model_point.rsplit("/", 1)[1] == str(period) for model_point, period in periods.items())
    assert response["model_points"] == [{"model_point_id": model_point, "first_period": period, "last_period": period}
                                        for model_point, period in sorted(periods.items())]
    assert stored(record)["outcome"] == "succeeded"
    assert list(scratch.iterdir()) == []  # the restored state is gone


def test_the_preparation_of_the_first_state_is_declared():
    """The steps a test module of the first state takes before the call, per stage."""
    sums = gettsim_stages.GroupSum
    stages = {stage.table: stage for stage in gettsim_stages.STAGES.values()}
    assert len(stages) == 16 and list(gettsim_stages.STAGES) == [f"gettsim_{table}" for table in stages]
    assert stages["eltg"].derived == (sums("soli_st_tu", of="soli_st_m", by="tu_id", times=12),
                                      sums("eink_st_tu", of="eink_st_m", by="tu_id", times=12))
    assert stages["tax_sched"].derived == (
        sums("zu_verst_eink_kein_kinderfreib_tu", of="zu_verst_eink_kein_kinderfreib", by="tu_id"),
        sums("zu_verst_eink_kinderfreib_tu", of="zu_verst_eink_kinderfreib", by="tu_id"))
    assert stages["wg"].replaced == (sums("eink_st_tu", of="eink_st_m", by="tu_id"),)
    assert stages["pensions"].date == "{year}-07-01"
    assert (stages["uhv"].date, stages["uhv"].month) == ("{year}-{month}", "monat")
    assert stages["tax_transfer"].calls == "all_targets"
    for table, stage in stages.items():
        assert stage.derived == () or table in ("eltg", "tax_sched")
        assert stage.replaced == () or table == "wg"
        assert stage.date is None or table in ("pensions", "uhv")
        assert stage.month is None or table == "uhv"
        assert stage.calls == "per_target" or table == "tax_transfer"
        # A derived column is passed as an overriding column, and no name is listed twice.
        assert {derived.name for derived in stage.derived} <= set(stage.overriding)
        assert set(stage.overriding) <= set(stage.inputs) | {derived.name for derived in stage.derived}
        for names in (stage.inputs, stage.targets, stage.overriding):
            assert len(set(names)) == len(names)
    assert sum(len(stage.targets) for stage in stages.values()) == 63
    assert sorted(gettsim_stages.UNITS) == sorted({name for stage in stages.values() for name in stage.targets})


def test_a_run_is_replayed_and_repeats_its_export(standin, deltarecon, tmp_path):
    record = recorded(deltarecon, tmp_path / "first", HOUSING, standin.revisions["r0"])
    assert deltarecon("replay", record) == 0
    replay = stored(tmp_path / "first" / "replay-record.json")
    assert replay["outcome"] == "reproduced_exactly"
    run = tmp_path / "first"
    assert (run / "results.csv").read_bytes() == (run / "replay" / "results.csv").read_bytes()


def test_the_parameter_inventory_lists_every_leaf(standin, deltarecon, tmp_path):
    """Every leaf of the YAML file as a scalar named by file and key path; a date in ISO form, a
    leaf without a value as ``null``, a number that is not finite and an empty mapping as text."""
    record = stored(recorded(deltarecon, tmp_path / "first", CHILD_BENEFIT, standin.revisions["side"]))
    assert record["parameters"] == [
        {"name": "standin.yaml/comment", "type": "scalar", "value": "The rate follows the law."},
        {"name": "standin.yaml/empty", "type": "scalar", "value": "{}"},
        {"name": "standin.yaml/factor_note", "type": "scalar", "value": "The factor stands in the code."},
        {"name": "standin.yaml/limits/0", "type": "scalar", "value": 1},
        {"name": "standin.yaml/limits/1", "type": "scalar", "value": "inf"},
        {"name": "standin.yaml/rate/2000-01-01/note", "type": "scalar", "value": "null"},
        {"name": "standin.yaml/rate/2000-01-01/scalar", "type": "scalar", "value": 3},
    ]


def test_the_worker_reads_the_input_columns_alone(standin, tmp_path):
    """Of a table the worker reads the input columns and the columns that name a row, the first
    column of a name the header holds twice, and no column of expected values."""
    declared = gettsim_stages.STAGES[CHILD_BENEFIT]
    path = tmp_path / declared.file
    path.write_text(standin.table(CHILD_BENEFIT, "r0"), "utf-8")
    with open(path, newline="", encoding="utf-8") as stream:
        header = next(csv.reader(stream))
    assert header.count("hh_id") == 2 and "kindergeld_m_tu_basis" in header and "" in header
    table, groups = gettsim_worker.read_table(str(path), {
        "inputs": [[name, name] for name in declared.inputs], "person": "p_id", "year": "jahr", "month": None})
    assert sorted(table.columns) == sorted([*declared.inputs, "jahr"])
    assert table["hh_id"].tolist() == [1, 1, 1, 2, 3, 3]  # the first column of that name, not the second
    assert groups == [((2010,), [0, 1, 2, 3]), ((2011,), [4, 5])]
    with pytest.raises(ValueError, match="lacks the column alter_des_kindes"):
        gettsim_worker.read_table(str(path), {"inputs": [["alter_des_kindes", "alter"]], "person": "p_id",
                                              "year": "jahr", "month": None})


def test_the_worker_converts_values_strictly():
    assert gettsim_worker.number(True) == (1.0, None) and gettsim_worker.number(7) == (7.0, None)
    assert gettsim_worker.number(float("inf")) == (None, "is not a finite number: inf")
    assert gettsim_worker.number("7") == (None, "is no number: '7'")
    assert gettsim_worker.number(None) == (None, "is no number: None")
    assert gettsim_worker.whole(2019.0, "year") == 2019 and gettsim_worker.whole(2019, "year") == 2019
    for value in (2019.5, float("nan"), float("inf"), float("-inf"), "2019", True, None):
        with pytest.raises(ValueError, match="no whole number"):
            gettsim_worker.whole(value, "year")


def test_the_message_of_an_exception_stands_on_one_line():
    """A failure names the kind of the exception and its whole message: line breaks and runs of
    blanks as one blank, a long message cut at the limit, and the kind alone without a message."""
    one_line, limit = gettsim_worker.one_line, gettsim_worker.MESSAGE_LIMIT
    assert limit == 500  # the text of the worker names this number
    assert one_line(ValueError("These columns are missing.\n[\n    'a',\n    'b',\n]\n")) == \
        "ValueError: These columns are missing. [ 'a', 'b', ]"
    assert one_line(KeyError("a")) == "KeyError: 'a'"
    assert one_line(RuntimeError()) == "RuntimeError" and one_line(RuntimeError(" \n\t ")) == "RuntimeError"
    assert one_line(ValueError("x" * limit)) == "ValueError: " + "x" * limit
    assert one_line(ValueError("x" * limit + "y")) == "ValueError: " + "x" * limit + " ..."


def test_the_worker_is_written_for_python_3_8():
    """The pinned environment runs the worker on Python 3.8, the default tests on a newer one.
    The text of the worker parses as Python 3.8. That holds its syntax alone: a name that the
    standard library of Python 3.8 lacks shows only in a run marked ``real_core``."""
    ast.parse((CORE / "gettsim_worker.py").read_text("utf-8"), feature_version=(3, 8))
    with pytest.raises(SyntaxError):  # the same call refuses a statement that Python 3.8 lacks
        ast.parse("match value:\n    case 1:\n        pass\n", feature_version=(3, 8))


# --- renamed names -------------------------------------------------------------------------


@pytest.mark.parametrize("stage", [CHILD_BENEFIT, RENT, FAVORABILITY, HOUSING, "gettsim_tax_transfer"])
def test_a_later_state_runs_on_the_inputs_of_the_first_state(standin, deltarecon, tmp_path, stage):
    """The last state renames an input, an overriding column, a target, and a table. On the inputs
    of the first state it is passed its own names, and the export keeps those of the first state."""
    record = recorded(deltarecon, tmp_path / "first", stage, standin.revisions["r0"])
    assert deltarecon("regression", record, "--revision", standin.revisions["r8"], "--output",
                      tmp_path / "regression") == 1  # the rate and the factor have changed
    run = tmp_path / "regression" / "run"
    assert stored(run / "request.json")["release"] == standin.release("regression", "r8", "r0")
    assert stored(tmp_path / "regression" / "compare.result.json")["outcome"] == "compared"
    names, values, _ = export(run / "results.csv")
    assert names == list(gettsim_stages.STAGES[stage].targets)
    assert values == standin.expected(stage, "r8", "r0")
    assert values != standin.expected(stage, "r0")


@pytest.mark.parametrize("stage", [CHILD_BENEFIT, RENT, FAVORABILITY, HOUSING])
def test_a_later_state_runs_on_its_own_tables(standin, deltarecon, tmp_path, stage):
    """The table of a later state is read under its file name and its header of that state."""
    recorded(deltarecon, tmp_path / "last", stage, "main")
    assert stored(tmp_path / "last" / "request.json")["release"] == standin.release("N", "r8")
    names, values, _ = export(tmp_path / "last" / "results.csv")
    assert names == list(gettsim_stages.STAGES[stage].targets)
    assert values == standin.expected(stage, "r8")
    assert len(values) == (7 if stage == CHILD_BENEFIT else 6)  # r3 adds a person to one table


def test_without_the_renames_a_later_state_fails(standin, deltarecon, tmp_path, monkeypatch):
    """The translation is what lets a later state run on the inputs of the first: without it the
    core is passed a name it no longer knows."""
    record = recorded(deltarecon, tmp_path / "first", RENT, standin.revisions["r0"])
    monkeypatch.setattr(gettsim_stages, "COLUMN_RENAMES", ())
    assert deltarecon("regression", record, "--revision", standin.revisions["r8"], "--output",
                      tmp_path / "regression") == 1
    response = stored(tmp_path / "regression" / "run" / "response.json")
    assert response["outcome"] == "failed"
    assert {failure["message"] for failure in response["failed_model_points"]} == {
        f"The year {year}: arbeitsl_geld_2_brutto_eink_hh raised ValueError: the stand-in core knows no column "
        "kaltmiete_m_hh" for year in (2010, 2011)}


# --- held inputs ---------------------------------------------------------------------------


def test_a_walk_holds_the_inputs_while_code_and_parameters_move(standin, deltarecon, tmp_path):
    """Every state between the first state and the last one on the first state's inputs: the code
    and the parameters are those of the state's revision, the table stays that of the release."""
    stage, line = CHILD_BENEFIT, ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8"]
    older = recorded(deltarecon, tmp_path / "first", stage, standin.revisions["r0"])
    deltarecon("regression", older, "--revision", standin.revisions["r8"], "--output", tmp_path / "regression")
    newer = tmp_path / "regression" / "run" / "run-record.json"
    assert deltarecon("walk", older, newer, "--output", tmp_path / "walk") == 0
    result = stored(tmp_path / "walk" / "walk.result.json")
    assert result["ends"] == {"zero": {"state": 0, "outcome": "reproduced"}, "n": {"state": 8, "outcome": "reproduced"}}
    assert result["findings"] == [] and result["unattributed"] == []
    # The table is held, and the four revisions that touch tables are named as not shown. Two of them
    # change the child benefit table: r3 its rows, r5 the name of a column.
    assert result["held"] == [{"kind": "input_data", "classes": ["data"],
                               "not_shown": [standin.revisions[name] for name in ("r3", "r4", "r5", "r6")],
                               "not_shown_for_stage": [standin.revisions[name] for name in ("r3", "r5")]}]
    for state, name in enumerate(line):
        request = stored(tmp_path / "walk" / f"state-{state:02d}" / "request.json")
        assert request["release"] == standin.release("N", "r0")
        assert request["changes"]["enabled"] == [standin.revisions[revision] for revision in line[1:state + 1]]
        assert request["changes"].get("hold") == (["input_data"] if state else None)
        names, values, _ = export(tmp_path / "walk" / f"state-{state:02d}" / "results.csv")
        assert names == ["kindergeld_m_tu_basis"]
        assert values == standin.expected(stage, name, "r0"), name
    # Only the rate and the factor move a value: the renames are translated and the table is held.
    contributing = [step["revisions"] for step in result["steps"]
                    if any(contribution["contributes"] for contribution in step["contributions"])]
    assert contributing == [[standin.revisions["r1"]], [standin.revisions["r2"]]]
    manifest = stored(tmp_path / "walk" / "changes.json")
    assert manifest["history"]["source"] == "git"
    assert [(change["id"], change["class"]) for change in manifest["changes"]] == [
        (standin.revisions["r1"], ["parameter"]), (standin.revisions["r2"], ["code"]),
        (standin.revisions["r3"], ["data"]), (standin.revisions["r4"], ["data", "code"]),
        (standin.revisions["r5"], ["data", "code"]), (standin.revisions["r6"], ["data"]),
        (standin.revisions["r7"], []), (standin.revisions["r8"], ["parameter"])]


def enabled_changes(standin, *names: str) -> list[dict]:
    return [{"id": name, "realisation": {"type": "revision", "source": "git", "revision": standin.revisions[name]}}
            for name in names]


def session_values(session) -> dict[str, list[float]]:
    return {model_point: session.project(model_point)[0][1] for model_point in session.model_point_ids()}


def test_the_table_is_held_or_moves_with_the_revisions(standin):
    """With enabled revisions the state is that of the last one. The table is that of the release
    when ``input_data`` is held, and that of the last revision otherwise."""
    adapter = gettsim_adapter.GettsimAdapter()
    release, enabled = standin.release("N", "r0"), enabled_changes(standin, "r1", "r2", "r3")
    with adapter.open(CHILD_BENEFIT, release, enabled, None, standin.repositories, frozenset({"input_data"})) as held:
        assert session_values(held) == standin.expected(CHILD_BENEFIT, "r3", "r0")
        assert len(held.model_point_ids()) == 6
        assert held.project("kindergeld/5/2011")[0][0] == 2011
    with adapter.open(CHILD_BENEFIT, release, enabled, None, standin.repositories) as moved:
        assert session_values(moved) == standin.expected(CHILD_BENEFIT, "r3")
        assert len(moved.model_point_ids()) == 7
    assert standin.expected(CHILD_BENEFIT, "r3", "r0")["kindergeld/1/2010"] != \
        standin.expected(CHILD_BENEFIT, "r3")["kindergeld/1/2010"]


# --- a subset ------------------------------------------------------------------------------


def test_a_subset_run_returns_the_values_of_the_full_run(standin, deltarecon, tmp_path):
    """The whole table is computed for a subset too: a member of a household of two has the
    value it has in the full run, although the other member is not selected."""
    recorded(deltarecon, tmp_path / "full", RENT, standin.revisions["r0"])
    recorded(deltarecon, tmp_path / "subset", RENT, standin.revisions["r0"], "--subset", "alg2/5/2011", "alg2/2/2010")
    _, full, _ = export(tmp_path / "full" / "results.csv")
    _, subset, _ = export(tmp_path / "subset" / "results.csv")
    assert stored(tmp_path / "subset" / "response.json")["outcome"] == "succeeded"
    assert subset == {model_point: full[model_point] for model_point in ("alg2/2/2010", "alg2/5/2011")}
    # A model point the table does not hold is rejected, and nothing runs.
    recorded(deltarecon, tmp_path / "unknown", RENT, standin.revisions["r0"], "--subset", "alg2/9/2010")
    rejected = stored(tmp_path / "unknown" / "response.json")
    assert (rejected["outcome"], rejected["diagnostics"][0]["code"]) == ("rejected", "unknown_model_point")


# --- a foreign or unknown revision ---------------------------------------------------------


def test_a_revision_of_another_source_is_rejected(standin, deltarecon, tmp_path, scratch, capsys):
    folder = tmp_path / "foreign"
    folder.mkdir()
    ids = ["r1", "r2"]
    manifest = {
        "document": "change_manifest", "contract_version": "3.3", "stage": CHILD_BENEFIT,
        "manifest_id": "foreign", "base_release": "N",
        "history": {"source": "toy_folders", "from": "r0", "to": "r2",
                    "determines": ["code_state", "input_data", "parameter_set"], "remainder": []},
        "changes": [{"id": revision, "class": ["code"], "description": revision, "prerequisites": ids[:index],
                     "conflicts": [],
                     "realisation": {"type": "revision", "source": "toy_folders", "revision": revision}}
                    for index, revision in enumerate(ids)]}
    assert not schema_errors(manifest, CHANGES_SCHEMA)
    (folder / "changes.json").write_bytes(document_bytes(manifest))
    recorded(deltarecon, folder, CHILD_BENEFIT, standin.revisions["r0"], "--enable", *ids, "--manifest",
             folder / "changes.json")
    assert "unsupported_realisation" in capsys.readouterr().out
    response = stored(folder / "response.json")
    (diagnostic,) = response["diagnostics"]
    assert response["outcome"] == "rejected"
    assert (diagnostic["code"], diagnostic["change_ids"]) == ("unsupported_realisation", ids)
    assert not (folder / "results.csv").exists()
    assert list(scratch.iterdir()) == []  # nothing was restored


def test_an_unknown_revision_is_rejected(standin, deltarecon, tmp_path, scratch, capsys):
    unknown = "0123456789abcdef0123456789abcdef01234567"
    for name in (unknown, "no-such-branch", ""):
        output = tmp_path / "refused" / "request.json"
        assert deltarecon("request", "--revision", name, "--stage", CHILD_BENEFIT, "--label", "N", "--run-id", "x",
                          "--output", output) == 1
        assert capsys.readouterr().out.startswith("request: rejected\ndiagnostic: unknown_reference: ")
        assert not output.parent.exists()
    # A stored request that names a commit the clone does not hold is rejected by the run.
    request = tmp_path / "run" / "request.json"
    assert deltarecon("request", "--revision", standin.revisions["r0"], "--stage", CHILD_BENEFIT, "--label", "N",
                      "--run-id", "x", "--output", request) == 0
    request.write_text(request.read_text("utf-8").replace(standin.revisions["r0"], unknown), "utf-8")
    assert deltarecon("run", request) == 1
    response = stored(tmp_path / "run" / "response.json")
    assert (response["outcome"], response["diagnostics"][0]["code"]) == ("rejected", "unknown_reference")
    assert list(scratch.iterdir()) == []


def test_an_enabled_revision_the_clone_lacks_does_not_apply(standin, scratch):
    """Every enabled revision is checked, not only the last one."""
    adapter = gettsim_adapter.GettsimAdapter()
    enabled = enabled_changes(standin, "r1", "r2", "r3")
    enabled[1]["realisation"]["revision"] = "0123456789abcdef0123456789abcdef01234567"
    with pytest.raises(Rejection) as raised:
        with adapter.open(CHILD_BENEFIT, standin.release("N", "r0"), enabled, None, standin.repositories):
            pass
    assert (raised.value.code, raised.value.change_ids) == ("invalid_manifest", ["r2"])
    assert list(scratch.iterdir()) == []


def test_open_refuses_in_a_fixed_order(standin, tmp_path, monkeypatch, scratch):
    """``open`` refuses a revision of another source first, then a missing environment, then an
    identity it does not record, then a missing clone; each before anything is restored."""
    adapter = gettsim_adapter.GettsimAdapter()
    foreign = [{"id": "x", "realisation": {"type": "revision", "source": "toy_folders", "revision": "x"}}]
    unrecorded = standin.release("N", "r0")
    unrecorded["references"][3]["value"] = "gettsim-adapter 0, Python 2.7"
    nowhere = tmp_path / "nowhere"

    def refusal(release, enabled):
        with pytest.raises((Rejection, UsageError)) as raised:
            with adapter.open(CHILD_BENEFIT, release, enabled, None, nowhere):
                pass
        return raised.value

    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
    assert refusal(unrecorded, foreign).code == "unsupported_realisation"
    assert isinstance(refusal(unrecorded, []), UsageError)
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(standin.environment))
    rejection = refusal(unrecorded, [])
    assert rejection.code == "unknown_reference" and "names the engine_version" in rejection.message
    rejection = refusal(standin.release("N", "r0"), [])
    assert rejection.code == "unknown_reference" and "There is no clone" in rejection.message
    assert list(scratch.iterdir()) == []


@pytest.mark.parametrize("change, message", [
    (lambda release: release["references"].pop(), "exactly one reference of each kind"),
    (lambda release: release["references"].append({"kind": "tariff", "value": "x"}), "exactly one reference"),
    (lambda release: release["references"][3].update(value="gettsim-adapter 0, Python 2.7"),
     "names the engine_version"),
    (lambda release: release["references"][1].update(value=release["references"][1]["value"][:-40] + "0" * 40),
     "name more than one revision"),
    (lambda release: release["references"][2].update(value="git:https://example.org/other@" + "0" * 40),
     "knows no repository"),
    (lambda release: release["references"][2].update(value="main"), "of the form"),
    (lambda release: release["references"][0].update(artifact={"path": "a", "sha256": "0" * 64}), "names an artifact"),
], ids=["missing", "surplus", "engine_version", "two-states", "repository", "no-hash", "artifact"])
def test_a_release_identity_the_adapter_does_not_record_is_refused(standin, change, message):
    release = standin.release("N", "r0")
    change(release)
    with pytest.raises(Rejection) as raised:
        gettsim_adapter.GettsimAdapter().resolve(CHILD_BENEFIT, release, standin.repositories)
    assert raised.value.code == "unknown_reference" and message in raised.value.message


def test_a_state_without_the_clone_or_the_table_is_refused(standin, tmp_path, monkeypatch):
    adapter = gettsim_adapter.GettsimAdapter()
    with pytest.raises(Rejection) as raised:  # no clone in the folder
        adapter.resolve(CHILD_BENEFIT, standin.release("N", "r0"), tmp_path)
    assert raised.value.code == "unknown_reference" and "There is no clone" in raised.value.message
    # A commit that lacks the table under the name it has at that commit.
    monkeypatch.setattr(gettsim_stages, "TABLE_RENAMES",
                        (gettsim_stages.Rename(standin.revisions["r0"], "test_dfs_wg.csv", "absent.csv"),))
    with pytest.raises(Rejection) as raised:
        adapter.resolve(HOUSING, standin.release("N", "r0"), standin.repositories)
    assert raised.value.code == "unknown_reference" and "lacks the table" in raised.value.message


# --- a cut-off history ---------------------------------------------------------------------


def test_a_shallow_clone_has_no_history(standin, deltarecon, tmp_path, capsys):
    older = recorded(deltarecon, tmp_path / "older", CHILD_BENEFIT, standin.revisions["r7"])
    newer = recorded(deltarecon, tmp_path / "newer", CHILD_BENEFIT, standin.revisions["r8"])
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "--quiet", "--depth", "1", f"file://{standin.clone}", str(shallow / "gettsim")],
                   check=True, capture_output=True)
    adapter = gettsim_adapter.GettsimAdapter()
    with pytest.raises(UsageError, match="is cut off"):
        adapter.history(standin.release("N", "r7"), standin.release("N", "r8"), shallow)
    capsys.readouterr()
    assert deltarecon("derive", older, newer, "--output", tmp_path / "changes.json", repositories=shallow) == 2
    assert capsys.readouterr().err.startswith("error: the history of the clone")
    assert not (tmp_path / "changes.json").exists()


# --- an option of the adapter --------------------------------------------------------------


def test_an_engine_option_is_a_usage_error(deltarecon, tmp_path, monkeypatch, capsys):
    """The option is refused before anything is read: neither the clone nor the environment exists."""
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
    output = tmp_path / "refused" / "request.json"
    assert deltarecon("request", "--revision", "main", "--stage", CHILD_BENEFIT, "--label", "N", "--run-id", "x",
                      "--output", output, "--engine-option", "path=export", repositories=tmp_path / "nowhere") == 2
    assert capsys.readouterr().err.startswith("error: the GETTSIM adapter takes no --engine-option, not 'path'")
    assert not output.parent.exists()


# --- another environment -------------------------------------------------------------------


def test_another_environment_ends_the_run_with_an_error(standin, deltarecon, tmp_path, monkeypatch, scratch):
    """The descriptor names versions the interpreter does not have. The identity names them, the
    worker reports what it imports, and the run names both."""
    descriptor = stored(standin.environment / gettsim_adapter.DESCRIPTOR)
    actual = gettsim_adapter._versions(descriptor["python"], descriptor["modules"])
    descriptor["modules"]["pandas"] = "1.1.4"
    other = tmp_path / "environment"
    other.mkdir()
    (other / gettsim_adapter.DESCRIPTOR).write_text(json.dumps(descriptor), "utf-8")
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(other))
    named = gettsim_adapter._versions(descriptor["python"], descriptor["modules"])
    record = recorded(deltarecon, tmp_path / "run", CHILD_BENEFIT, standin.revisions["r0"])
    response = stored(tmp_path / "run" / "response.json")
    assert response["release"]["references"][3] == {
        "kind": "engine_version", "value": f"gettsim-adapter 1, {named}, lock {descriptor['lock_sha256'][:12]}"}
    assert response["outcome"] == "error"
    assert response["diagnostics"] == [{
        "code": "state_not_readable",
        "message": f"RuntimeError: the worker imports {actual}; the release identity names {named}"}]
    assert not (tmp_path / "run" / "results.csv").exists()
    assert stored(record)["outcome"] == "error"
    assert list(scratch.iterdir()) == []


def test_an_environment_of_another_lock_is_another_identity(standin, tmp_path, monkeypatch):
    """The identity names the lock the environment was built from. With the same versions and
    another lock, the adapter describes another identity and refuses one recorded before. A
    descriptor without the hash of its lock is no descriptor."""
    recorded_before = standin.release("N", "r0")
    descriptor = stored(standin.environment / gettsim_adapter.DESCRIPTOR)
    descriptor["lock_sha256"] = "f" * 64
    other = tmp_path / "environment"
    other.mkdir()
    (other / gettsim_adapter.DESCRIPTOR).write_text(json.dumps(descriptor), "utf-8")
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(other))
    adapter = gettsim_adapter.GettsimAdapter()
    described = adapter.describe(CHILD_BENEFIT, "N", standin.revisions["r0"], {}, standin.repositories)
    before, now = recorded_before["references"][3]["value"], described["references"][3]["value"]
    assert now.endswith(", lock ffffffffffff") and now != before
    assert now.rsplit(", lock ", 1)[0] == before.rsplit(", lock ", 1)[0]  # the versions are the same
    assert described["references"][:3] == recorded_before["references"][:3]
    with pytest.raises(Rejection) as raised:
        adapter.resolve(CHILD_BENEFIT, recorded_before, standin.repositories)
    assert raised.value.code == "unknown_reference" and "names the engine_version" in raised.value.message
    for broken in ({key: value for key, value in descriptor.items() if key != "lock_sha256"},
                   {**descriptor, "lock_sha256": "abc"}):
        (other / gettsim_adapter.DESCRIPTOR).write_text(json.dumps(broken), "utf-8")
        with pytest.raises(UsageError, match="no readable descriptor"):
            adapter.describe(CHILD_BENEFIT, "N", standin.revisions["r0"], {}, standin.repositories)


def test_a_relative_environment_folder_runs(standin, deltarecon, tmp_path, monkeypatch):
    """The variable may name the folder relative to the folder of the call, although the worker
    runs in another one. The interpreter stays the one the descriptor names: behind a symbolic
    link of a virtual environment lies a Python without its packages."""
    descriptor = stored(standin.environment / gettsim_adapter.DESCRIPTOR)
    other = tmp_path / "environment"
    other.mkdir()
    (other / "python").symlink_to(sys.prefix, target_is_directory=True)
    descriptor["interpreter"] = str(Path("python") / Path(sys.executable).relative_to(sys.prefix))
    (other / gettsim_adapter.DESCRIPTOR).write_text(json.dumps(descriptor), "utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, "environment")
    recorded(deltarecon, tmp_path / "run", CHILD_BENEFIT, standin.revisions["r0"])
    response = stored(tmp_path / "run" / "response.json")
    assert response["outcome"] == "succeeded", response["diagnostics"]
    assert export(tmp_path / "run" / "results.csv")[1] == standin.expected(CHILD_BENEFIT, "r0")


def test_a_missing_environment_is_a_usage_error(standin, deltarecon, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
    output = tmp_path / "refused" / "request.json"
    assert deltarecon("request", "--revision", "main", "--stage", CHILD_BENEFIT, "--label", "N", "--run-id", "x",
                      "--output", output) == 2
    error = capsys.readouterr().err
    assert error.startswith("error: the pinned environment has no readable descriptor")
    assert "build_environment.py" in error and not output.parent.exists()


# --- a failing group or value --------------------------------------------------------------


@pytest.mark.parametrize("stage, what, groups", [
    (CHILD_BENEFIT, "kindergeld_m_tu_basis", {5: "The year 2011", 6: "The year 2011"}),
    ("gettsim_uhv", "unterhaltsvors_m", {5: "The year 2011, month 1", 6: "The year 2011, month 8"}),
    ("gettsim_tax_transfer", "the 19 quantities", {5: "The year 2011", 6: "The year 2011"}),
])
def test_a_group_that_raises_fails_its_model_points(standin, deltarecon, tmp_path, stage, what, groups):
    """The core raises for 2011: the model points of 2011 fail, each with what raised, and those
    of 2010 do not. What raised is the quantity of the call, or their number when one call
    computes them all."""
    recorded(deltarecon, tmp_path / "run", stage, "broken_year")
    response = stored(tmp_path / "run" / "response.json")
    declared = gettsim_stages.STAGES[stage]
    assert response["outcome"] == "failed"
    assert response["failed_model_points"] == [
        {"model_point_id": f"{declared.table}/{person}/2011",
         "message": f"{group}: {what} raised ValueError: no policy for 2011"}
        for person, group in groups.items()]
    assert not (tmp_path / "run" / "results.csv").exists()


@pytest.mark.parametrize("stage, date", [(CHILD_BENEFIT, "2011"), ("gettsim_pensions", "2011-07-01")])
def test_a_policy_environment_that_raises_fails_its_model_points(standin, deltarecon, tmp_path, stage, date):
    """The policy environment of 2011 cannot be set up, and the core says so in several lines:
    the model points of 2011 fail with the policy date and the whole message on one line."""
    recorded(deltarecon, tmp_path / "run", stage, "broken_policy")
    response = stored(tmp_path / "run" / "response.json")
    declared = gettsim_stages.STAGES[stage]
    assert response["outcome"] == "failed"
    assert response["failed_model_points"] == [
        {"model_point_id": f"{declared.table}/{person}/2011",
         "message": f"The year 2011: the policy environment of {date} raised ValueError: there is no policy "
                    "environment for the years [ 2011, ]"}
        for person in (5, 6)]
    assert not (tmp_path / "run" / "results.csv").exists()


def test_a_value_that_is_not_finite_fails_its_model_point(standin, deltarecon, tmp_path):
    recorded(deltarecon, tmp_path / "run", RENT, "broken_value")
    response = stored(tmp_path / "run" / "response.json")
    assert response["outcome"] == "failed"
    assert response["failed_model_points"] == [
        {"model_point_id": "alg2/3/2010",
         "message": "The value of arbeitsl_geld_2_brutto_eink_hh is not a finite number: nan"}]


# --- the history ---------------------------------------------------------------------------


def test_the_history_is_the_first_parent_line_with_messages_and_classes(standin):
    adapter = gettsim_adapter.GettsimAdapter()
    history = adapter.history(standin.release("N", "r0"), standin.release("N+1", "r8"), standin.repositories)
    assert (history.source, history.older, history.newer) == ("git", standin.revisions["r0"], standin.revisions["r8"])
    assert [(revision.id, set(revision.classes)) for revision in history.revisions] == [
        (standin.revisions["r1"], {"parameter"}), (standin.revisions["r2"], {"code"}),
        (standin.revisions["r3"], {"data"}), (standin.revisions["r4"], {"data", "code"}),
        (standin.revisions["r5"], {"data", "code"}), (standin.revisions["r6"], {"data"}),
        (standin.revisions["r7"], set()),          # documentation and a test module have no class
        (standin.revisions["r8"], {"parameter"})]  # a merge is one revision, against its first parent
    assert history.revisions[0].message == "Raise the rate\n"
    assert history.revisions[2].message == ("Extend the child benefit table\n\nOne person more, and the first "
                                            "person is older.\n")
    # The ``engine_version`` is not read, and both identities may name one revision.
    release = standin.release("N", "r3")
    release["references"][3]["value"] = "some other version"
    assert adapter.history(release, release, standin.repositories).revisions == ()
    with pytest.raises(Rejection) as raised:  # the commit of the merged branch is not on the main line
        adapter.history(standin.release("N", "side"), standin.release("N", "r8"), standin.repositories)
    assert raised.value.code == "unrelated_revisions"
    unknown = standin.release("N", "r0")
    for reference in unknown["references"][:2]:
        reference["value"] = f"git:{gettsim_adapter.REPOSITORY_URL}@{'0' * 40}"
    with pytest.raises(Rejection) as raised:
        adapter.history(unknown, standin.release("N", "r8"), standin.repositories)
    assert raised.value.code == "unknown_reference"


@pytest.mark.parametrize("stage, tables", [
    (CHILD_BENEFIT, ("r3", "r5")),  # its rows; the name of a column of expected values
    (RENT, ("r4",)),                # the name of an input column
    (HOUSING, ("r4", "r6")),        # the name of an input column; the name of the file
    ("gettsim_soli", ()),
])
def test_the_classes_a_revision_changes_for_a_stage(standin, stage, tables):
    """Code and parameters count for every stage, a table for its own stage alone, and a revision that
    changes nothing the stage uses is not named. The ``engine_version`` is not read."""
    older, newer = standin.release("N", "r0"), standin.release("N+1", "r8")
    newer["references"][3]["value"] = "some other version"
    classes = {"r1": {"parameter"}, "r2": {"code"}, "r4": {"code"}, "r5": {"code"}, "r8": {"parameter"}}
    for name in tables:
        classes[name] = classes.get(name, set()) | {"data"}
    adapter = gettsim_adapter.GettsimAdapter()
    assert adapter.stage_classes(stage, older, newer, standin.repositories) == {
        standin.revisions[name]: frozenset(found) for name, found in classes.items()}
    assert adapter.stage_classes(stage, older, older, standin.repositories) == {}


@pytest.mark.parametrize("stage", [CHILD_BENEFIT, RENT, HOUSING])
def test_the_classes_of_a_stage_are_those_of_its_files(standin, stage):
    """Per revision the classes are those of the files ``revision_files`` gives, and among those
    ``history`` gives. ``parts`` also changes the mode of a module, which is no change of its content."""
    adapter = gettsim_adapter.GettsimAdapter()
    for name in ("r8", "parts", "moved"):
        older, newer = standin.release("N", "r0"), standin.release("N", name)
        classes = adapter.stage_classes(stage, older, newer, standin.repositories)
        history = adapter.history(older, newer, standin.repositories).revisions
        assert set(classes) <= {revision.id for revision in history}
        for revision in history:
            files = adapter.revision_files(stage, revision.id, standin.repositories).files
            assert classes.get(revision.id, frozenset()) == {file.change_class for file in files} <= revision.classes


def test_a_change_of_the_mode_alone_is_no_class_of_a_stage(standin, tmp_path):
    """``history`` names the class of a module whose mode alone changed, ``stage_classes`` does not."""
    clone = copied(standin, tmp_path)
    git(clone, "checkout", "--quiet", "-b", "mode", standin.revisions["r1"])
    (clone / "gettsim" / "standin.py").chmod(0o755)
    git(clone, "commit", "--quiet", "--all", "--message", "Make the module executable")
    revision, older = git(clone, "rev-parse", "HEAD"), standin.release("N", "r1")
    newer = json.loads(json.dumps(older).replace(standin.revisions["r1"], revision))
    adapter = gettsim_adapter.GettsimAdapter()
    (found,) = adapter.history(older, newer, clone.parent).revisions
    assert (found.id, found.classes) == (revision, {"code"})
    assert adapter.stage_classes(CHILD_BENEFIT, older, newer, clone.parent) == {}


def test_the_classes_of_a_stage_refuse_what_the_history_refuses(standin, tmp_path):
    adapter = gettsim_adapter.GettsimAdapter()
    unknown = standin.release("N", "r0")
    for reference in unknown["references"][:2]:
        reference["value"] = f"git:{gettsim_adapter.REPOSITORY_URL}@{'0' * 40}"
    shallow = tmp_path / "shallow"
    git(standin.clone, "clone", "--quiet", "--depth", "2", "--branch", "main", standin.clone.as_uri(),
        str(shallow / "gettsim"))
    release, last = standin.release("N", "r0"), standin.release("N", "r8")
    for older, repositories, kind, message in (
            (unknown, standin.repositories, Rejection, "unknown_reference"),
            (standin.release("N", "side"), standin.repositories, Rejection, "unrelated_revisions"),
            (release, tmp_path / "nowhere", Rejection, "unknown_reference"),
            (release, shallow, UsageError, "cut off")):
        raised = []
        for call in (adapter.history, lambda *names: adapter.stage_classes(CHILD_BENEFIT, *names)):
            with pytest.raises(kind, match=message) as error:
                call(older, last, repositories)
            raised.append(str(error.value))
        assert raised[0] == raised[1]


@pytest.mark.parametrize("path, expected", [
    ("gettsim/parameters/kindergeld.yaml", "parameter"),
    ("gettsim/parameters/__init__.py", "code"),
    ("gettsim/parameters/nested/values.yaml", None),
    ("gettsim/interface.py", "code"),
    ("gettsim/taxes/zu_verst_eink/eink.py", "code"),
    ("gettsim/tests/test_data/test_dfs_kindergeld.csv", "data"),
    ("gettsim/tests/test_data/test_dfs_kindergeld.ods", None),
    ("gettsim/tests/test_kindergeld.py", None),
    ("gettsim/tests/test_data/__doc__.py", None),
    ("gettsim/synthetic_data/households.yaml", None),
    ("docs/conf.py", None),
    ("setup.py", None),
])
def test_the_class_of_a_path(path, expected):
    assert gettsim_adapter.path_class(path) == expected


# --- the elements of a revision ----------------------------------------------------------------

FORMULA, NAMES, PARAMETERS = "gettsim/formula.py", "gettsim/names.py", "gettsim/parameters/standin.yaml"
NEW_MODULE, OLD_MODULE = "gettsim/extra_new.py", "gettsim/extra_old.py"


def table_path(file: str) -> str:
    return f"{gettsim_stages.TABLE_FOLDER}/{file}"


def committed(standin, name: str, path: str) -> bytes | None:
    """The content of ``path`` at the state ``name``, read with Git; ``None`` when it has no such file."""
    done = subprocess.run(["git", "-C", str(standin.clone), "show", f"{standin.revisions[name]}:{path}"],
                          capture_output=True)
    return done.stdout if done.returncode == 0 else None


def split_up(standin, stage: str, name: str) -> list[dict]:
    """The elements of the revision ``name`` for ``stage``, as the change entries of a manifest."""
    return split(gettsim_adapter.GettsimAdapter().revision_files(stage, standin.revisions[name], standin.repositories))


def element(changes: list[dict], path: str, number: int = 1) -> dict:
    (found,) = [change for change in changes if change["id"].endswith(f":{path}:{number}")]
    return found


def subset_values(standin, stage: str, release: dict, enabled: list[dict]) -> dict[str, list[float]]:
    with gettsim_adapter.GettsimAdapter().open(stage, release, enabled, None, standin.repositories) as session:
        return session_values(session)


def refused(standin, stage: str, release: dict, enabled: list[dict]) -> Rejection:
    with pytest.raises(Rejection) as raised:
        with gettsim_adapter.GettsimAdapter().open(stage, release, enabled, None, standin.repositories):
            pass
    return raised.value


def run_elements(deltarecon, folder: Path, stage: str, revision: str, base: str, ids=()) -> dict:
    """Split ``revision`` into ``folder``, request the state ``base`` with the elements ``ids``
    enabled, and run it; the response."""
    folder.mkdir(parents=True)
    assert deltarecon("elements", "--revision", revision, "--stage", stage, "--label", "N", "--output",
                      folder / "elements.json") == 0
    request = folder / "request.json"
    assert deltarecon("request", "--revision", base, "--stage", stage, "--label", "N", "--run-id",
                      f"run-{folder.name}", "--output", request, "--manifest", folder / "elements.json",
                      *(["--enable", *ids] if ids else [])) == 0
    deltarecon("run", request)
    return stored(folder / "response.json")


def test_the_files_of_a_revision_are_those_the_stage_uses(standin):
    """A revision named as Git reads it, against its first parent: the files of the classes code
    and parameter, and the table of the stage under each of its file names, with both contents."""
    adapter = gettsim_adapter.GettsimAdapter()
    revision = standin.revisions["parts"]
    for name in ("parts", revision, revision[:12], "parts~0"):
        files = adapter.revision_files(CHILD_BENEFIT, name, standin.repositories)
        assert (files.source, files.before, files.revision) == ("git", standin.revisions["ready"], revision)
        assert [(file.path, file.change_class) for file in files.files] == [
            (NEW_MODULE, "code"), (OLD_MODULE, "code"), (FORMULA, "code"), (PARAMETERS, "parameter"),
            (table_path("test_dfs_kindergeld.csv"), "data")]
        for file in files.files:
            assert (file.before, file.after) == (committed(standin, "ready", file.path),
                                                 committed(standin, "parts", file.path))
    assert files.files[0].before is None and files.files[1].after is None
    # A table renamed is a deleted and an added file, both of the stage.
    files = adapter.revision_files(HOUSING, standin.revisions["r6"], standin.repositories)
    old, new = (table_path(name) for name in ("test_dfs_wg.csv", "test_dfs_wohngeld.csv"))
    assert [(file.path, file.change_class, file.before, file.after) for file in files.files] == [
        (old, "data", committed(standin, "r5", old), None), (new, "data", None, committed(standin, "r6", new))]
    assert files.left_out == ()
    # A merge is read against its first parent.
    files = adapter.revision_files(CHILD_BENEFIT, "main", standin.repositories)
    assert (files.before, [file.path for file in files.files]) == (standin.revisions["r7"], [PARAMETERS])


def test_paths_the_stage_does_not_use_are_left_out(standin):
    """A path without a class, a table of another stage, and a file whose mode alone changed."""
    adapter = gettsim_adapter.GettsimAdapter()
    modes = subprocess.run(["git", "-C", str(standin.clone), "diff-tree", "-r", standin.revisions["ready"],
                            standin.revisions["parts"], "--", "gettsim/standin.py"], capture_output=True, text=True)
    old_mode, new_mode, old_blob, new_blob = modes.stdout.split()[:4]
    assert (old_mode, new_mode) == (":100644", "100755") and old_blob == new_blob
    files = adapter.revision_files(RENT, standin.revisions["parts"], standin.repositories)
    assert [file.path for file in files.files] == [NEW_MODULE, OLD_MODULE, FORMULA, PARAMETERS]
    assert files.left_out == ("docs/guide.txt", "gettsim/standin.py", table_path("test_dfs_kindergeld.csv"),
                              "gettsim/tests/test_standin.py")
    files = adapter.revision_files(CHILD_BENEFIT, standin.revisions["r6"], standin.repositories)
    assert files.files == () and files.left_out == (table_path("test_dfs_wg.csv"), table_path("test_dfs_wohngeld.csv"))


def test_a_revision_without_a_state_before_it_is_an_unknown_reference(standin, deltarecon, tmp_path, capsys):
    adapter = gettsim_adapter.GettsimAdapter()
    for name, reason in ((standin.revisions["r0"], "there is no state before it"),
                         ("0123456789abcdef0123456789abcdef01234567", "holds no commit named"),
                         ("no-such-branch", "holds no commit named")):
        with pytest.raises(Rejection) as raised:
            adapter.revision_files(CHILD_BENEFIT, name, standin.repositories)
        assert raised.value.code == "unknown_reference" and reason in raised.value.message
        capsys.readouterr()
        assert deltarecon("elements", "--revision", name, "--stage", CHILD_BENEFIT, "--label", "N", "--output",
                          tmp_path / "elements.json") == 1
        assert capsys.readouterr().out.startswith("elements: rejected\ndiagnostic: unknown_reference: ")
        assert not (tmp_path / "elements.json").exists()


def test_a_shallow_clone_has_no_files_of_a_revision(standin, tmp_path):
    """The cut is found before the name is read: also a name the shallow clone lacks is a usage error."""
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "--quiet", "--depth", "1", "--branch", "parts", f"file://{standin.clone}",
                    str(shallow / "gettsim")], check=True, capture_output=True)
    for name in ("parts", standin.revisions["r1"], "no-such-branch"):
        with pytest.raises(UsageError, match="is cut off"):
            gettsim_adapter.GettsimAdapter().revision_files(CHILD_BENEFIT, name, shallow)


def test_the_empty_set_gives_the_state_before_and_the_full_set_the_state_after(standin, deltarecon, tmp_path):
    ids = [change["id"] for change in split_up(standin, CHILD_BENEFIT, "parts")]
    assert len(ids) == 6
    exports = {}
    for name, enabled in (("none", []), ("all", ids)):
        response = run_elements(deltarecon, tmp_path / name, CHILD_BENEFIT, "parts", standin.revisions["ready"],
                                enabled)
        assert response["outcome"] == "succeeded", response.get("diagnostics")
        assert stored(tmp_path / name / "request.json")["changes"]["enabled"] == enabled
        exports[name] = (tmp_path / name / "results.csv").read_bytes()
    for name in ("ready", "parts"):
        recorded(deltarecon, tmp_path / name, CHILD_BENEFIT, standin.revisions[name])
        exports[name] = (tmp_path / name / "results.csv").read_bytes()
    assert exports["none"] == exports["ready"] and exports["all"] == exports["parts"]
    assert exports["ready"] != exports["parts"]
    assert export(tmp_path / "all" / "results.csv")[1] == standin.expected(CHILD_BENEFIT, "parts")


def test_part_of_a_revision_gives_its_own_effect_alone(standin):
    """One of the two hunks of a module, and a parameter without the code."""
    changes, release = split_up(standin, CHILD_BENEFIT, "parts"), standin.release("N", "ready")
    parts = {"factor": (element(changes, FORMULA, 1), standin.spec("ready", factor=2)),
             "offset": (element(changes, FORMULA, 2), standin.spec("ready", offset=standin.spec("parts").offset)),
             "rate": (element(changes, PARAMETERS), standin.spec("ready", rate=3))}
    seen = [standin.expected(CHILD_BENEFIT, "ready")]
    for name, (change, state) in parts.items():
        values = subset_values(standin, CHILD_BENEFIT, release, [change])
        assert values == standin.expected(CHILD_BENEFIT, state), name
        assert values not in seen, name
        seen.append(values)
    both = subset_values(standin, CHILD_BENEFIT, release, [element(changes, FORMULA, 1), element(changes, FORMULA, 2)])
    assert both == standin.expected(CHILD_BENEFIT, standin.spec("ready", factor=2, offset=standin.spec("parts").offset))


def test_a_table_element_applies_to_the_table_the_worker_reads(standin, scratch):
    """The table before the revision is the one of the input-data commit, not the copy in the
    package of the state commit: with the same file name and content the element applies, and
    the worker reads the changed table."""
    table = element(split_up(standin, CHILD_BENEFIT, "parts"), table_path("test_dfs_kindergeld.csv"))
    values = subset_values(standin, CHILD_BENEFIT, standin.release("N", "ready", "r0"), [table])
    assert values == standin.expected(CHILD_BENEFIT, "ready", "parts") and len(values) == 7
    # The state commit r3 holds the changed table in its package already; the input data of r2 is
    # the table before r3.
    table = element(split_up(standin, CHILD_BENEFIT, "r3"), table_path("test_dfs_kindergeld.csv"))
    path = table["realisation"]["path"]
    assert committed(standin, "r3", path) != committed(standin, "r2", path)
    values = subset_values(standin, CHILD_BENEFIT, standin.release("N", "r3", "r2"), [table])
    assert values == standin.expected(CHILD_BENEFIT, "r3") and len(values) == 7
    assert list(scratch.iterdir()) == []


def test_a_table_element_on_another_table_is_refused(standin, scratch):
    """The input data holds the table under another file name, or with another content."""
    moved = split_up(standin, HOUSING, "moved")
    for path in ("test_dfs_wg.csv", "test_dfs_wohngeld.csv"):
        change = element(moved, table_path(path))
        rejection = refused(standin, HOUSING, standin.release("N", "r0", "r6"), [change])
        assert (rejection.code, rejection.change_ids) == ("invalid_manifest", [change["id"]])
        assert "is not the file before the revision" in rejection.message
    change = element(split_up(standin, CHILD_BENEFIT, "r3"), table_path("test_dfs_kindergeld.csv"))
    rejection = refused(standin, CHILD_BENEFIT, standin.release("N", "r2", "r3"), [change])
    assert (rejection.code, rejection.change_ids) == ("invalid_manifest", [change["id"]])
    assert list(scratch.iterdir()) == []  # nothing was restored


def test_a_full_rename_runs_under_the_new_names(standin):
    """Every element of a revision that renames a column, or the file of a table: the names that
    stand in the content apply, and the results are those of the state after."""
    changes = split_up(standin, RENT, "r4")
    assert [change["realisation"]["path"] for change in changes] == [NAMES, table_path("test_dfs_alg2.csv")]
    assert subset_values(standin, RENT, standin.release("N", "r3"), changes) == standin.expected(RENT, "r4")
    values = subset_values(standin, HOUSING, standin.release("N", "r0"), split_up(standin, HOUSING, "moved"))
    assert values == standin.expected(HOUSING, "moved") != standin.expected(HOUSING, "r0")


def test_half_a_rename_passes_the_name_of_the_base_release(standin):
    """The code holds both names of a column: the name of the base release is passed, and what the
    core then raises fails the model points."""
    changes, release = split_up(standin, FAVORABILITY, "r5"), standin.release("N", "r4")
    assert [change["realisation"]["path"] for change in changes] == [
        NAMES, NAMES, table_path("test_dfs_favorability_check.csv")]
    for stage, number, what, message in (
            (FAVORABILITY, 1, "eink_st_tu", "knows no column kindergeld_m_tu_basis"),
            (CHILD_BENEFIT, 2, "kindergeld_m_tu_basis", "knows no target kindergeld_m_tu_basis")):
        change = element(split_up(standin, stage, "r5"), NAMES, number)
        with gettsim_adapter.GettsimAdapter().open(stage, release, [change], None, standin.repositories) as session:
            for model_point in session.model_point_ids():
                year = model_point.rsplit("/", 1)[1]
                with pytest.raises(ModelPointFailure) as failure:
                    session.project(model_point)
                assert str(failure.value) == f"The year {year}: {what} raised ValueError: the stand-in core {message}"


def test_a_table_file_only_deleted_or_only_added(standin, deltarecon, tmp_path):
    """Deleted alone, no file of the table is left and the run ends with an error. Added alone,
    both files stand, and the file of the base release is read."""
    moved, release = split_up(standin, HOUSING, "moved"), standin.release("N", "r0")
    added = element(moved, table_path("test_dfs_wohngeld.csv"))
    assert subset_values(standin, HOUSING, release, [added]) == standin.expected(HOUSING, "r0")
    deleted = element(moved, table_path("test_dfs_wg.csv"))
    response = run_elements(deltarecon, tmp_path / "deleted", HOUSING, "moved", standin.revisions["r0"],
                            [deleted["id"]])
    assert response["outcome"] == "error"
    assert response["diagnostics"] == [{"code": "state_not_readable", "message": (
        "RuntimeError: the enabled elements leave no table of the stage gettsim_wg: "
        "gettsim/tests/test_data/test_dfs_wg.csv is deleted, and no other file name of the table is present")}]


def test_a_mixed_or_faulty_set_of_elements_is_refused(standin, scratch):
    """An element with a revision, elements of two revisions, and an element of another source;
    ``run`` refuses a manifest that mixes the two types before, so ``open`` is called here."""
    release, parts = standin.release("N", "ready"), split_up(standin, CHILD_BENEFIT, "parts")
    (revision,) = enabled_changes(standin, "r1")
    rejection = refused(standin, CHILD_BENEFIT, release, [parts[0], revision])
    assert (rejection.code, rejection.change_ids) == ("invalid_manifest", ["r1"])
    other = split_up(standin, CHILD_BENEFIT, "r3")[0]
    rejection = refused(standin, CHILD_BENEFIT, release, [parts[0], other])
    assert (rejection.code, rejection.change_ids) == ("invalid_manifest", [other["id"]])
    foreign = json.loads(json.dumps(parts[1]))
    foreign["realisation"]["source"] = "toy_folders"
    rejection = refused(standin, CHILD_BENEFIT, release, [parts[0], foreign])
    assert (rejection.code, rejection.change_ids) == ("unsupported_realisation", [foreign["id"]])
    # An element of a path the revision leaves out.
    faulty = json.loads(json.dumps(parts[0]))
    faulty["realisation"]["path"] = "gettsim/standin.py"
    rejection = refused(standin, CHILD_BENEFIT, release, [faulty])
    assert (rejection.code, rejection.change_ids) == ("invalid_manifest", [faulty["id"]])
    assert list(scratch.iterdir()) == []  # nothing was restored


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


def test_any_selection_over_several_revisions_gives_its_own_state(standin, deltarecon, tmp_path):
    """``r1`` changes a parameter, ``r2`` the code and ``r3`` the table. Each selection of the three on
    ``r0`` gives the values and the table of a state that no revision has, but for those along the history."""
    changes = split_between(standin, deltarecon, tmp_path / "elements.json", CHILD_BENEFIT, "r0", "r3")
    assert {name: {change["class"] for change in own} for name, own in changes.items()} == {
        "r1": {"parameter"}, "r2": {"code"}, "r3": {"data"}}
    members, release = {"r1": {"rate": 3}, "r2": {"factor": 2}, "r3": {"variant": 1}}, standin.release("N", "r0")
    seen = []
    for size in range(4):
        for names in itertools.combinations(members, size):
            enabled = [change for name in names for change in changes[name]]
            state = standin.spec("r0", **{key: value for name in names for key, value in members[name].items()})
            values = subset_values(standin, CHILD_BENEFIT, release, enabled)
            assert values == standin.expected(CHILD_BENEFIT, state), names
            assert values not in seen, names
            seen.append(values)
            (table,) = tables_of(standin, CHILD_BENEFIT, release, enabled)
            assert [row[0] for row in table.rows] == list(values), names
    assert len(seen) == 8


@pytest.mark.parametrize("stage", [CHILD_BENEFIT, RENT, FAVORABILITY, HOUSING])
def test_all_elements_between_two_states_give_the_newer_one(standin, deltarecon, tmp_path, stage):
    """Over the renames of two columns and of a table. Without the elements of the table the newer code
    runs on the table of the older state, as a run that holds the input data does."""
    changes = [change for own in split_between(standin, deltarecon, tmp_path / "elements.json", stage, "r0",
                                               "r8").values() for change in own]
    release = standin.release("N", "r0")
    assert subset_values(standin, stage, release, changes) == standin.expected(stage, "r8")
    held = subset_values(standin, stage, release, [change for change in changes if change["class"] != "data"])
    assert held == standin.expected(stage, "r8", "r0")


def test_an_element_without_the_earlier_one_it_was_made_on_is_refused(standin, deltarecon, tmp_path, scratch):
    """``r6`` moves the housing benefit table whose header ``r4`` changed. Without ``r4`` the file of the
    state is not the one ``r6`` deletes."""
    changes = split_between(standin, deltarecon, tmp_path / "elements.json", HOUSING, "r0", "r6")
    deleted, added = changes["r6"]
    assert (deleted["realisation"]["path"], added["prerequisites"]) == (table_path("test_dfs_wg.csv"), [])
    rejection = refused(standin, HOUSING, standin.release("N", "r0"), [deleted, added])
    assert (rejection.code, rejection.change_ids) == ("elements_not_applicable", [deleted["id"]])
    assert list(scratch.iterdir()) == []  # nothing was restored


def walked(standin, deltarecon, folder: Path, last: str) -> Path:
    """The folder of a walk of the child benefit from ``r0`` to the state ``last``, on the table of ``r0``."""
    older = recorded(deltarecon, folder / "first", CHILD_BENEFIT, standin.revisions["r0"])
    deltarecon("regression", older, "--revision", standin.revisions[last], "--output", folder / "last")
    assert deltarecon("walk", older, folder / "last" / "run" / "run-record.json", "--output", folder / "walk") == 0
    return folder / "walk"


def test_an_isolation_finds_the_elements_that_move_a_value(standin, deltarecon, tmp_path, capsys):
    """``isolate`` on a walk that holds the table: every element of ``parts`` but the one of the table
    moves a value, so all of them are selected, and the table element is left out and named. The two
    supplements set one name, so they are also judged together. A revision that moves no value, the
    renames of ``r4``, is refused, and nothing is written."""
    changes = split_up(standin, CHILD_BENEFIT, "parts")
    table = element(changes, table_path("test_dfs_kindergeld.csv"))["id"]
    walk, output = walked(standin, deltarecon, tmp_path / "parts", "parts"), tmp_path / "isolation"
    assert deltarecon("isolate", walk, "--revision", standin.revisions["parts"], "--output", output) == 0
    result = stored(output / "isolate.result.json")
    assert result["selected"] == [change["id"] for change in changes if change["id"] != table]
    assert len(result["selected"]) == 5
    assert result["held"] == [{"kind": "input_data", "classes": ["data"], "elements": [table]}]
    assert all(run["outcome"] == "succeeded" for run in result["runs"])
    supplements = [element(changes, path)["id"] for path in (NEW_MODULE, OLD_MODULE)]
    assert [entry["elements"] for entry in result["without_groups"]] == [
        supplements, *([identifier] for identifier in result["selected"] if identifier not in supplements)]
    assert not any(entry["reproduces"] for entry in result["without_groups"])
    walk, refused = walked(standin, deltarecon, tmp_path / "renames", "r4"), tmp_path / "refused"
    capsys.readouterr()
    assert deltarecon("isolate", walk, "--revision", standin.revisions["r4"], "--output", refused) == 1
    assert "no_deviation" in capsys.readouterr().out
    assert not refused.exists()


def test_an_isolation_leaves_out_a_rename_that_runs_only_as_a_whole(standin, deltarecon, tmp_path):
    """``renamed`` moves a value in two places and renames a constant in three, over two files. Without any
    one of the three the core fails, so none can be left out alone; ``isolate`` leaves the three out
    together, as the elements that share the name. A module that cannot be imported ends a run with an
    error, a name the core lacks when it computes fails the model points: the isolation goes on after both."""
    changes = split_up(standin, CHILD_BENEFIT, "renamed")
    rename = [element(changes, path, number)["id"]
              for path, number in ((FORMULA, 1), ("gettsim/standin.py", 1), ("gettsim/standin.py", 2))]
    moving = [element(changes, path, number)["id"] for path, number in ((FORMULA, 2), (PARAMETERS, 1))]
    everything = [change["id"] for change in changes]
    assert sorted(everything) == sorted(rename + moving)
    walk, output = walked(standin, deltarecon, tmp_path, "renamed"), tmp_path / "isolation"
    assert deltarecon("isolate", walk, "--revision", standin.revisions["renamed"], "--output", output) == 0
    result = stored(output / "isolate.result.json")
    outcomes = {tuple(run["elements"]): run["outcome"] for run in result["runs"]}
    assert [outcomes[tuple(other for other in everything if other != place)] for place in rename] == [
        "error", "error", "failed"]
    assert result["selected"] == moving
    assert [(entry["elements"], entry["reproduces"]) for entry in result["without_groups"]] == [
        ([identifier], False) for identifier in moving]


def test_a_subset_run_is_replayed_exactly(standin, deltarecon, tmp_path):
    changes = split_up(standin, CHILD_BENEFIT, "parts")
    enabled = [element(changes, FORMULA, 2)["id"], element(changes, table_path("test_dfs_kindergeld.csv"))["id"]]
    response = run_elements(deltarecon, tmp_path / "run", CHILD_BENEFIT, "parts", standin.revisions["ready"], enabled)
    assert response["outcome"] == "succeeded"
    assert deltarecon("replay", tmp_path / "run" / "run-record.json") == 0
    assert stored(tmp_path / "run" / "replay-record.json")["outcome"] == "reproduced_exactly"
    assert (tmp_path / "run" / "results.csv").read_bytes() == (tmp_path / "run" / "replay" / "results.csv").read_bytes()


def test_code_and_table_may_use_different_names(standin):
    """The code elements of a rename without the table element, and the reverse: code and table
    are judged each for itself, and each side is addressed by its own name."""
    changes, release = split_up(standin, RENT, "r4"), standin.release("N", "r3")
    for change in changes:
        assert subset_values(standin, RENT, release, [change]) == standin.expected(RENT, "r3"), change["id"]


def test_an_added_and_a_deleted_module(standin, scratch):
    """Each element alone and both: the added module is there, the deleted one is gone."""
    changes, release = split_up(standin, CHILD_BENEFIT, "parts"), standin.release("N", "ready")
    old, new = standin.spec("ready").extras, standin.spec("parts").extras
    for enabled, extras in (([NEW_MODULE], old + new), ([OLD_MODULE], ()), ([NEW_MODULE, OLD_MODULE], new)):
        adapter = gettsim_adapter.GettsimAdapter()
        with adapter.open(CHILD_BENEFIT, release, [element(changes, path) for path in enabled], None,
                          standin.repositories) as session:
            (folder,) = scratch.iterdir()
            package = folder / "state" / "gettsim"
            assert sorted(path.name for path in package.glob("extra_*.py")) == sorted(
                f"extra_{name}.py" for name, _ in extras)
            assert session_values(session) == standin.expected(CHILD_BENEFIT, standin.spec("ready", extras=extras))
    assert list(scratch.iterdir()) == []


def test_a_revision_whose_content_the_clone_lacks_is_refused(standin, tmp_path):
    """A file of the revision or of its parent whose content the clone does not hold."""
    for name, path in (("parts", NEW_MODULE), ("ready", OLD_MODULE)):
        repositories = tmp_path / name
        shutil.copytree(standin.clone, repositories / "gettsim")
        blob = subprocess.run(["git", "-C", str(standin.clone), "rev-parse", f"{standin.revisions[name]}:{path}"],
                              capture_output=True, text=True, check=True).stdout.strip()
        loose = repositories / "gettsim" / ".git" / "objects" / blob[:2] / blob[2:]
        assert loose.is_file()
        loose.unlink()
        with pytest.raises(Rejection) as raised:
            gettsim_adapter.GettsimAdapter().revision_files(CHILD_BENEFIT, "parts", repositories)
        assert raised.value.code == "unknown_reference"
        assert raised.value.message.startswith(f"The clone of {gettsim_adapter.REPOSITORY_URL} does not hold the "
                                               "content of 1 files of the commits")


# --- the model point tables --------------------------------------------------------------------

ID_COLUMN = TableColumn("model_point_id", "key")


def tables_of(standin, stage: str, release: dict, enabled=(), hold=frozenset()) -> tuple:
    return gettsim_adapter.GettsimAdapter().model_point_tables(stage, release, list(enabled), None,
                                                               standin.repositories, hold)


def opened_ids(standin, stage: str, release: dict, enabled=(), hold=frozenset()) -> list[str]:
    with gettsim_adapter.GettsimAdapter().open(stage, release, list(enabled), None, standin.repositories,
                                               hold) as session:
        return session.model_point_ids()


def read_columns(stage: str) -> list[str]:
    """The columns the worker reads, in the order of the generated table: the inputs, then the year."""
    return list(dict.fromkeys([*gettsim_stages.STAGES[stage].inputs, "jahr"]))


def columns_of(names) -> tuple:
    return (ID_COLUMN, *(TableColumn(name, gettsim_stages.column_kind(name)) for name in names))


@pytest.mark.parametrize("stage", STAGES)
def test_the_model_point_table_of_a_whole_state(standin, scratch, stage):
    """One table, named as the table of the stage: its first column holds the ids of the session,
    each once; the further columns are those the worker reads, in the order of the table, with
    their kinds; the values are the texts of the table. Nothing is restored for it."""
    release = standin.release("N", "r0")
    (table,) = tables_of(standin, stage, release)
    assert list(scratch.iterdir()) == []
    ids = opened_ids(standin, stage, release)
    assert table.name == gettsim_stages.STAGES[stage].table and table.links == ()
    assert table.columns == columns_of(read_columns(stage))
    assert [row[0] for row in table.rows] == ids and len(set(ids)) == len(ids) == 6
    assert [row[1:] for row in table.rows] == standin.rows(stage, "r0", read_columns(stage))


def test_the_table_of_a_revision_state_is_held_or_moves(standin):
    """With enabled revisions the table is that of the release when ``input_data`` is held, and
    that of the last revision otherwise: ``r3`` adds a row and changes the first one."""
    release, enabled = standin.release("N", "r0"), enabled_changes(standin, "r1", "r2", "r3")
    for hold, name in ((frozenset({"input_data"}), "r0"), (frozenset(), "r3")):
        (table,) = tables_of(standin, CHILD_BENEFIT, release, enabled, hold)
        assert [row[0] for row in table.rows] == opened_ids(standin, CHILD_BENEFIT, release, enabled, hold)
        assert [row[1:] for row in table.rows] == standin.rows(CHILD_BENEFIT, name, read_columns(CHILD_BENEFIT))
    assert len(table.rows) == 7


def test_the_table_of_a_subset_state_has_the_elements_applied(standin):
    """The table the worker reads: an element of the table laid over the table of the input data,
    a renamed column under its name of the first state, and a renamed table file."""
    change = element(split_up(standin, CHILD_BENEFIT, "parts"), table_path("test_dfs_kindergeld.csv"))
    release = standin.release("N", "ready", "r0")
    (table,) = tables_of(standin, CHILD_BENEFIT, release, [change])
    assert [row[0] for row in table.rows] == opened_ids(standin, CHILD_BENEFIT, release, [change])
    assert [row[1:] for row in table.rows] == standin.rows(CHILD_BENEFIT, "parts", read_columns(CHILD_BENEFIT))
    assert len(table.rows) == 7
    # The table element of r4 renames the rent column in the header; the column keeps its name.
    (change,) = [change for change in split_up(standin, RENT, "r4")
                 if change["realisation"]["path"] == table_path("test_dfs_alg2.csv")]
    assert b"bruttokaltmiete_m_hh" in committed(standin, "r4", table_path("test_dfs_alg2.csv"))
    (table,) = tables_of(standin, RENT, standin.release("N", "r3"), [change])
    assert "kaltmiete_m_hh" in read_columns(RENT) and table.columns == columns_of(read_columns(RENT))
    assert [row[1:] for row in table.rows] == standin.rows(RENT, "r4", read_columns(RENT))
    # Every element of ``moved``: the table file is renamed and a rent raised.
    changes, release = split_up(standin, HOUSING, "moved"), standin.release("N", "r0")
    (table,) = tables_of(standin, HOUSING, release, changes)
    assert table.name == "wg" and [row[0] for row in table.rows] == opened_ids(standin, HOUSING, release, changes)
    assert [row[1:] for row in table.rows] == standin.rows(HOUSING, "moved", read_columns(HOUSING))
    assert standin.rows(HOUSING, "moved", read_columns(HOUSING)) != standin.rows(HOUSING, "r0", read_columns(HOUSING))


@pytest.mark.parametrize("stage", [RENT, HOUSING, FAVORABILITY])
def test_a_renamed_column_or_table_file_keeps_the_names_of_the_first_state(standin, stage):
    """The last state calls the rent column, the child benefit basis and the housing benefit table
    otherwise; on its own table they carry the names of the first state."""
    (table,) = tables_of(standin, stage, standin.release("N", "r8"))
    assert table.name == gettsim_stages.STAGES[stage].table
    assert table.columns == columns_of(read_columns(stage))
    assert [row[1:] for row in table.rows] == standin.rows(stage, "r8", read_columns(stage))


def test_the_operation_reads_a_release_of_another_engine_version(standin):
    """The identity is read as ``state_release`` reads it; ``open`` still refuses it."""
    (expected,) = tables_of(standin, CHILD_BENEFIT, standin.release("N", "r0"))
    other, otherwise = standin.release("N", "r0"), standin.release("N", "r0")
    other["references"][3]["value"] = "gettsim-adapter 0, Python 2.7"
    otherwise["references"][3] = {"kind": "tariff", "value": "x"}
    for release, message in ((other, "names the engine_version"), (otherwise, "exactly one reference")):
        assert tables_of(standin, CHILD_BENEFIT, release) == (expected,)
        with pytest.raises(Rejection) as raised:
            opened_ids(standin, CHILD_BENEFIT, release)
        assert raised.value.code == "unknown_reference" and message in raised.value.message


def test_the_operation_reads_no_environment_and_starts_no_worker(standin, tmp_path, monkeypatch, scratch):
    """Without the pinned environment the operation gives the table of a subset state; ``open``
    ends with a usage error."""
    release, enabled = standin.release("N", "ready"), [element(split_up(standin, CHILD_BENEFIT, "parts"), FORMULA)]
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
    monkeypatch.setattr(gettsim_adapter, "_compute", lambda *arguments: pytest.fail("a worker is started"))
    (table,) = tables_of(standin, CHILD_BENEFIT, release, enabled)
    assert [row[1:] for row in table.rows] == standin.rows(CHILD_BENEFIT, "ready", read_columns(CHILD_BENEFIT))
    with pytest.raises(UsageError, match="no readable descriptor"):
        opened_ids(standin, CHILD_BENEFIT, release, enabled)
    assert list(scratch.iterdir()) == []


REFUSALS = {
    "foreign revision, checked first": "unsupported_realisation",
    "revision that is no commit": "invalid_manifest",
    "element with a revision": "invalid_manifest",
    "elements of two revisions": "invalid_manifest",
    "element of another source": "unsupported_realisation",
    "faulty element": "invalid_manifest",
    "unknown commit": "unknown_reference",
    "no clone": "unknown_reference",
    "no table": "unknown_reference",
}


@pytest.mark.parametrize("case", REFUSALS)
def test_the_operation_refuses_what_open_refuses(standin, tmp_path, monkeypatch, scratch, case):
    """The same rejection, before anything is read or restored."""
    release, enabled, repositories, stage = standin.release("N", "ready"), [], standin.repositories, CHILD_BENEFIT
    parts = split_up(standin, CHILD_BENEFIT, "parts")
    if case == "foreign revision, checked first":
        enabled = [{"id": "x", "realisation": {"type": "revision", "source": "toy_folders", "revision": "x"}}]
        del release["references"][2]  # no input data: neither reader takes the identity
        repositories = tmp_path / "nowhere"
    elif case == "revision that is no commit":
        enabled = enabled_changes(standin, "r1", "r2", "r3")
        enabled[1]["realisation"]["revision"] = "0123456789abcdef0123456789abcdef01234567"
    elif case == "element with a revision":
        enabled = [parts[0], *enabled_changes(standin, "r1")]
    elif case == "elements of two revisions":
        enabled = [parts[0], split_up(standin, CHILD_BENEFIT, "r3")[0]]
    elif case == "element of another source":
        enabled = [parts[0], json.loads(json.dumps(parts[1]))]
        enabled[1]["realisation"]["source"] = "toy_folders"
    elif case == "faulty element":
        enabled = [json.loads(json.dumps(parts[0]))]
        enabled[0]["realisation"]["path"] = "gettsim/standin.py"
    elif case == "unknown commit":
        for reference in release["references"][:3]:
            reference["value"] = f"git:{gettsim_adapter.REPOSITORY_URL}@{'0' * 40}"
    elif case == "no clone":
        repositories = tmp_path / "nowhere"
    else:
        monkeypatch.setattr(gettsim_stages, "TABLE_RENAMES",
                            (gettsim_stages.Rename(standin.revisions["r0"], "test_dfs_wg.csv", "absent.csv"),))
        stage = HOUSING
    rejections = []
    for call in ("open", "model_point_tables"):
        adapter = gettsim_adapter.GettsimAdapter()
        with pytest.raises(Rejection) as raised:
            if call == "open":
                with adapter.open(stage, release, enabled, None, repositories):
                    pass
            else:
                adapter.model_point_tables(stage, release, enabled, None, repositories)
        rejections.append((raised.value.code, raised.value.message, raised.value.change_ids))
    assert rejections[0] == rejections[1] and rejections[0][0] == REFUSALS[case]
    assert list(scratch.iterdir()) == []


def test_a_table_the_operation_cannot_give_raises(standin, monkeypatch, scratch):
    """Elements that leave no table, and a revision state that cannot be restored."""
    deleted = element(split_up(standin, HOUSING, "moved"), table_path("test_dfs_wg.csv"))
    with pytest.raises(RuntimeError, match="leave no table of the stage gettsim_wg"):
        tables_of(standin, HOUSING, standin.release("N", "r0"), [deleted])
    monkeypatch.setattr(gettsim_stages, "TABLE_RENAMES", ())  # r6 has the housing benefit table under its new name
    with pytest.raises(RuntimeError, match="lacks the table gettsim/tests/test_data/test_dfs_wg.csv"):
        tables_of(standin, HOUSING, standin.release("N", "r0"), enabled_changes(standin, "r6"))
    assert list(scratch.iterdir()) == []


def table_bytes(*lines: str) -> bytes:
    return "".join(lines).encode("utf-8")


def test_the_table_is_read_as_the_worker_reads_it(tmp_path):
    """The header is the first row; an empty line and a line of blanks are skipped; the fields are
    read by the positions of the columns the worker reads, a field a row lacks is the empty text,
    and a surplus field is not read. Columns of expected values, columns without a name, and the
    second column of a name are not given. A value is the text that stands in the table."""
    declared = gettsim_stages.STAGES[CHILD_BENEFIT]
    content = table_bytes(
        "\ufeffexpected,jahr,in_ausbildung,p_id,,hh_id,tu_id,alter,arbeitsstunden_w,bruttolohn_m,hh_id\n",
        '"999,5",2010,False,1,x,1,11,2.0,1.5,"3",7\n',
        "\n",
        " \t \n",
        '999,2010.0,FALSE,2,,1,11,,0,3000.25,7\r\n',
        "999,2011,TRUE,3\n",
        "999,2011,TRUE,4,,2,21,10,40,0,7,surplus,fields\n")
    table = gettsim_adapter.model_point_table(declared, content)
    names = ["jahr", "in_ausbildung", "p_id", "hh_id", "tu_id", "alter", "arbeitsstunden_w", "bruttolohn_m"]
    assert table.name == "kindergeld" and table.columns == columns_of(names)
    assert [column.kind for column in table.columns] == ["key", "number", "category", "key", "key", "key", "number",
                                                         "number", "number"]
    assert table.rows == (
        ("kindergeld/1/2010", "2010", "False", "1", "1", "11", "2.0", "1.5", "3"),
        ("kindergeld/2/2010", "2010.0", "FALSE", "2", "1", "11", "", "0", "3000.25"),
        ("kindergeld/3/2011", "2011", "TRUE", "3", "", "", "", "", ""),
        ("kindergeld/4/2011", "2011", "TRUE", "4", "2", "21", "10", "40", "0"))
    # The worker reads the same rows, and its ids are the ids of the table.
    path = tmp_path / declared.file
    path.write_bytes(content)
    read, _ = gettsim_worker.read_table(str(path), {
        "inputs": [[name, name] for name in declared.inputs], "person": "p_id", "year": "jahr", "month": None})
    assert ["kindergeld/%d/%d" % (gettsim_worker.whole(person, "person"), gettsim_worker.whole(year, "year"))
            for person, year in zip(read["p_id"].tolist(), read["jahr"].tolist())] == [row[0] for row in table.rows]
    assert read["hh_id"].tolist()[0] == 1  # the first column of that name, as in the table
    # A name of the first state is looked up under the name the header has.
    renamed = gettsim_adapter.model_point_table(declared, content.replace(b",alter,", b",alter_neu,"),
                                                lambda name: "alter_neu" if name == "alter" else name)
    assert renamed == table


@pytest.mark.parametrize("person, year", [
    (" 2", "2010"), ("+2", "2010"), ("2.", "2010"), ("NA", "2010"), ("", "2010"), ("1.5", "2010"), ("TRUE", "2010"),
    ("1e400", "2010"), ("2", "2010 "), ("2", "2010.5"), ("2", ""), ("2", "nan")])
def test_a_row_without_a_whole_person_or_year_has_no_id(person, year):
    """The row is given as it stands, with the empty text as its id, and the other rows keep theirs."""
    declared = gettsim_stages.STAGES[CHILD_BENEFIT]
    lines = [[{"p_id": person_text, "jahr": year_text}.get(name, "1") for name in declared.read]
             for person_text, year_text in ((person, year), ("3", "2010"))]
    table = gettsim_adapter.model_point_table(
        declared, table_bytes(*(",".join(line) + "\n" for line in (declared.read, *lines))))
    assert table.rows == (("", *lines[0]), ("kindergeld/3/2010", *lines[1]))


def test_a_table_without_a_read_column_or_not_in_utf8_is_refused():
    declared = gettsim_stages.STAGES[CHILD_BENEFIT]
    header = [name for name in declared.read if name != "alter"]
    with pytest.raises(RuntimeError, match="lacks the column alter"):
        gettsim_adapter.model_point_table(declared, table_bytes(",".join(header) + "\n"))
    with pytest.raises(RuntimeError, match="lacks the column"):  # the header is the first line, also an empty one
        gettsim_adapter.model_point_table(declared, table_bytes("\n", ",".join(declared.read) + "\n"))
    with pytest.raises(RuntimeError, match="is not UTF-8"):
        gettsim_adapter.model_point_table(declared, (",".join(declared.read) + "\n").encode("utf-8") + b"\xff\n")


def test_the_kinds_of_the_columns():
    """Keys name a row, a household and a tax unit; categories are ten truth values and the rent
    level; every other column the worker reads is a number; no column is a date."""
    kinds = gettsim_stages.COLUMN_KINDS
    assert {name for name, kind in kinds.items() if kind == "key"} == {"model_point_id", "p_id", "hh_id", "tu_id"}
    assert {name for name, kind in kinds.items() if kind == "category"} == {
        "alleinerziehend", "bewohnt_eigentum_hh", "hat_kinder", "in_ausbildung", "kind", "kindergeld_anspruch",
        "prv_krankenv", "rentner", "selbstständig", "wohnort_ost", "mietstufe"}
    assert set(kinds.values()) == {"key", "category"}
    read = {name for stage in gettsim_stages.STAGES.values() for name in stage.read}
    assert set(kinds) - read == {"model_point_id"}
    for name in ("jahr", "monat", "behinderungsgrad", "alter", "geburtsjahr", "vermögen_hh"):
        assert gettsim_stages.column_kind(name) == "number" and name in read


def folder_bytes(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*"))
            if path.is_file()}


def compared(deltarecon, standin, folder: Path, stage: str, left: str, right: str) -> Path:
    """Run the states ``left`` and ``right`` of ``stage``, each on its own table, and compare them;
    the path of the compare record."""
    sides = []
    for side, name in (("left", left), ("right", right)):
        record = recorded(deltarecon, folder / side, stage, standin.revisions[name])
        sides.append((artifact_reference(folder, folder / side / "response.json"), artifact_reference(folder, record)))
    request = folder / "compare.request.json"
    document = compare_request_document(stage, f"{left}-{right}", *sides, {"per_quantity": {}})
    request.write_bytes(document_bytes(document))
    deltarecon("compare", request)
    assert stored(folder / "compare.result.json")["outcome"] == "compared"
    return folder / "compare.run-record.json"


def test_model_points_and_breakdown_through_deltarecon(standin, deltarecon, tmp_path, monkeypatch):
    """``model-points`` on a recorded run and ``breakdown`` on a comparison of two runs end with
    exit status 0 and write the same bytes twice, and once more without the pinned environment.
    ``r3`` changes the first row of the child benefit table and adds a row."""
    record = compared(deltarecon, standin, tmp_path / "compared", CHILD_BENEFIT, "r2", "r3")
    run = tmp_path / "compared" / "left" / "run-record.json"
    written = []
    for call in ("first", "second", "no-environment"):
        if call == "no-environment":
            monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(tmp_path / "no-environment"))
        (tmp_path / call).mkdir()
        assert deltarecon("model-points", run, "--output", tmp_path / call / "points") == 0
        assert deltarecon("breakdown", record, "--output", tmp_path / call / "breakdown.json") == 0
        written.append(folder_bytes(tmp_path / call))
    assert written[0] == written[1] == written[2]
    assert sorted(written[0]) == ["breakdown.json", "points/kindergeld.csv", "points/model-points.json",
                                  "points/response.json"]
    # Since contract 3.5 a copy of the response of the run stands beside the tables.
    assert written[0]["points/response.json"] == (run.parent / "response.json").read_bytes()
    assert "left_out" not in stored(tmp_path / "first" / "points" / "model-points.json")
    names = read_columns(CHILD_BENEFIT)
    assert written[0]["points/kindergeld.csv"].decode("utf-8").splitlines() == [
        ",".join(["model_point_id", *names]),
        *(",".join([f"kindergeld/{row[2]}/{row[-1]}", *row]) for row in standin.rows(CHILD_BENEFIT, "r2", names))]
    (described,) = stored(tmp_path / "first" / "points" / "model-points.json")["tables"]
    assert described["columns"] == [{"name": column.name, "kind": column.kind} for column in columns_of(names)]
    result = stored(tmp_path / "first" / "breakdown.json")
    assert result["compared"] == 6 and result["added"]["count"] == 1 and result["removed"]["count"] == 0
    assert [(group["quantities"], group["deviating"]) for group in result["groups"]] == [
        (["kindergeld_m_tu_basis"], 3)]  # the household of the changed row
    assert result["differing"] == [{"table": "kindergeld", "attribute": "alter", "points": 1}]


def test_a_breakdown_compares_a_renamed_column_across_the_two_sides(standin, deltarecon, tmp_path):
    """``r4`` renames the rent column in the code and the tables and moves no value: no attribute
    is held by one side alone."""
    record = compared(deltarecon, standin, tmp_path / "compared", RENT, "r3", "r4")
    assert deltarecon("breakdown", record, "--output", tmp_path / "breakdown.json") == 0
    result = stored(tmp_path / "breakdown.json")
    assert (result["compared"], result["groups"], result["differing"]) == (6, [], [])


def test_a_table_the_operation_cannot_give_ends_the_command(standin, deltarecon, tmp_path, monkeypatch, capsys):
    """The stage reads a column the table lacks: both commands end with exit status 2 and write
    nothing."""
    record = recorded(deltarecon, tmp_path / "run", CHILD_BENEFIT, standin.revisions["r0"])
    assert deltarecon("regression", record, "--revision", standin.revisions["r1"], "--output",
                      tmp_path / "regression") == 1
    declared = gettsim_stages.STAGES[CHILD_BENEFIT]
    monkeypatch.setitem(gettsim_stages.STAGES, CHILD_BENEFIT, replace(declared, inputs=(*declared.inputs, "absent")))
    capsys.readouterr()
    assert deltarecon("model-points", record, "--output", tmp_path / "points") == 2
    assert capsys.readouterr().err == (
        "error: the engine cannot give the model point tables of the run run-run: RuntimeError: the table of the "
        "stage gettsim_kindergeld lacks the column absent\n")
    assert deltarecon("breakdown", tmp_path / "regression" / "compare.run-record.json", "--output",
                      tmp_path / "breakdown.json") == 2
    assert "lacks the column absent" in capsys.readouterr().err
    assert not (tmp_path / "points").exists() and not (tmp_path / "breakdown.json").exists()


def test_the_rows_of_a_repeated_model_point_are_left_out(standin, deltarecon, tmp_path):
    """A run of a subset without the repeated pair of person and year succeeds. The operation gives
    the table as it stands; DeltaRecon leaves both rows of the pair out and names them."""
    record = recorded(deltarecon, tmp_path / "subset", CHILD_BENEFIT, "repeated", "--subset", "kindergeld/5/2011")
    response = stored(tmp_path / "subset" / "response.json")
    assert response["outcome"] == "succeeded"
    (table,) = tables_of(standin, CHILD_BENEFIT, response["release"])
    ids = [row[0] for row in table.rows]
    assert ids.count("kindergeld/1/2010") == 2
    assert deltarecon("model-points", record, "--output", tmp_path / "points") == 0
    assert stored(tmp_path / "points" / "model-points.json")["left_out"] == [
        {"table": "kindergeld", "row": number, "rules": [21], "model_point_id": "kindergeld/1/2010"}
        for number, name in enumerate(ids, start=1) if name == "kindergeld/1/2010"]
    with open(tmp_path / "points" / "kindergeld.csv", newline="", encoding="utf-8") as stream:
        _, *rows = csv.reader(stream)
    assert [row[0] for row in rows] == [name for name in ids if name != "kindergeld/1/2010"]


def test_a_row_without_an_id_is_left_out_unless_the_run_holds_its_point(standin, deltarecon, tmp_path, capsys):
    """pandas reads the person `` 2`` as 2, so a state whose table writes it runs; the number format
    refuses it, so the row has no id. A run of a subset without the person has a document that names
    the row as left out; for the full run DeltaRecon misses the model point and writes nothing."""
    clone = copied(standin, tmp_path)
    git(clone, "checkout", "--quiet", "-b", "spelled", standin.revisions["r0"])
    path = clone / table_path("test_dfs_kindergeld.csv")
    header, first, second, *further = path.read_text("utf-8").splitlines()
    fields = second.split(",")
    person = header.split(",").index("p_id")
    assert fields[person] == "2"
    fields[person] = " 2"
    path.write_text("\n".join([header, first, ",".join(fields), *further]) + "\n", "utf-8")
    git(clone, "commit", "--quiet", "--all", "--message", "Write a person with a blank")
    for name, options in (("full", ()), ("subset", ("--subset", "kindergeld/5/2011"))):
        request = tmp_path / name / "request.json"
        assert deltarecon("request", "--revision", "spelled", "--stage", CHILD_BENEFIT, "--label", "N", "--run-id",
                          name, "--output", request, *options, repositories=clone.parent) == 0
        assert deltarecon("run", request, repositories=clone.parent) == 0
    assert "kindergeld/2/2010" in export(tmp_path / "full" / "results.csv")[1]
    assert deltarecon("model-points", tmp_path / "subset" / "run-record.json", "--output", tmp_path / "points",
                      repositories=clone.parent) == 0
    assert stored(tmp_path / "points" / "model-points.json")["left_out"] == [
        {"table": "kindergeld", "row": 2, "rules": [21]}]
    capsys.readouterr()
    assert deltarecon("model-points", tmp_path / "full" / "run-record.json", "--output", tmp_path / "none",
                      repositories=clone.parent) == 2
    assert "lacks the model point kindergeld/2/2010 of the run" in capsys.readouterr().err
    assert not (tmp_path / "none").exists()


# --- release identities ----------------------------------------------------------------------


def test_the_declarations_of_the_adapter():
    adapter = gettsim_adapter.GettsimAdapter
    assert adapter.realisations == frozenset({"revision", "revision_element"})
    assert callable(adapter.revision_files)
    assert callable(adapter.model_point_tables)
    assert adapter.determines == frozenset({"code_state", "parameter_set", "input_data"})
    assert adapter.holdable == {"input_data": frozenset({"data"})}
    assert list(adapter.stages) == STAGES
    for stage, declaration in adapter.stages.items():
        assert re.fullmatch(r"[a-z][a-z0-9_]*", stage)
        assert (declaration.domain_reference.id, declaration.domain_reference.version) == (
            f"deltarecon-agent/{stage}", "1")
        assert declaration.quantities == gettsim_stages.STAGES[stage].targets
    assert re.fullmatch(r"[a-z][a-z0-9_]*", gettsim_adapter.GettsimSession.time_basis)
    assert adapter(4).repositories_folder("elsewhere") == Path("elsewhere")
    assert adapter().repositories_folder(None) == gettsim_adapter.REPOSITORIES


def test_release_identities_name_the_state_the_table_and_the_environment(standin):
    adapter = gettsim_adapter.GettsimAdapter(1)
    first, last = standin.release("N", "r0"), standin.release("N", "r8")
    # A revision is named as Git reads it; the identity holds the full hash.
    for name in ("main", standin.revisions["r8"], standin.revisions["r8"][:12], "main~0"):
        assert adapter.describe(CHILD_BENEFIT, "N", name, {}, standin.repositories) == last
    assert adapter.describe(CHILD_BENEFIT, "N", "main", {}, standin.repositories,
                           standin.revisions["r0"]) == standin.release("N", "r8", "r0")
    assert standin.engine_version.startswith("gettsim-adapter 1, Python ")
    # The input revision and the state after a revision are read whatever ``engine_version`` is named.
    recorded_elsewhere = standin.release("N", "r8", "r0")
    recorded_elsewhere["references"][3]["value"] = "some other version"
    assert adapter.input_revision(recorded_elsewhere) == standin.revisions["r0"]
    assert adapter.state_release(recorded_elsewhere, None, frozenset(), standin.repositories) == \
        standin.release("N", "r8", "r0")
    # Only the three references that name the two commits are read: an identity without an
    # ``engine_version`` and with a kind the adapter does not record is read as well.
    recorded_otherwise = standin.release("N", "r8", "r0")
    recorded_otherwise["references"][3] = {"kind": "tariff", "value": "x"}
    assert adapter.input_revision(recorded_otherwise) == standin.revisions["r0"]
    assert adapter.state_release(recorded_otherwise, None, frozenset(), standin.repositories) == \
        standin.release("N", "r8", "r0")
    assert adapter.history(recorded_otherwise, recorded_otherwise, standin.repositories).revisions == ()
    assert adapter.state_release(first, standin.revisions["r3"], frozenset(), standin.repositories) == \
        standin.release("N", "r3")
    assert adapter.state_release(first, standin.revisions["r3"], frozenset({"input_data"}),
                                standin.repositories) == standin.release("N", "r3", "r0")
    adapter.resolve(CHILD_BENEFIT, standin.release("N", "r8", "r0"), standin.repositories)


# --- the texts and the modules ----------------------------------------------------------------


def test_the_domain_text_holds_what_the_stage_lists_hold(real_renames):
    """``DOMAIN.md`` names, per stage, the table and every quantity with its unit, in export order;
    and the time basis, the renames and the units."""
    text = (CORE / "DOMAIN.md").read_text("utf-8")
    sections = re.split(r"^### `deltarecon-agent/(gettsim_[a-z0-9_]+)`, version 1$", text, flags=re.MULTILINE)
    assert sections[1::2] == STAGES
    for stage, section in zip(sections[1::2], sections[2::2]):
        declared = gettsim_stages.STAGES[stage]
        rows = re.findall(r"^\| (\d+) \| `([^`]+)` \| `([^`]+)` \|", section, flags=re.MULTILINE)
        assert [(name, unit) for _, name, unit in rows] == declared.quantities, stage
        assert [int(number) for number, _, _ in rows] == list(range(1, len(rows) + 1))
        assert f"Table `{declared.file}`" in section
        listed = re.search(r"Overriding columns?: ([^.]*)\.|(No overriding column)", " ".join(section.split()))
        named = re.findall(r"`([^`]+)`", listed.group(1) or "") if listed else None
        assert named == list(declared.overriding), stage
    head = sections[0]
    assert f"| `{gettsim_stages.TIME_BASIS}` |" in head
    assert len(real_renames) == 3
    for rename in real_renames:
        assert f"| `{rename.revision}` | `{rename.old}` | `{rename.new}` |" in head
    for unit in set(gettsim_stages.UNITS.values()):
        assert f"| `{unit}` |" in head


def test_the_domain_text_holds_the_kinds_of_the_columns():
    """``DOMAIN.md`` names the key and the category columns of a model point table as the stage
    lists declare them, and every other column a number."""
    text = (CORE / "DOMAIN.md").read_text("utf-8")
    section = text.split("\n## Model point tables\n", 1)[1].split("\n## ", 1)[0]
    rows = dict(re.findall(r"^\| `(key|category|number)` \| (.+) \|$", section, flags=re.MULTILINE))
    assert sorted(rows) == ["category", "key", "number"]
    for kind in ("key", "category"):
        assert re.findall(r"`([^`]+)`", rows[kind]) == [
            name for name, declared in gettsim_stages.COLUMN_KINDS.items() if declared == kind], kind
    assert rows["number"].startswith("every other column")


def imported_modules(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, ast.unparse(node)
            found.add(node.module)
    return found


def test_the_modules_import_what_they_say():
    """The adapter imports the protocol module of DeltaRecon, the stage lists, the shared module
    ``git_core`` and the standard library; the stage lists the standard library alone; the fetch
    script and the build script the standard library and the shared module that does their work; the
    worker the standard library, pandas, PyYAML and the core. None imports the agent."""
    standard = set(sys.stdlib_module_names) | {"__future__"}
    assert imported_modules(CORE / "gettsim_adapter.py") - standard == {
        "degelmann.deltarecon.protocol", "gettsim_stages", "git_core"}
    for name, shared in (("gettsim_stages.py", set()), ("fetch.py", {"clone_fetch"}),
                         ("build_environment.py", {"environment_build"})):
        assert imported_modules(CORE / name) - standard == shared, name
    assert imported_modules(CORE / "gettsim_worker.py") - standard == {"pandas", "yaml", "gettsim"}
