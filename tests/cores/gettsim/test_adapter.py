"""The GETTSIM adapter on the stand-in history of ``conftest.py``.

The behaviours of the adapter, each with the tests that hold it:

- a run at the first state: ``test_every_stage_runs_at_the_first_state``
- renamed names: ``test_a_later_state_runs_on_the_inputs_of_the_first_state``,
  ``test_a_later_state_runs_on_its_own_tables``, ``test_without_the_renames_a_later_state_fails``
- held inputs: ``test_a_walk_holds_the_inputs_while_code_and_parameters_move``,
  ``test_the_table_is_held_or_moves_with_the_revisions``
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
"""
from __future__ import annotations

import ast
import csv
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import gettsim_adapter
import gettsim_stages
import gettsim_worker
from degelmann.deltarecon.documents import CHANGES_SCHEMA, document_bytes, schema_errors
from degelmann.deltarecon.protocol import Rejection, UsageError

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
    # The table is held, and the four revisions that touch tables are named as not shown.
    assert result["held"] == [{"kind": "input_data", "classes": ["data"],
                               "not_shown": [standin.revisions[name] for name in ("r3", "r4", "r5", "r6")]}]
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


# --- release identities ----------------------------------------------------------------------


def test_the_declarations_of_the_adapter():
    adapter = gettsim_adapter.GettsimAdapter
    assert adapter.realisations == frozenset({"revision"})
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
    """The adapter imports the protocol module of DeltaRecon, the stage lists and the standard
    library; the stage lists, the fetch script and the build script the standard library alone;
    the worker the standard library, pandas, PyYAML and the core. None imports the agent."""
    standard = set(sys.stdlib_module_names) | {"__future__"}
    assert imported_modules(CORE / "gettsim_adapter.py") - standard == {"degelmann.deltarecon.protocol",
                                                                       "gettsim_stages"}
    for name in ("gettsim_stages.py", "fetch.py", "build_environment.py"):
        assert imported_modules(CORE / name) <= standard, name
    assert imported_modules(CORE / "gettsim_worker.py") - standard == {"pandas", "yaml", "gettsim"}
