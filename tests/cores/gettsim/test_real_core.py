"""The GETTSIM adapter on the real core: the clipped clone under ``repositories/`` and the
pinned environment under ``environments/``.

    uv run pytest -m real_core

Every test here is marked ``real_core`` and deselected by default. The session makes the clone
and builds the environment by script; both scripts do nothing when their work is done. The
fetch script uses the network only when there is no clone: a clipped clone that is there is
accepted without network, and any other folder stops the session with the reason. No file of
the core is part of this repository: the tests read the test modules and the tables of the
first state from the clone and hold the stage lists against them.

The acceptance of the adapter, by test:

- a request and a run of every stage at the first state succeed, and a replay reproduces the
  run: ``test_the_first_state_runs_and_is_replayed``;
- the last state runs on the inputs of the first state, and the comparison of the two runs
  has the outcome ``compared``: ``test_the_last_state_runs_on_the_inputs_of_the_first_state``;
- two runs of one request write the same export, byte for byte:
  ``test_the_first_state_runs_and_is_replayed`` compares the export of the replay.

The acceptance of the model point tables, by test:

- ``model-points`` on the run of every stage at the first state writes 16 tables with 292 rows
  in all, whose ids are those of the responses: ``test_the_model_points_of_the_first_state``;
- ``breakdown`` on the comparison of every stage between the first and the last state ends with
  exit status 0 and writes the same bytes twice; no attribute of a breakdown is pinned:
  ``test_a_breakdown_of_each_comparison_to_the_last_state``.

The acceptance of the search inside a revision, by test:

- the revisions of the development stretch that change what a stage uses, for every stage, are
  those whose files ``revision_files`` gives: ``test_the_classes_of_the_development_stretch``;
- the own child benefit table of a state that repeats pairs of person and year has a document of
  model point tables for a run without them: ``test_the_repeated_rows_of_a_real_table_are_left_out``;
- ``search`` finds the one revision that moves a value on the inputs of the first state, and
  ``isolate`` selects elements of it that reproduce the change and no longer do without any one of
  them or any one of their groups, the elements over all files that share an identifier:
  ``test_a_search_and_an_isolation_name_the_elements_of_the_deviation``.

The acceptance of the elements of a revision, by test:

- ``elements`` splits each revision of the development stretch for ``gettsim_wg``, or refuses
  one without an element: ``test_the_elements_of_the_development_stretch``;
- no element gives the export of the state before a revision, all of them that of the state
  after: ``test_the_empty_and_the_full_set_give_the_states_before_and_after``;
- the code and parameter elements of a revision on the inputs of the first state give the values
  of the state after on them: ``test_code_and_parameters_run_on_the_inputs_of_the_first_state``;
- code and table may stand under different names: ``test_a_rename_in_the_code_alone_or_in_the_table_alone``;
- the elements of all revisions of the development stretch, on the first state, give the last one, and
  two of them give the deviation of ``gettsim_kiz`` over the stretch:
  ``test_the_elements_of_the_whole_stretch_give_the_last_state``.

The acceptance of the case list, by test:

- the walk of ``gettsim_kiz`` over the development stretch, by the commands of the README, gives one
  case, whose one contributing step is ``780bdae``, and the walk result has the hash the committed
  list names. This stage alone gives no list: ``test_the_case_list_of_a_walk_over_the_stretch``;
- a clone made for the committed cases shows no state after the one its cases end at:
  ``test_the_clones_of_the_committed_cases``.
"""
from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import subprocess
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pytest

import gettsim_adapter
import gettsim_stages
from degelmann.deltarecon.__main__ import main
from degelmann.deltarecon.elements import split
from degelmann.deltarecon.protocol import ModelPointFailure, Rejection

CORE = Path(gettsim_adapter.__file__).resolve().parent
sys.path.insert(0, str(CORE.parents[1] / "cases"))
import case_clones
import case_list

pytestmark = pytest.mark.real_core

ENGINE = ["--engine", "gettsim_adapter:GettsimAdapter", "--engine-path", str(CORE)]
FIRST = "1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3"
LAST = "a915aaed9539b6090d61d357af70584210e50d57"
COMMITTED_LIST = CORE.parents[1] / "cases" / "gettsim" / "development.json"
STAGES = list(gettsim_stages.STAGES)
# The last member is the start of the SHA-256 of cores/gettsim/environment/development.lock.
ENGINE_VERSION = ("gettsim-adapter 1, Python 3.8.20, pandas 1.1.4, numpy 1.19.4, networkx 2.5, yaml 5.4.1, "
                  "lock 678c8a0054c4")

# The model points of each table at the first state: 292 rows in all.
MODEL_POINTS = {"alg2": 22, "eltg": 26, "favorability_check": 11, "kindergeld": 31, "kiz": 26, "pensions": 14,
                "prio": 20, "soli": 6, "ssc": 15, "tax_sched": 7, "tax_transfer": 14, "uhv": 7, "ui": 11,
                "vorsorge": 12, "wg": 40, "zve": 30}
# The SHA-256 of the export of each stage at the first state, computed in the pinned
# environment on x86-64 Linux on 2026-12-15. A pinned value is never overwritten to make a
# test pass: a difference means the adapter, the environment or the platform computes otherwise.
EXPORTS = {
    "alg2": "d1aa43a28ffedad89a6ec54dd3590a2b45ba71f1ac90e1057c807ff0d4c668b1",
    "eltg": "e7151d7ae5d1a45cb46887f2a260287727fb448aabda625209b57c592de54577",
    "favorability_check": "b153b49f87bd54a11cdcfc031756963005acfe2f0aa75bc51e0471656895dd78",
    "kindergeld": "a05fd0f9889b6987e4a547f4d8bee4dfe5adc33b543b74121ed37b7abc940586",
    "kiz": "911d8c3c1d227e2af32a52f7f344e10cf066bea384ba1dfbe9163be872562290",
    "pensions": "5c52b6124190c88f05b838a11842ec16c54fff7b4a3aa0fabcc3bfa50b506c86",
    "prio": "55a7364df53147a77f781a96f8e22a958ef2a3a7a15cf8540e5be635d2f85d63",
    "soli": "c911ed7e1d741cde5a6347d8baa45914a6f8976efcf2fa8b8cd2715eed0447ed",
    "ssc": "1b317f4f0bb21c65d18839932708d3d6b1b0217b012939e541cc55b833b5e339",
    "tax_sched": "e907422b52e83f72070dc39dba23e03db3c8436a4286a8d12ec24093373bceda",
    "tax_transfer": "51ee170b12b1ce93d1cec6b391dbc6d3c8d83d9b06f209d820554a9ce84c0588",
    "uhv": "1aa7f3b177016ef8d5d90068fa9b5f0839cdda0387ee52365e7213f1b14b8ec3",
    "ui": "582fbf0a2230979f88a31c7de6d2babb386e285e531323909aa1e523eb181118",
    "vorsorge": "d11ec4679fbc4d2d2ded09b099d7dd0b6bec6398375b98a0e5c68bc7ed6d8256",
    "wg": "eaa3c5897cfb971421486f15558c6074e84baae61b9877fa0d2bd6e4eba42a5a",
    "zve": "de9f34b5825e62777700f04aaa38d837b47875f63744856d0607e16017a67cd2",
}
# The test module of each stage at the first state, its test functions that compute from the
# table, the name of its list of input columns and of its list of targets; ``None`` where the
# module names no such list.
MODULES = {
    "alg2": ("test_arbeitsl_geld_2.py", ("test_alg2",), "INPUT_COLS", "OUT_COLS"),
    "eltg": ("test_elterngeld.py", ("test_eltgeld",), "INPUT_COLS", "OUT_COLS"),
    "favorability_check": ("test_favorability_check.py", ("test_favorability_check",), "INPUT_COLS", "TEST_COLUMNS"),
    "kindergeld": ("test_kindergeld.py", ("test_kindergeld",), "INPUT_COLS", "TEST_COLS"),
    "kiz": ("test_kinderzuschlag.py", ("test_kiz",), "INPUT_COLS", "OUT_COLS"),
    "pensions": ("test_renten_anspr.py", ("test_pension", "test_update_earning_points"), "INPUT_COLS", None),
    "prio": ("test_benefit_checks.py", ("test_benefit_checks",), "INPUT_COLS", "OUT_COLS"),
    "soli": ("test_soli_st.py", ("test_soli_st",), "INPUT_COLS", None),
    "ssc": ("test_soz_vers.py", ("test_soc_ins_contrib",), "INPUT_COLS", "OUT_COLS"),
    "tax_sched": ("test_eink_st.py", ("test_tax_sched",), "INPUT_COLS", "TEST_COLUMNS"),
    "tax_transfer": ("test_tax_transfer.py", ("test_tax_transfer",), None, None),
    "uhv": ("test_unterhalt_vorschuss.py", ("test_uhv",), "INPUT_COLS", "OUT_COLS"),
    "ui": ("test_arbeitsl_geld.py", ("test_ui",), "INPUT_COLS", None),
    "vorsorge": ("test_vorsorge.py", ("test_vorsorge",), "IN_COLS", "TEST_COLS"),
    "wg": ("test_wohngeld.py", ("test_wg",), "INPUT_COLS", "TEST_COLUMN"),
    "zve": ("test_zu_versteuerndes_eink.py", ("test_zve",), "INPUT_COLS", "TEST_COLS"),
}


def stored(path: Path) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


def command(name: str, *arguments) -> int:
    return main([name, *(str(argument) for argument in arguments), *ENGINE])


def at_first_state(path: str) -> str:
    """A file of the first state, read from the clone."""
    git_dir = gettsim_adapter._clone(gettsim_adapter.REPOSITORIES)
    (content,) = gettsim_adapter._blobs(git_dir, [gettsim_adapter._tree(git_dir, FIRST, path)[path][1]])
    return content.decode("utf-8")


@pytest.fixture(scope="session")
def real_core():
    """The clipped clone, which ends at the last state of the development stretch, and the pinned
    environment, by script."""
    for script in ("fetch.py", "build_environment.py"):
        done = subprocess.run([sys.executable, str(CORE / script)], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr


@pytest.fixture(scope="session")
def first_runs(real_core, tmp_path_factory) -> Path:
    """One run of every stage at the first state, in ``<folder>/<table>/first``."""
    folder = tmp_path_factory.mktemp("gettsim-first-state")
    for stage in STAGES:
        request = folder / gettsim_stages.STAGES[stage].table / "first" / "request.json"
        assert command("request", "--revision", FIRST, "--stage", stage, "--label", "first", "--run-id",
                       f"{stage}-first", "--output", request) == 0
        command("run", request)
    return folder


@pytest.fixture(scope="session")
def last_regressions(first_runs, tmp_path_factory) -> Path:
    """The regression of the first run of every stage to the last state, in a folder of its own,
    ``<folder>/<table>``, apart from the regressions a test makes; the folder."""
    folder = tmp_path_factory.mktemp("gettsim-last-regressions")
    for stage in STAGES:
        table = gettsim_stages.STAGES[stage].table
        assert command("regression", first_runs / table / "first" / "run-record.json", "--revision", LAST,
                       "--output", folder / table) in (0, 1), stage
    return folder


@pytest.mark.parametrize("stage", STAGES)
def test_the_first_state_runs_and_is_replayed(first_runs, stage):
    table = gettsim_stages.STAGES[stage].table
    run = first_runs / table / "first"
    response = stored(run / "response.json")
    assert response["outcome"] == "succeeded"
    assert response["release"]["references"] == [
        {"kind": kind, "value": f"git:https://github.com/ttsim-dev/gettsim@{FIRST}"}
        for kind in ("code_state", "parameter_set", "input_data")] + [
        {"kind": "engine_version", "value": ENGINE_VERSION}]
    assert response["quantities"] == [{"name": name, "unit": unit}
                                      for name, unit in gettsim_stages.STAGES[stage].quantities]
    # One model point per row of the table, with the one period of its year.
    assert len(response["model_points"]) == response["export"]["data_rows"] == MODEL_POINTS[table]
    for model_point in response["model_points"]:
        name, _person, year = model_point["model_point_id"].split("/")
        assert name == table and model_point["first_period"] == model_point["last_period"] == int(year)
    assert response["export"]["artifact"]["sha256"] == EXPORTS[table]
    assert len(stored(run / "run-record.json")["parameters"]) == 3345  # the leaves of the 13 YAML files
    # The replay runs the request again: reproduced, and the same export byte for byte.
    assert command("replay", run / "run-record.json") == 0
    assert stored(run / "replay-record.json")["outcome"] == "reproduced_exactly"
    assert (run / "replay" / "results.csv").read_bytes() == (run / "results.csv").read_bytes()
    assert hashlib.sha256((run / "results.csv").read_bytes()).hexdigest() == EXPORTS[table]


def test_the_tables_of_the_first_state_hold_292_model_points(first_runs):
    assert sum(MODEL_POINTS.values()) == 292
    assert sum(len(stored(first_runs / table / "first" / "response.json")["model_points"])
               for table in MODEL_POINTS) == 292


@pytest.mark.parametrize("stage", STAGES)
def test_the_last_state_runs_on_the_inputs_of_the_first_state(first_runs, stage):
    """The regression names the last state as code and parameters and the first state as input
    data. The two ends of the stretch differ in five values of one table and one year."""
    table = gettsim_stages.STAGES[stage].table
    folder = first_runs / table
    status = command("regression", folder / "first" / "run-record.json", "--revision", LAST, "--output",
                     folder / "regression")
    request = stored(folder / "regression" / "run" / "request.json")
    assert [reference["value"].rsplit("@", 1)[-1] for reference in request["release"]["references"][:3]] == [
        LAST, LAST, FIRST]
    assert stored(folder / "regression" / "run" / "response.json")["outcome"] == "succeeded"
    compared = stored(folder / "regression" / "compare.result.json")
    assert compared["outcome"] == "compared"
    assert compared["added"] == compared["removed"] == []
    if table == "kiz":
        assert status == 1
        assert sorted(compared["deviating_model_points"]) == [f"kiz/{person}/2006" for person in (10, 11, 12, 8, 9)]
    else:
        assert status == 0 and compared["deviating_model_points"] == []


def test_the_model_points_of_the_first_state(first_runs, tmp_path):
    """``model-points`` on the run of every stage at the first state: one table per stage, its
    first column the ids of the response, its further columns those the stage reads, each with
    its declared kind. 292 rows and 257 further columns in all."""
    rows = columns = 0
    for stage in STAGES:
        declared = gettsim_stages.STAGES[stage]
        run, output = first_runs / declared.table / "first", tmp_path / declared.table
        assert command("model-points", run / "run-record.json", "--output", output) == 0
        (described,) = stored(output / "model-points.json")["tables"]
        with open(output / described["data"]["path"], newline="", encoding="utf-8") as stream:
            header, *lines = list(csv.reader(stream))
        assert described["name"] == declared.table and described["data"]["path"] == f"{declared.table}.csv"
        assert header == [column["name"] for column in described["columns"]]
        assert header[0] == "model_point_id" and sorted(header[1:]) == sorted(declared.read)
        assert [column["kind"] for column in described["columns"]] == [gettsim_stages.column_kind(name)
                                                                       for name in header]
        ids = [point["model_point_id"] for point in stored(run / "response.json")["model_points"]]
        assert sorted(line[0] for line in lines) == sorted(ids) and len(lines) == MODEL_POINTS[declared.table]
        rows, columns = rows + len(lines), columns + len(header) - 1
    assert (rows, columns) == (292, 257)


def test_a_breakdown_of_each_comparison_to_the_last_state(last_regressions, tmp_path):
    """``breakdown`` on the comparison of every stage between the first and the last state, twice:
    exit status 0 and the same bytes. What the breakdown says is not pinned."""
    for stage in STAGES:
        table = gettsim_stages.STAGES[stage].table
        record = last_regressions / table / "compare.run-record.json"
        written = []
        for call in ("first", "second"):
            output = tmp_path / f"{table}-{call}.breakdown.json"
            assert command("breakdown", record, "--output", output) == 0, stage
            written.append(output.read_bytes())
        assert written[0] == written[1], stage


@pytest.mark.parametrize("stage", ["gettsim_wg", "gettsim_kindergeld", "gettsim_alg2"])
def test_the_last_state_runs_on_its_own_tables(real_core, tmp_path, stage):
    """The table of the last state is read under its file name and its header of that state."""
    request = tmp_path / "last" / "request.json"
    assert command("request", "--revision", LAST, "--stage", stage, "--label", "last", "--run-id", "last",
                   "--output", request) == 0
    assert command("run", request) == 0
    response = stored(tmp_path / "last" / "response.json")
    assert [quantity["name"] for quantity in response["quantities"]] == list(gettsim_stages.STAGES[stage].targets)


def test_every_state_of_the_stretch_can_be_restored(real_core):
    """Each of the 36 states holds the package of the core and, for every stage, the table under
    the name the state gives it, and the clone holds the content of all of them: with the table
    of the first state, as a walk holds it, and with the state's own."""
    adapter = gettsim_adapter.GettsimAdapter(1)
    repositories = adapter.repositories_folder(None)
    first = adapter.describe(STAGES[0], "first", FIRST, {}, repositories)
    history = adapter.history(first, adapter.describe(STAGES[0], "last", LAST, {}, repositories), repositories)
    for state in [FIRST, *(revision.id for revision in history.revisions)]:
        for hold in (frozenset({"input_data"}), frozenset()):
            release = adapter.state_release(first, state, hold, repositories)
            for stage in STAGES:
                adapter.resolve(stage, release, repositories)  # raises when the state cannot be restored


def test_the_history_of_the_development_stretch(real_core):
    adapter = gettsim_adapter.GettsimAdapter(1)
    repositories = adapter.repositories_folder(None)
    first = adapter.describe(STAGES[0], "first", FIRST, {}, repositories)
    last = adapter.describe(STAGES[0], "last", LAST[:7], {}, repositories)
    history = adapter.history(first, last, repositories)
    ids = [revision.id for revision in history.revisions]
    assert (history.source, history.older, history.newer) == ("git", FIRST, LAST)
    assert len(ids) == len(set(ids)) == 35 and ids[-1] == LAST
    renames = gettsim_stages.COLUMN_RENAMES + gettsim_stages.TABLE_RENAMES
    assert [ids.index(rename.revision) for rename in renames] == [17, 29, 13]
    classes = {revision.id[:7]: sorted(revision.classes) for revision in history.revisions}
    assert classes["478b27a"] == ["parameter"] and classes["a915aae"] == ["code"]
    assert classes["7e9a386"] == ["code", "data"] and classes["28b4dc8"] == []
    assert history.revisions[0].message.startswith("Fix CI (#250)\n")


# The revisions of the development stretch that change the table of a stage, of the six that touch
# a table; the stages that are not named have none.
TABLE_REVISIONS = {
    "gettsim_alg2": ["7e9a386"], "gettsim_favorability_check": ["aac3c3a"],
    "gettsim_kindergeld": ["dde93b2", "aac3c3a", "3afe537"], "gettsim_kiz": ["780bdae", "7e9a386"],
    "gettsim_tax_transfer": ["7e9a386"], "gettsim_wg": ["1685e7b", "7e9a386"],
}


def test_the_classes_of_the_development_stretch(real_core):
    """``stage_classes`` for every stage: the classes of the files ``revision_files`` gives, revision by
    revision, and the revisions that change its table. 27 revisions change something a stage uses."""
    adapter = gettsim_adapter.GettsimAdapter(1)
    repositories = adapter.repositories_folder(None)
    first, last = (adapter.describe(STAGES[0], "x", revision, {}, repositories) for revision in (FIRST, LAST))
    revisions = [revision.id for revision in adapter.history(first, last, repositories).revisions]
    for stage in STAGES:
        classes = adapter.stage_classes(stage, first, last, repositories)
        files = {revision: {file.change_class for file in adapter.revision_files(stage, revision, repositories).files}
                 for revision in revisions}
        assert classes == {revision: found for revision, found in files.items() if found}, stage
        assert len(classes) == 27
        assert [revision[:7] for revision in revisions if "data" in classes.get(revision, ())] == TABLE_REVISIONS.get(
            stage, []), stage


def test_the_repeated_rows_of_a_real_table_are_left_out(real_core, tmp_path):
    """``fbdb158`` holds three pairs of person and year more than once in the child benefit table, in 7
    of its 34 rows. A run on it without these pairs succeeds, and ``model-points`` names the 7 rows."""
    request, output = tmp_path / "run" / "request.json", tmp_path / "points"
    assert command("request", "--revision", "fbdb158", "--stage", "gettsim_kindergeld", "--label", "own", "--run-id",
                   "own", "--output", request, "--subset", "kindergeld/1/2019") == 0
    assert command("run", request) == 0
    assert command("model-points", tmp_path / "run" / "run-record.json", "--output", output) == 0
    left_out = stored(output / "model-points.json")["left_out"]
    assert Counter(row["model_point_id"] for row in left_out) == {
        "kindergeld/24/2013": 2, "kindergeld/10/2020": 2, "kindergeld/11/2021": 3}
    assert {(row["table"], *row["rules"]) for row in left_out} == {("kindergeld", 21)}
    with open(output / "kindergeld.csv", newline="", encoding="utf-8") as stream:
        assert len(list(csv.reader(stream))) == 1 + 34 - 7


# --- the elements of a revision ------------------------------------------------------------

# The revisions of the development stretch that yield no element for the stage gettsim_wg.
WITHOUT_ELEMENTS = ("28b4dc8", "1d556b9", "7dc5480", "f0384e3", "0db654d", "fbdb158", "6f33590", "c2de196")


def stretch(adapter) -> list[str]:
    """The 35 revisions of the development stretch, oldest first."""
    repositories = adapter.repositories_folder(None)
    first, last = (adapter.describe(STAGES[0], "x", revision, {}, repositories) for revision in (FIRST, LAST))
    return [revision.id for revision in adapter.history(first, last, repositories).revisions]


def outcomes(stage: str, release: dict, enabled: list[dict]) -> dict:
    """The periods or the failure message of each model point of the state."""
    adapter = gettsim_adapter.GettsimAdapter(1)
    found = {}
    with adapter.open(stage, release, enabled, None, adapter.repositories_folder(None)) as session:
        for model_point in session.model_point_ids():
            try:
                found[model_point] = session.project(model_point)
            except ModelPointFailure as failure:
                found[model_point] = str(failure)
    return found


def test_the_elements_of_the_development_stretch(real_core, tmp_path, capsys):
    """``elements`` on each revision with the stage ``gettsim_wg``: 128 elements in 27 revisions,
    and a usage error for the other 8. Over the tables of all stages the revisions change 11 hunks."""
    adapter = gettsim_adapter.GettsimAdapter(1)
    revisions = stretch(adapter)
    counts, data, refused = Counter(), Counter(), []
    for before, revision in zip([FIRST, *revisions], revisions):
        output = tmp_path / f"{revision}.json"
        status = command("elements", "--revision", revision, "--stage", "gettsim_wg", "--label", "before",
                         "--output", output)
        out, error = capsys.readouterr()
        if status == 2:
            assert f"error: the revision {revision} yields no element" in error and not output.exists()
            refused.append(revision[:7])
            continue
        assert status == 0, out + error
        manifest = stored(output)
        assert manifest["manifest_id"] == f"elements-{before}-{revision}"
        counts.update(change["class"] for change in manifest["changes"])
        data.update(revision[:7] for change in manifest["changes"] if change["class"] == "data")
    assert refused == list(WITHOUT_ELEMENTS) and len(revisions) - len(refused) == 27
    assert counts == {"code": 82, "parameter": 43, "data": 3} and data == {"1685e7b": 2, "7e9a386": 1}
    # The tables of all stages: each path once, whatever stage it is the table of.
    repositories, hunks = adapter.repositories_folder(None), {}
    for revision in revisions:
        for stage in STAGES:
            for change in split(adapter.revision_files(stage, revision, repositories)):
                if change["class"] == "data":
                    hunks[change["id"]] = stage
    assert len(hunks) == 11


@pytest.mark.parametrize("revision, stage", [("780bdae", "gettsim_kiz"), ("aac3c3a", "gettsim_favorability_check"),
                                             ("1685e7b", "gettsim_wg"), ("7e9a386", "gettsim_wg")])
def test_the_empty_and_the_full_set_give_the_states_before_and_after(real_core, tmp_path, revision, stage):
    """The elements on the state before the revision: none of them gives its export, all of them
    the export of the state after."""
    exports = {}
    output = tmp_path / "elements.json"
    assert command("elements", "--revision", revision, "--stage", stage, "--label", "before", "--output", output) == 0
    manifest = stored(output)
    before, after = manifest["manifest_id"].removeprefix("elements-").split("-")
    for name, state, enabled in (("none", before, []), ("all", before, [c["id"] for c in manifest["changes"]]),
                                 ("before", before, None), ("after", after, None)):
        request = tmp_path / name / "request.json"
        request.parent.mkdir()
        options = []
        if enabled is not None:
            (tmp_path / name / "elements.json").write_bytes(output.read_bytes())
            options = ["--manifest", tmp_path / name / "elements.json", *(["--enable", *enabled] if enabled else [])]
        assert command("request", "--revision", state, "--stage", stage, "--label", "before", "--run-id", name,
                       "--output", request, *options) == 0
        assert command("run", request) == 0
        exports[name] = (tmp_path / name / "results.csv").read_bytes()
    assert exports["none"] == exports["before"] and exports["all"] == exports["after"]
    if revision in ("780bdae", "1685e7b"):
        assert exports["before"] != exports["after"]


@pytest.mark.parametrize("revision, stage", [("780bdae", "gettsim_kiz"), ("aac3c3a", "gettsim_kindergeld")])
def test_code_and_parameters_run_on_the_inputs_of_the_first_state(real_core, revision, stage):
    """The code and parameter elements on the state before the revision with the table of the first
    state give the values of the state after on that table. ``780bdae`` changes five values there.
    The table element of ``aac3c3a`` does not apply: its table before is not the one of the first state."""
    adapter = gettsim_adapter.GettsimAdapter(1)
    repositories = adapter.repositories_folder(None)
    files = adapter.revision_files(stage, revision, repositories)
    changes = split(files)
    first = adapter.describe(stage, "first", FIRST, {}, repositories)
    base, state_after = (adapter.state_release(first, state, frozenset({"input_data"}), repositories)
                         for state in (files.before, files.revision))
    enabled = [change for change in changes if change["class"] in ("code", "parameter")]
    assert len(enabled) == 10
    values, before, after = (outcomes(stage, release, chosen)
                             for release, chosen in ((base, enabled), (base, []), (state_after, [])))
    assert values == after
    changed = [model_point for model_point in after if after[model_point] != before[model_point]]
    assert len(changed) == (5 if revision == "780bdae" else 0)
    if revision == "aac3c3a":
        (table,) = [change for change in changes if change["class"] == "data"]
        with pytest.raises(Rejection) as raised:
            outcomes(stage, base, [table])
        assert (raised.value.code, raised.value.change_ids) == ("invalid_manifest", [table["id"]])


def test_a_search_and_an_isolation_name_the_elements_of_the_deviation(first_runs, last_regressions, tmp_path):
    """The five values of ``gettsim_kiz`` that differ between the two ends of the stretch come from
    ``780bdae`` alone. Of its ten elements of code and parameters two are selected, the parameters it
    replaces and the code that reads them; its table element is left out, because the search holds the
    table. A parameter it renames is one element of the parameters and two of the code: none of the three
    can be left out alone, but together they move no value and are left out. Most subsets fail in the
    core: they are parts of one change. The search runs 7 states where a walk runs 36."""
    records = first_runs / "kiz" / "first" / "run-record.json", last_regressions / "kiz" / "run" / "run-record.json"
    assert command("search", *records, "--output", tmp_path / "search") == 0
    found = stored(tmp_path / "search" / "search.result.json")
    (held,) = found["held"]
    assert held["kind"] == "input_data" and len(held["not_shown"]) == 6
    assert [revision[:7] for revision in held["not_shown_for_stage"]] == TABLE_REVISIONS["gettsim_kiz"]
    assert command("isolate", tmp_path / "search", "--revision", "780bdae", "--output", tmp_path / "isolation") == 0
    result = stored(tmp_path / "isolation" / "isolate.result.json")
    classes = {change["id"]: change["class"] for change in stored(tmp_path / "isolation" / "elements.json")["changes"]}
    assert Counter(classes.values()) == {"code": 7, "parameter": 3, "data": 1}
    (held,) = result["held"]
    assert held["kind"] == "input_data" and [classes[element] for element in held["elements"]] == ["data"]
    assert Counter(classes[element] for element in result["selected"]) == {"code": 1, "parameter": 1}
    assert [entry["element"] for entry in result["without"]] == result["selected"]
    assert not any(entry["reproduces"] for entry in result["without"])
    renamed, kept = result["levels"][3]["units"]  # the first level over all files: five elements in two groups
    assert Counter(classes[element] for element in renamed) == {"code": 2, "parameter": 1}
    assert kept == result["selected"]
    assert result["without_groups"] == [{"elements": kept, "reproduces": False}]  # nothing is left to run
    assert result["counts"]["does_not_apply"] == 0


def test_the_elements_of_the_whole_stretch_give_the_last_state(first_runs, last_regressions, tmp_path):
    """127 elements of 27 revisions on the first state. All of them write the export of the last state, byte
    for byte, and those of code and parameters that of the last state on the table of the first one. So do two
    elements of ``780bdae`` alone, the parameters it replaces and the code that reads them: over the whole
    stretch nothing else moves a value. Neither of the two runs without the other."""
    output, stage = tmp_path / "elements.json", "gettsim_kiz"
    assert command("elements", "--older", FIRST, "--newer", LAST, "--stage", stage, "--label", "first", "--output",
                   output) == 0
    changes = stored(output)["changes"]
    assert Counter(change["class"] for change in changes) == {"code": 82, "parameter": 43, "data": 2}
    assert len({change["realisation"]["revision"] for change in changes}) == 27
    pair = [change["id"] for change in changes if change["id"].startswith("780bdae") and change["id"].endswith(
        (":gettsim/parameters/kinderzuschlag.yaml:3", ":gettsim/transfers/kinderzuschlag/kost_unterk.py:2"))]
    assert len(pair) == 2

    def run(name: str, state: str, enabled=()) -> bytes | None:
        """The export of the elements ``enabled`` on ``state``, ``None`` when the run fails."""
        folder = tmp_path / name
        folder.mkdir()
        (folder / "elements.json").write_bytes(output.read_bytes())
        options = ["--manifest", folder / "elements.json", "--enable", *enabled] if enabled else []
        assert command("request", "--revision", state, "--stage", stage, "--label", "first", "--run-id", name,
                       "--output", folder / "request.json", *options) == 0
        succeeded = command("run", folder / "request.json") == 0
        return (folder / "results.csv").read_bytes() if succeeded else None

    held = (last_regressions / "kiz" / "run" / "results.csv").read_bytes()
    assert held != (first_runs / "kiz" / "first" / "results.csv").read_bytes()
    assert run("all", FIRST, [change["id"] for change in changes]) == run("last", LAST)
    assert run("held", FIRST, [change["id"] for change in changes if change["class"] != "data"]) == held
    assert run("pair", FIRST, pair) == held
    assert [run(f"alone-{number}", FIRST, [element]) for number, element in enumerate(pair)] == [None, None]


def test_a_rename_in_the_code_alone_or_in_the_table_alone(real_core):
    """``7e9a386`` renames a column in the code and in the table of ``gettsim_alg2``. Its code
    elements without the table element, and the table element without them, run on the own table
    of the state before and give its values."""
    adapter = gettsim_adapter.GettsimAdapter(1)
    repositories = adapter.repositories_folder(None)
    files = adapter.revision_files("gettsim_alg2", "7e9a386", repositories)
    changes = split(files)
    code = [change for change in changes if change["class"] == "code"]
    table = [change for change in changes if change["class"] == "data"]
    assert (len(code), len(table), len(changes)) == (17, 1, 18)
    base = adapter.describe("gettsim_alg2", "before", files.before, {}, repositories)
    before = outcomes("gettsim_alg2", base, [])
    assert all(not isinstance(outcome, str) for outcome in before.values())
    assert outcomes("gettsim_alg2", base, code) == before
    assert outcomes("gettsim_alg2", base, table) == before


def assigned(tree: ast.AST, name: str) -> list[str]:
    """The strings the module or the function ``tree`` assigns to ``name``: the elements of a
    list, or the keys of a mapping."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return [ast.literal_eval(element) for element in
                    (node.value.keys if isinstance(node.value, ast.Dict) else node.value.elts)]
    raise AssertionError(f"no assignment to {name}")


def texts(node: ast.AST) -> list[str]:
    """The text constants below ``node``, sorted."""
    return sorted(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))


def numbers(node: ast.AST) -> list:
    """The constants below ``node`` that are no text."""
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and not isinstance(n.value, str)]


def names(node: ast.AST) -> set[str]:
    """The names below ``node``."""
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def methods(node: ast.AST) -> set[str]:
    """The attributes below ``node``: the methods it calls."""
    return {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}


def keywords(function: ast.FunctionDef, callee: str) -> dict[str, ast.expr]:
    """The keyword arguments of the one call of ``callee`` in ``function``."""
    (call,) = [node for node in ast.walk(function)
               if isinstance(node, ast.Call) and getattr(node.func, "id", None) == callee]
    assert not call.args
    return {keyword.arg: keyword.value for keyword in call.keywords}


@pytest.mark.parametrize("stage", STAGES)
def test_the_stage_lists_are_those_of_the_first_state(real_core, stage):
    """What a stage declares is what the test module that reads its table does at the first state:
    the table, the input columns and the targets in their order, the columns it derives, the
    function it replaces, the overriding columns, the policy date, and one target or all per call.
    Only names and constants of the module are compared: column names, a factor, the month
    column, the names of the pandas methods."""
    declared = gettsim_stages.STAGES[stage]
    module, functions, inputs, targets = MODULES[declared.table]
    tree = ast.parse(at_first_state(f"gettsim/tests/{module}"))
    constants = {node.value for node in ast.walk(tree)
                 if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert declared.file in constants
    if declared.table == "tax_transfer":  # this module takes both lists from the configuration of the core
        configuration = ast.parse(at_first_state("gettsim/config.py"))
        assert list(declared.targets) == assigned(configuration, "DEFAULT_TARGETS")
        assert list(declared.inputs) == assigned(configuration, "STANDARD_DATA_TYPES")
    else:
        assert list(declared.inputs) == assigned(tree, inputs)
        if targets is not None:
            assert list(declared.targets) == assigned(tree, targets)
    definitions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    literal_targets = []
    for name in functions:
        function = definitions[name]
        call = keywords(function, "compute_taxes_and_transfers")
        assert set(call) - {"columns_overriding_functions"} == {"data", "params", "functions", "targets"}
        # The overriding columns: a list in the call, or one the function assigns before.
        passed = call.get("columns_overriding_functions")
        if passed is None:
            assert declared.overriding == ()
        else:
            columns = ast.literal_eval(passed) if isinstance(passed, ast.List) else assigned(function, passed.id)
            assert columns == list(declared.overriding)
        # One target per call, or the whole list of the configuration.
        if isinstance(call["targets"], ast.Constant):
            literal_targets.append(call["targets"].value)
        elif declared.calls == "all_targets":
            assert call["targets"].id == "DEFAULT_TARGETS"
        elif targets is None:  # a name the function assigns a text to
            (text,) = [node.value.value for node in ast.walk(function) if isinstance(node, ast.Assign)
                       and isinstance(node.targets[0], ast.Name) and node.targets[0].id == call["targets"].id]
            literal_targets.append(text)
        else:
            assert call["targets"].id in [argument.arg for argument in function.args.args]
        # The policy date: the year, or a text put together from constants, the year and the month.
        date = keywords(function, "set_up_policy_environment")["date"]
        if isinstance(date, ast.Name):
            assert date.id == "year" and declared.date is None
        else:
            assert "".join(part.value if isinstance(part, ast.Constant) else "{%s}" % part.value.id
                           for part in date.values) == declared.date
        # The columns the function adds to the frame before the call: each names the column it
        # sums and the column of the group, the factor if there is one, and the two methods.
        added = [(node.targets[0].slice.value, node.value) for node in ast.walk(function)
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript)
                 and names(node.targets[0].value) == {"df"}]
        assert [name for name, _ in added] == [column.name for column in declared.derived]
        for (_, value), column in zip(added, declared.derived):
            assert texts(value) == sorted([column.of, column.by, "sum"])
            assert numbers(value) == ([column.times] if column.times is not None else [])
            assert methods(value) == {"groupby", "transform"}
        # The functions it replaces: each takes the column it sums and the column of the group.
        replaced = [(node.targets[0].slice.value, node.value.id) for node in ast.walk(function)
                    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript)
                    and names(node.targets[0].value) == {"policy_functions"}]
        assert [name for name, _ in replaced] == [column.name for column in declared.replaced]
        for (_, replacement), column in zip(replaced, declared.replaced):
            definition = definitions[replacement]
            assert [argument.arg for argument in definition.args.args] == [column.of, column.by]
            assert names(definition) == {column.of, column.by} and methods(definition) == {"groupby", "sum"}
        # The rows of a group are chosen by the year, and by the month where the stage names one.
        (rows,) = [node.value for node in ast.walk(function) if isinstance(node, ast.Assign)
                   and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "year_data"]
        assert texts(rows) == sorted([gettsim_stages.YEAR, *([declared.month] if declared.month else [])])
        assert names(rows) == {"input_data", "year", *(["month"] if declared.month else [])}
    if literal_targets:
        assert literal_targets == list(declared.targets)
    header = next(csv.reader(io.StringIO(at_first_state(f"{gettsim_stages.TABLE_FOLDER}/{declared.file}"))))
    for name in [*declared.inputs, gettsim_stages.PERSON, gettsim_stages.YEAR]:
        assert name in header and unicodedata.normalize("NFC", name) == name
    # No quantity is read from the table: a target is never an input of its own stage.
    assert not set(declared.targets) & set(declared.inputs)


def test_the_case_list_of_a_walk_over_the_stretch(first_runs, tmp_path, monkeypatch):
    """The five values of ``gettsim_kiz`` that ``780bdae`` changes are one quantity in section 1, so they are
    one case, and one more over the merged sections. Nothing else changes a value of the stage: both have the
    one contributing step. A search inside the revision can select ten elements; the eleventh is the table the
    walk holds. All 36 states run, so no boundary moves. The committed list names the hash of the same walk; it
    holds for the commit of DeltaRecon the list names, since a new contract writes other bytes."""
    walks, output = tmp_path / "walks", tmp_path / "list.json"
    folder, recorded = walks / "gettsim_kiz", first_runs / "kiz" / "first" / "run-record.json"
    assert command("regression", recorded, "--revision", LAST, "--label", "last", "--output", folder / "last") == 1
    assert command("walk", recorded, folder / "last" / "run" / "run-record.json", "--output", folder / "walk") == 0
    # The list names a commit of this repository, whose working tree may hold changes during a test.
    monkeypatch.setattr(case_list, "agent_commit", lambda name: "0" * 40)
    with pytest.raises(SystemExit, match="missing the walks.*gettsim_alg2"):
        case_list.main(["gettsim", "development", *ENGINE, "--walks", str(walks), "--output", str(output)])
    assert not output.exists()
    adapter = gettsim_adapter.GettsimAdapter(1)
    repositories = adapter.repositories_folder(None)
    clone = repositories / "gettsim"
    rule = case_list.cut_rule.load_rule(case_list.cut_rule.RULE)["gettsim"]
    states = case_list.cut_rule.chain(clone, "gettsim", "development", rule["development"])
    sections = case_list.cut_rule.sections(len(states) - 1, rule["target_length"])
    walk = case_list.read_walk(folder, states, adapter, repositories)
    stage, (case,), (merged,) = case_list.stage_cases(walk, sections, "gettsim/development", states, clone)
    assert (stage["did_not_run"], stage["moves"], stage["dropped"]) == ([], [], [])
    assert (case["older"], merged["newer"]) == ({"state": 0, "commit": FIRST}, {"state": 35, "commit": LAST})
    assert case["newer"]["state"] == sections[0][1]
    for entry in (case, merged):
        assert entry["quantity"] == "kinderzuschlag_m_vorläufig"
        assert entry["deviating_model_points"] == entry["deviating_coordinates"] == 5
        assert entry["added_coordinates"] == entry["removed_coordinates"] == 0
        (step,) = entry["contributing_steps"]
        assert [revision[:7] for revision in step["revisions"]] == ["780bdae"]
        assert step["sum"] == entry["sum"] and step["absolute_sum"] == entry["absolute_sum"]
        assert [carried["elements"] for carried in entry["features"]["contributing_revisions"]] == [10]
    assert [revision[:7] for revision in merged["not_shown"]] == TABLE_REVISIONS["gettsim_kiz"]
    committed = stored(COMMITTED_LIST)
    (walked,) = [entry for entry in committed["stages"] if entry["stage"] == "gettsim_kiz"]
    if committed["deltarecon_commit"] == case_list.deltarecon_commit():
        assert stage["walk_result_sha256"] == walked["walk_result_sha256"]


def test_the_clones_of_the_committed_cases(real_core, tmp_path, capsys):
    """One clone per state at which a committed case ends. Git shows that state and no later one of the
    stretch, nor one of the next stretch, although it may fetch what a clone lacks. A second call accepts
    the clones."""
    committed = stored(COMMITTED_LIST)
    ends = {case["newer"]["state"]: case["newer"]["commit"] for case in (*committed["cases"], *committed["merged"])}
    for word in ("made", "accepted"):
        assert case_clones.main([str(COMMITTED_LIST), "--clones", str(tmp_path)]) == 0
        assert capsys.readouterr().out.count(f"{word} {tmp_path}") == len(ends) > 0
    states = [FIRST, *stretch(gettsim_adapter.GettsimAdapter(1))]
    held_back = case_clones.cut_rule.load_rule(case_clones.cut_rule.RULE)["gettsim"]["measurement"]["last"]
    for number, commit in ends.items():
        def shown(state: str) -> bool:
            done = subprocess.run(["git", "-C", str(tmp_path / "gettsim" / commit), "show", "--stat", state],
                                  capture_output=True)
            return done.returncode == 0

        assert states[number] == commit and all(shown(state) for state in states[:number + 1])
        assert not any(shown(state) for state in (*states[number + 1:], held_back))
