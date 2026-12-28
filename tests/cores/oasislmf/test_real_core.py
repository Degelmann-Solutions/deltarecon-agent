"""The OasisLMF adapter on the real core: the clipped clone under ``repositories/`` and the pinned
environment under ``environments/``.

    uv run pytest -m real_core tests/cores/oasislmf

Every test here is marked ``real_core`` and deselected by default. The session makes the clone and
builds the environment by script; both scripts do nothing when their work is done, and use the
network only when there is no clone or no environment. No file of the core is part of this
repository: the tests read the input files of the first state from the clone and hold the stage lists
and ``DOMAIN.md`` against them. The tests run all stages four times, twice at each end of the
development stretch, which takes about 25 minutes on 24 threads. No walk is made.

The acceptance of the adapter, by test:

- every stage runs at the first state, with the numbers of test folders and model points that were
  decided and with the values computed before the adapter was finished: ``test_a_stage_runs_at_the_first_state``;
- the last state, on the inputs of the first one, deviates from it at 29 model points and no other, all in
  ``loss_il``: ``test_the_last_state_deviates_where_the_acceptance_list_says``;
- a replay of each of these runs with another number of processes and without a stored compiled
  function writes the same export, byte for byte: ``test_a_replay_that_compiles_anew_writes_the_same_bytes``;
- ``model-points`` writes the tables of every stage: ``test_the_model_points_of_a_stage``; ``breakdown``
  breaks a comparison down by them: ``test_a_breakdown_names_the_folders_that_deviate``.

What the stage lists and ``DOMAIN.md`` say of the core, by test:

- every test folder of the first state belongs to a stage, fails, or repeats another one:
  ``test_every_test_folder_of_the_first_state_has_its_place``, ``test_the_folders_of_no_stage_cannot_be_computed``;
- the tables give every column that holds more than ``0``: ``test_the_tables_give_every_column_in_use``;
- the amounts, their signs and their order: ``test_the_amounts_are_what_the_domain_text_says``; a location
  with several rows: ``test_every_row_of_a_location_enters_the_calculation``;
- the classes of the 100 revisions of the stretch and their elements: ``test_the_classes_of_the_development_stretch``,
  ``test_the_elements_of_the_development_stretch``; together those of the code give the last state on the
  inputs of the first one: ``test_the_elements_of_the_whole_stretch_give_the_last_state``;
- every state is found on the inputs of the first one, and on its own where it has them:
  ``test_every_state_runs_on_the_inputs_of_the_first_one_and_some_on_their_own``.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

import oasislmf_adapter
import oasislmf_stages
from degelmann.deltarecon.__main__ import main
from degelmann.deltarecon.elements import split
from degelmann.deltarecon.protocol import Rejection
from degelmann.deltarecon.workers import worker_count

pytestmark = pytest.mark.real_core

CORE = Path(oasislmf_adapter.__file__).resolve().parent
ENGINE = ["--engine", "oasislmf_adapter:OasislmfAdapter", "--engine-path", str(CORE)]
FIRST = "75b1b6bc260c21056d6d03cd0f0b5a0bd34b711b"
LAST = "1153de88863b2356a900e1249681a5feb086fc61"
STAGES = oasislmf_stages.STAGES
CONDITIONS = "oasislmf_insurance_conditions"
# The last two members are the start of the SHA-256 of cores/oasislmf/environment/development.lock and of
# the wheel the compiled programs come from.
ENGINE_VERSION = ("oasislmf-adapter 1, Python 3.8.20, numpy 1.20.1, pandas 1.2.2, numba 0.52.0, llvmlite 0.35.0, "
                  "numexpr 2.7.2, lock 3f8430155182, wheel 139e2110a221")

# Of each stage at the first state: test folders, locations, model points; and the rows of its model point
# tables location, account, ri_info and ri_scope.
COUNTS = {
    "oasislmf_insurance": (23, 1276, 2554), "oasislmf_insurance_conditions": (5, 540, 1080),
    "oasislmf_insurance_step": (6, 208, 416), "oasislmf_issues": (6, 148, 296), "oasislmf_issues_direct": (1, 10, 20),
    "oasislmf_reinsurance1": (156, 1036, 2072), "oasislmf_reinsurance1_direct": (1, 2, 4),
    "oasislmf_reinsurance2": (15, 2298, 4596), "oasislmf_todo": (22, 224, 448),
}
ROWS = {
    "oasislmf_insurance": (1276, 666), "oasislmf_insurance_conditions": (780, 31),
    "oasislmf_insurance_step": (208, 482), "oasislmf_issues": (150, 38, 12, 21), "oasislmf_issues_direct": (10, 2),
    "oasislmf_reinsurance1": (1036, 424, 215, 458), "oasislmf_reinsurance1_direct": (2, 1),
    "oasislmf_reinsurance2": (2298, 158, 142, 186), "oasislmf_todo": (224, 85, 59, 90),
}
# The SHA-256 of the export of each stage at the first state, computed in the pinned environment on x86-64
# Linux on 2026-12-23. The values were compared with those a probe outside this repository had computed
# before the adapter was written, and none differs. A pinned value is never overwritten to make a test
# pass: a difference means the adapter, the environment or the platform computes otherwise.
EXPORTS = {
    "oasislmf_insurance": "b07079add7464f9448a9d92408de082081de971a54f4c1f77375aea5159d39d6",
    "oasislmf_insurance_conditions": "817868b8358f98f3a06fa03e0fb9c970cde4dfb82baba4c7f2977396ca70c1b4",
    "oasislmf_insurance_step": "9ad4f83048cb8b44c37fd9e9f8a10ffdc34e9917184635bc725c6ab861ba196c",
    "oasislmf_issues": "25edcef92bd1f44e78d5887b0947f5c31c5410abac3fcb9441a04571e66b9087",
    "oasislmf_issues_direct": "18b18e253f0fe4229e15be582caea602ab575d3702e8654f34d3ef9baba559d8",
    "oasislmf_reinsurance1": "783af8d541462127a11c04688e98a0a6a54e1054c59f472f8ed038c0745c9634",
    "oasislmf_reinsurance1_direct": "b4375cbbb5e47ec6b6100a830af4a227ff08d37d880a558d5bdcc7c9ca565854",
    "oasislmf_reinsurance2": "9b6dcb21da4d322a42b67031f8cdb55780d673046a358da40a3641e89b940a74",
    "oasislmf_todo": "63e799122123b4b5f38b555847cfc1d42c432e1786664ce7a73c572911a02897",
}
# The acceptance list: every model point at which the last state deviates from the first one on the inputs of
# the first one, with loss_il at both. No other quantity and no other model point deviates.
DEVIATIONS = {
    "insurance/units/Q1_all/Q1/58/115/1.0": (25914269.25, 25553672.25),
    "insurance/units/Q1_all/Q1/58/116/1.0": (32095734.75, 32456329.5),
    "insurance/units/Q2_all/Q2/42/83/0.1": (9020000, 4665869.2),
    "insurance/units/Q2_all/Q2/42/83/1.0": (18860885.869999997, 18861087.5),
    "insurance/units/Q2_all/Q2/42/84/0.1": (0, 4354131.11),
    "insurance/units/Q2_all/Q2/42/84/1.0": (18779110.38, 18778912.62),
    "insurance/units/Q2_all/Q2/59/117/0.1": (0, 978101.6799999999),
    "insurance/units/Q2_all/Q2/59/117/1.0": (18877950, 19939192.5),
    "insurance/units/Q2_all/Q2/59/118/0.1": (2470000, 1491898.28),
    "insurance/units/Q2_all/Q2/59/118/1.0": (22482048, 21420805.75),
    "insurance/units/Q3_all/Q3/2/3/1.0": (20348271.38, 20830955),
    "insurance/units/Q3_all/Q3/2/4/1.0": (22241726.62, 21759044.88),
    "insurance/units/Q3_all/Q3/45/89/1.0": (18905420.939999998, 19845439.13),
    "insurance/units/Q3_all/Q3/45/90/1.0": (23024581.62, 22084559.88),
    "insurance/units/Q3_all/Q3/60/119/1.0": (11682222.18, 11467523.379999999),
    "insurance/units/Q3_all/Q3/60/120/1.0": (10557777.88, 10772477.06),
    "insurance/units/Q3_all/Q3/61/121/0.1": (0, 6208555.779999999),
    "insurance/units/Q3_all/Q3/61/121/1.0": (18020133.56, 19756918.5),
    "insurance/units/Q3_all/Q3/61/122/0.1": (0, 6181444.13),
    "insurance/units/Q3_all/Q3/61/122/1.0": (21699866.38, 19963077.5),
    "insurance_conditions/sc1/1/105449/23039853/0.1": (434531.68000000017, 420885.01000000024),
    "insurance_conditions/sc5/1/15/22707/0.1": (150052.47, 147504.13999999998),
    "insurance_conditions/sc5/1/15/22707/1.0": (160419.14, 157832.58000000002),
    "insurance_conditions/sc5/1/15/22771/0.1": (155933.22999999998, 147504.13999999998),
    "insurance_conditions/sc5/1/15/22771/1.0": (166650.58000000002, 157832.58000000002),
    "insurance_conditions/sc5/1/15/22881/0.1": (204560.50000000003, 147504.13999999998),
    "insurance_conditions/sc5/1/15/22881/1.0": (217218.64, 157832.58000000002),
    "insurance_conditions/sc5/1/15/23005/0.1": (150052.47, 147504.13999999998),
    "insurance_conditions/sc5/1/15/23005/1.0": (160419.14, 157832.58000000002),
}
# The exception that ends a call for each folder that belongs to no stage.
RAISED = {
    "insurance/units/fm50": "OasisException", "insurance_conditions/sc2": "ValueError",
    "insurance_conditions/sc3": "ValueError", "insurance_conditions/sc8": "ValueError",
    "insurance_conditions/sc9": "ValueError", "insurance_conditions/sc10": "KeyError",
    "insurance_conditions/sc11": "OasisException", "insurance_conditions/sc12": "OasisException",
    "insurance_conditions/sc13": "OasisException", "todo/big_reins": "IndexError",
}
# The states from which on the stretch lacks folders of a stage, counted from the first state, with the
# number of these folders. The other two stages have their folders at every state.
LACKING = {
    "oasislmf_insurance": (41, 5), "oasislmf_insurance_step": (41, 1), "oasislmf_reinsurance1": (41, 97),
    "oasislmf_reinsurance1_direct": (41, 1), "oasislmf_todo": (41, 22), "oasislmf_issues": (51, 6),
    "oasislmf_issues_direct": (51, 1),
}


def stored(path: Path) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


def table_of(path: Path) -> tuple[list[str], list[list[str]]]:
    with open(path, newline="", encoding="utf-8") as stream:
        header, *rows = csv.reader(stream)
    return header, rows


def amounts(path: Path) -> dict[str, dict[str, float]]:
    """The values of an export: by model point and quantity."""
    header, rows = table_of(path)
    assert header[:2] == ["model_point_id", "period"] and {row[1] for row in rows} == {"1"}
    return {row[0]: dict(zip(header[2:], map(float, row[2:]))) for row in rows}


def command(name: str, *arguments) -> int:
    return main([name, *(str(argument) for argument in arguments), *ENGINE])


def folder_of(model_point: str) -> str:
    return model_point.rsplit("/", 4)[0]


@pytest.fixture(scope="session")
def real_core():
    """The clipped clone, which ends at the last state of the development stretch, and the pinned
    environment, by script. No variable of the caller names another one."""
    for script in ("fetch.py", "build_environment.py"):
        done = subprocess.run([sys.executable, str(CORE / script)], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, raising=False)
        yield


@pytest.fixture(scope="session")
def git_dir(real_core) -> Path:
    return oasislmf_adapter.CORE.clone(oasislmf_adapter.REPOSITORIES)


@pytest.fixture(scope="session")
def first_inputs(git_dir) -> dict[str, dict[str, dict[str, bytes]]]:
    """The input files of the first state, by stage, test folder and name, as a call sees them."""
    return {name: oasislmf_adapter._inputs(git_dir, stage, oasislmf_adapter._locate(git_dir, stage, FIRST, FIRST), {})
            for name, stage in STAGES.items()}


@pytest.fixture(scope="session")
def first_runs(real_core, tmp_path_factory) -> Path:
    """One run of every stage at the first state, in ``<folder>/<stage>``."""
    folder = tmp_path_factory.mktemp("oasislmf-first-state")
    for stage in STAGES:
        request = folder / stage / "request.json"
        assert command("request", "--revision", FIRST, "--stage", stage, "--label", "first", "--run-id",
                       f"{stage}-first", "--output", request) == 0
        command("run", request)
    return folder


@pytest.fixture(scope="session")
def last_regressions(first_runs, tmp_path_factory) -> Path:
    """The regression of the first run of every stage to the last state, in ``<folder>/<stage>``. It holds the
    input data of the first state."""
    folder = tmp_path_factory.mktemp("oasislmf-last-state")
    for stage in STAGES:
        assert command("regression", first_runs / stage / "run-record.json", "--revision", LAST, "--output",
                       folder / stage) in (0, 1), stage
    return folder


def recorded(first_runs: Path, last_regressions: Path) -> dict[str, dict[str, Path]]:
    """The folder of each run, by the end of the stretch and the stage."""
    return {"first": {stage: first_runs / stage for stage in STAGES},
            "last": {stage: last_regressions / stage / "run" for stage in STAGES}}


# --- the acceptance ------------------------------------------------------------------------


@pytest.mark.parametrize("stage", STAGES)
def test_a_stage_runs_at_the_first_state(first_runs, stage):
    run, (folders, locations, points) = first_runs / stage, COUNTS[stage]
    response = stored(run / "response.json")
    assert response["outcome"] == "succeeded"
    assert response["release"]["references"] == [
        {"kind": kind, "value": f"git:https://github.com/OasisLMF/OasisLMF@{FIRST}"}
        for kind in ("code_state", "input_data")] + [{"kind": "engine_version", "value": ENGINE_VERSION}]
    assert response["quantities"] == [
        {"name": name, "unit": "currency of the folder"}
        for name in ("loss_gul", "loss_il", *(["loss_ri"] if STAGES[stage].reinsurance else []))]
    ids = [point["model_point_id"] for point in response["model_points"]]
    assert len(ids) == len(set(ids)) == response["export"]["data_rows"] == points
    assert {(point["first_period"], point["last_period"]) for point in response["model_points"]} == {(1, 1)}
    assert {folder_of(point) for point in ids} == set(STAGES[stage].folders)
    assert len(STAGES[stage].folders) == folders and len({point.rpartition("/")[0] for point in ids}) == locations
    factors = Counter(point.rpartition("/")[2] for point in ids)
    assert factors.pop("1.0") == factors.pop("0.1") == locations
    assert factors == ({"0.5": 2} if stage == "oasislmf_insurance" else {})
    assert response["export"]["artifact"]["sha256"] == EXPORTS[stage]
    assert hashlib.sha256((run / "results.csv").read_bytes()).hexdigest() == EXPORTS[stage]
    assert stored(run / "run-record.json")["parameters"] == []


def test_the_domain_text_holds_the_numbers_of_the_first_state(real_core):
    """The counts ``test_a_stage_runs_at_the_first_state`` holds against the core, as ``DOMAIN.md`` writes them."""
    text = (CORE / "DOMAIN.md").read_text("utf-8")
    sections = re.split(r"^### `deltarecon-agent/(\w+)`, version 1$", text, flags=re.MULTILINE)
    for stage, section in zip(sections[1::2], sections[2::2], strict=True):
        numbers = [re.search(rf"{name}: ([\d,]+)", " ".join(section.split())).group(1).replace(",", "")
                   for name in ("Folders", "Locations", "Model points")]
        assert tuple(map(int, numbers)) == COUNTS[stage], stage
    folders, _, points = map(sum, zip(*COUNTS.values()))
    assert (folders, points) == (235, 11486)
    assert "At the first state the nine stages hold 11,486 model points." in " ".join(text.split())


@pytest.mark.parametrize("stage", STAGES)
def test_the_last_state_deviates_where_the_acceptance_list_says(first_runs, last_regressions, stage):
    folder = last_regressions / stage
    request = stored(folder / "run" / "request.json")
    assert [reference["value"].rpartition("@")[2] for reference in request["release"]["references"][:2]] == [LAST, FIRST]
    assert stored(folder / "run" / "response.json")["outcome"] == "succeeded"
    older, newer = amounts(first_runs / stage / "results.csv"), amounts(folder / "run" / "results.csv")
    assert list(older) == list(newer)
    moved = {(point, name): (value, newer[point][name])
             for point, values in older.items() for name, value in values.items() if value != newer[point][name]}
    expected = {point: values for point, values in DEVIATIONS.items() if folder_of(point) in STAGES[stage].folders}
    assert moved == {(point, "loss_il"): values for point, values in expected.items()}
    compared = stored(folder / "compare.result.json")
    assert compared["outcome"] == "compared" and compared["added"] == compared["removed"] == []
    assert sorted(compared["deviating_model_points"]) == sorted(expected)


def test_the_acceptance_list_has_the_decided_numbers(real_core):
    """The deviating model points at 1.0 and at 0.1, by test folder; every one belongs to a stage."""
    counts = Counter((folder_of(point), point.rpartition("/")[2]) for point in DEVIATIONS)
    assert counts == {
        ("insurance/units/Q1_all", "1.0"): 2, ("insurance/units/Q2_all", "1.0"): 4, ("insurance/units/Q2_all", "0.1"): 4,
        ("insurance/units/Q3_all", "1.0"): 8, ("insurance/units/Q3_all", "0.1"): 2,
        ("insurance_conditions/sc1", "0.1"): 1, ("insurance_conditions/sc5", "1.0"): 4,
        ("insurance_conditions/sc5", "0.1"): 4}
    assert {folder for folder, _ in counts} <= {folder for stage in STAGES.values() for folder in stage.folders}


def environment_without_functions(folder: Path) -> Path:
    """The pinned environment under another path: its interpreter and its programs, and no restored
    package, so no stored compiled function either."""
    pinned = oasislmf_adapter.DEFAULT_ENVIRONMENT
    descriptor = stored(pinned / "environment.json")
    folder.mkdir()
    (folder / "programs").symlink_to(pinned / "programs", target_is_directory=True)
    (folder / "environment.json").write_text(json.dumps(
        descriptor | {"interpreter": str(pinned / descriptor["interpreter"])}), "utf-8")
    return folder


@pytest.mark.parametrize("end", ["first", "last"])
@pytest.mark.parametrize("stage", STAGES)
def test_a_replay_that_compiles_anew_writes_the_same_bytes(first_runs, last_regressions, tmp_path, monkeypatch, stage,
                                                           end):
    run = recorded(first_runs, last_regressions)[end][stage]
    environment = environment_without_functions(tmp_path / "environment")
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(environment))
    before = worker_count(None)
    workers = before // 2 + 1 if before > 2 else 3 - before
    assert workers != before
    assert command("replay", run / "run-record.json", "--workers", workers) == 0
    assert stored(run / "replay-record.json")["outcome"] == "reproduced_exactly"
    assert (run / "replay" / "results.csv").read_bytes() == (run / "results.csv").read_bytes()
    assert [*environment.glob("packages/*/oasislmf/pytools/fm/__pycache__/*.nbi")]  # compiled there and then


# --- the model point tables ----------------------------------------------------------------


@pytest.mark.parametrize("stage", STAGES)
def test_the_model_points_of_a_stage(first_runs, tmp_path, stage):
    """The first table holds the model points of the run, the others every row of the input files; DeltaRecon
    accepts every number and leaves no row out. Every row belongs to a model point, and every model point has
    a row in every table."""
    run, declared = first_runs / stage, STAGES[stage]
    assert command("model-points", run / "run-record.json", "--output", tmp_path / "points") == 0
    document = stored(tmp_path / "points" / "model-points.json")
    assert "left_out" not in document  # DeltaRecon writes this member when it has left a row out
    tables = {table["name"]: table for table in document["tables"]}
    assert list(tables) == ["points", *(table.name for table in declared.tables)]
    written = {name: table_of(tmp_path / "points" / table["data"]["path"]) for name, table in tables.items()}
    header, points = written["points"]
    ids = [point["model_point_id"] for point in stored(run / "response.json")["model_points"]]
    assert sorted(row[0] for row in points) == sorted(ids)
    assert tuple(len(written[table.name][1]) for table in declared.tables) == ROWS[stage]
    for table in declared.tables:
        assert [(column["name"], column["kind"]) for column in tables[table.name]["columns"]] == list(table.columns)
        assert tables[table.name]["links"] == list(table.links)
        names, rows = written[table.name]
        assert {tuple(row[names.index(link)] for link in table.links) for row in rows} == {
            tuple(row[header.index(link)] for link in table.links) for row in points}, table.name


def test_a_breakdown_names_the_folders_that_deviate(last_regressions, tmp_path):
    """``breakdown`` on the comparison of the special conditions, twice: exit status 0 and the same bytes. Only
    ``loss_il`` deviates, in two of the five test folders."""
    record = last_regressions / CONDITIONS / "compare.run-record.json"
    written = []
    for name in ("first", "second"):
        assert command("breakdown", record, "--output", tmp_path / f"{name}.json") == 0
        written.append((tmp_path / f"{name}.json").read_bytes())
    assert written[0] == written[1]
    (group,) = json.loads(written[0])["groups"]
    assert (group["quantities"], group["deviating"]) == (["loss_il"], 9)
    (line,) = [line for line in group["lines"] if line["attribute"] == "test_folder"]
    assert line["values"] == ["insurance_conditions/sc1", "insurance_conditions/sc5"]


# --- what the stage lists and the domain text say of the core -----------------------------


def input_ids(git_dir: Path, revision: str) -> dict[str, dict[str, str]]:
    """The object ids of the input files of a state, by test folder and name."""
    folders: dict[str, dict[str, str]] = {}
    for path, (_, object_id) in oasislmf_adapter.CORE.tree(git_dir, revision, "validation").items():
        if oasislmf_adapter.path_class(path) == "data":
            folder, _, name = path.removeprefix("validation/").rpartition("/")
            folders.setdefault(folder, {})[name] = object_id
    return folders


def test_every_test_folder_of_the_first_state_has_its_place(git_dir):
    """257 folders hold a location and an account file: 235 in a stage, 10 that fail, 12 that repeat another
    one. No two folders of the stages hold the same input files."""
    found = input_ids(git_dir, FIRST)
    whole = [folder for folder, files in found.items() if {"location.csv", "account.csv"} <= set(files)]
    computed = [folder for stage in STAGES.values() for folder in stage.folders]
    assert sorted([*computed, *oasislmf_stages.FAILING, *oasislmf_stages.COPIES]) == sorted(whole)
    assert len(whole) == 257 and set(found) - set(whole) == {"todo/ri_single_cxl/tmp"}
    for copy, original in oasislmf_stages.COPIES.items():
        assert found[copy] == found[original], copy
    contents = Counter(tuple(sorted(found[folder].items())) for folder in computed)
    assert set(contents.values()) == {1}
    for stage in STAGES.values():
        assert {{"ri_info.csv", "ri_scope.csv"} <= set(found[folder]) for folder in stage.folders} == {stage.reinsurance}
    assert [folder for folder, files in found.items() if "loss_factors.csv" in files] == ["insurance/units/fm7"]


@pytest.mark.parametrize("revision", [FIRST, LAST])
def test_the_folders_of_no_stage_cannot_be_computed(git_dir, tmp_path, revision):
    """None of the ten can be computed at the first state, and nine of them not at the last one either."""
    files = {path: object_id for path, (_, object_id) in oasislmf_adapter.CORE.tree(git_dir, FIRST, "validation").items()
             if oasislmf_adapter.path_class(path) == "data"}
    inputs = {folder: {} for folder in oasislmf_stages.FAILING}
    for path, object_id in files.items():
        if oasislmf_adapter._test_folder(path) in inputs:
            inputs[oasislmf_adapter._test_folder(path)][path.rpartition("/")[2]], = oasislmf_adapter.CORE.blobs(
                git_dir, [object_id])
    adapter = oasislmf_adapter.OasislmfAdapter()
    environment = adapter.environment()
    package = {path: object_id for path, (_, object_id) in
               oasislmf_adapter.CORE.tree(git_dir, revision, "oasislmf").items()}
    worker = oasislmf_adapter.Worker(environment, oasislmf_adapter._stored(git_dir, environment, package), inputs,
                                     tmp_path, adapter.workers)
    results = worker.compute([(folder, factor) for folder in inputs for factor in oasislmf_stages.LOSS_FACTORS])
    raised = {(folder, factor): re.search(r"\b\w+(?:Error|Exception)\b", result["failure"]).group()
              for (folder, factor), result in results.items() if "failure" in result}
    assert raised == {(folder, factor): name for folder, name in RAISED.items() for factor in ("1.0", "0.1")
                      if revision == FIRST or folder != "todo/big_reins"}


def test_the_tables_give_every_column_in_use(first_inputs):
    """The declared columns of an input file, with those left out by name, are the ones that hold more than
    ``0`` in some folder of the stages. 335 others hold nothing but ``0``."""
    zeros = 0
    for table in oasislmf_stages.TABLES:
        held: dict[str, set[str]] = {}
        for stage, folders in first_inputs.items():
            if table in STAGES[stage].tables:
                for folder, files in folders.items():
                    read = oasislmf_adapter._read(folder, f"{table.name}.csv", files[f"{table.name}.csv"])
                    for name in read.position:
                        held.setdefault(name, set()).update(value for (value,) in read.values((name,)))
        in_use = {name for name, values in held.items() if values - {"", "0"}}
        assert in_use == {*(name for name, _ in table.columns if name != "folder"), *table.left_out}, table.name
        zeros += sum(values - {""} == {"0"} for values in held.values())
    assert zeros == 335


def test_the_amounts_are_what_the_domain_text_says(first_runs, last_regressions, first_inputs):
    """At both ends no amount is negative, ``loss_il`` is not above ``loss_gul``, and ``loss_ri`` not above
    ``loss_il``. ``loss_gul`` is the insured value times the loss factor, counted once per policy and layer of
    the account and once per row of the location."""
    multiples = Counter()
    for stage, inputs in first_inputs.items():
        tables = {table.name: table for table in oasislmf_adapter.model_point_tables(STAGES[stage], inputs)}

        def values(name: str, columns: str) -> list[tuple[str, ...]]:
            places = [[column.name for column in tables[name].columns].index(column) for column in columns.split()]
            return [tuple(row[place] for place in places) for row in tables[name].rows]

        rows = Counter(values("location", "folder PortNumber AccNumber LocNumber"))
        insured = dict(zip(values("location", "folder PortNumber AccNumber LocNumber"),
                           (sum(float(value or 0) for value in row)
                            for row in values("location", "BuildingTIV OtherTIV ContentsTIV BITIV"))))
        layers = Counter(row[:3] for row in set(values("account", "folder PortNumber AccNumber PolNumber LayerNumber")))
        for end, runs in recorded(first_runs, last_regressions).items():
            found = amounts(runs[stage] / "results.csv")
            for point, *location, factor in values("points", "model_point_id folder PortNumber AccNumber LocNumber "
                                                             "loss_factor"):
                location, amount = tuple(location), found[point]
                assert 0 <= amount.get("loss_ri", 0) <= amount["loss_il"] <= amount["loss_gul"], point
                times = layers[location[:3]] * rows[location]
                assert amount["loss_gul"] == pytest.approx(times * float(factor) * insured[location], rel=1e-6), point
                multiples[end, times] += 1
    assert multiples["first", 1] == multiples["last", 1] == 10154 and sum(multiples.values()) == 2 * 11486
    assert max(times for _, times in multiples) == 49


def test_every_row_of_a_location_enters_the_calculation(first_runs, first_inputs):
    """128 model points are locations with several rows. What the policies pay is computed here for two accounts
    that hold one: it comes out when every row brings the whole loss of the location, not when it counts once."""
    def table(stage: str, folder: str, name: str) -> list[dict[str, str]]:
        read = oasislmf_adapter._read(folder, name, first_inputs[stage][folder][name])
        return [dict(zip(read.position, row)) for row in read.values(read.position)]

    several = Counter()
    for stage, folders in first_inputs.items():
        for folder, files in folders.items():
            rows = Counter(tuple(row[name] for name in oasislmf_stages.LOCATION_KEY)
                           for row in table(stage, folder, "location.csv"))
            factors = len(oasislmf_adapter._factors(folder, files))
            several[folder] += factors * sum(number > 1 for number in rows.values())
    assert +several == {"insurance_conditions/sc1": 36, "insurance_conditions/sc4": 2, "insurance_conditions/sc5": 86,
                        "issues/724": 4}

    # Four policies, each with a condition of its own that one of the four rows of the second location names.
    folder = "insurance_conditions/sc4"
    rows, policies = table(CONDITIONS, folder, "location.csv"), table(CONDITIONS, folder, "account.csv")
    found = amounts(first_runs / CONDITIONS / "results.csv")
    assert (len(rows), len(policies)) == (5, 4)
    for factor in (1.0, 0.1):
        paid = 0
        for policy in policies:
            deductible, most, share, attachment, limit = (float(policy[name]) for name in (
                "CondDed6All", "CondLimit6All", "LayerParticipation", "LayerAttachment", "LayerLimit"))
            loss = 0
            for row in rows:
                whole = factor * float(row["BuildingTIV"])
                loss += min(whole - deductible, most) if row["CondNumber"] == policy["CondNumber"] else whole
            paid += share * min(max(loss - attachment, 0), limit)
        assert paid == pytest.approx(sum(values["loss_il"] for point, values in found.items()
                                         if point.startswith(f"{folder}/") and point.endswith(f"/{factor}")), rel=1e-6)

    # A location that stands twice in its file, under one policy: the deductible is taken from both losses together.
    found = amounts(first_runs / "oasislmf_issues" / "results.csv")
    for row in table("oasislmf_issues", "issues/724", "location.csv"):
        if row["AccNumber"] == "SS01_04":
            for factor in ("1.0", "0.1"):
                values = found["/".join(("issues/724", row["PortNumber"], row["AccNumber"], row["LocNumber"], factor))]
                loss = float(factor) * sum(float(row[name]) for name in ("BuildingTIV", "ContentsTIV", "BITIV"))
                assert values["loss_gul"] == 2 * loss and values["loss_il"] == 2 * loss - float(row["LocDed6All"])


# --- the development stretch ---------------------------------------------------------------


@pytest.fixture(scope="session")
def stretch(real_core) -> tuple[dict, dict, list]:
    """The release identities of the two ends of the stretch and the revisions between them."""
    adapter = oasislmf_adapter.OasislmfAdapter(1)
    first, last = (adapter.describe(CONDITIONS, "x", revision, {}, oasislmf_adapter.REPOSITORIES)
                   for revision in (FIRST, LAST))
    return first, last, adapter.history(first, last, oasislmf_adapter.REPOSITORIES).revisions


def test_the_classes_of_the_development_stretch(stretch):
    """100 revisions. For every stage 76 of them change the code, and at most one its input files: those whose
    files ``revision_files`` gives."""
    first, last, revisions = stretch
    adapter, repositories = oasislmf_adapter.OasislmfAdapter(1), oasislmf_adapter.REPOSITORIES
    assert len(revisions) == 100 and revisions[-1].id == LAST
    assert Counter(" ".join(sorted(revision.classes)) for revision in revisions) == {
        "code": 73, "": 21, "data": 3, "code data": 3}
    for stage in STAGES:
        classes = adapter.stage_classes(stage, first, last, repositories)
        files = {revision.id: {file.change_class for file in adapter.revision_files(stage, revision.id, repositories).files}
                 for revision in revisions}
        assert classes == {revision: found for revision, found in files.items() if found}, stage
        assert sum("code" in found for found in classes.values()) == 76
        # Beside the revisions that take folders away, one rewrites input files of a stage that keeps its folders.
        changed = LACKING.get(stage, (41 if stage == "oasislmf_reinsurance2" else None, 0))[0]
        assert [number for number, revision in enumerate(revisions, 1) if "data" in classes.get(revision.id, ())] == [
            *([changed] if changed else [])], stage


def test_the_elements_of_the_development_stretch(stretch):
    """Each revision is split for the stage ``oasislmf_insurance``: 493 elements of code in 76 revisions, and 47
    of input files, one per file, in the revision that rewrites or deletes them all."""
    adapter = oasislmf_adapter.OasislmfAdapter(1)
    elements = [split(adapter.revision_files("oasislmf_insurance", revision.id, oasislmf_adapter.REPOSITORIES))
                for revision in stretch[2]]
    assert Counter(change["class"] for changes in elements for change in changes) == {"code": 493, "data": 47}
    assert sum(not changes for changes in elements) == 23
    assert [(number, len(changes)) for number, changes in enumerate(elements, 1)
            if any(change["class"] == "data" for change in changes)] == [(41, 47)]


def test_the_elements_of_the_whole_stretch_give_the_last_state(first_runs, last_regressions, tmp_path):
    """The 493 elements of code of the 100 revisions, on the first state, write the export of the last state on
    the inputs of the first one, byte for byte. With those of the input files the state lacks five folders."""
    stage, results = "oasislmf_insurance", {}
    held = (last_regressions / stage / "run" / "results.csv").read_bytes()
    assert held != (first_runs / stage / "results.csv").read_bytes()
    output = tmp_path / "elements.json"
    assert command("elements", "--older", FIRST, "--newer", LAST, "--stage", stage, "--label", "first", "--output",
                   output) == 0
    changes = stored(output)["changes"]
    for name, enabled in (("all", changes), ("code", [change for change in changes if change["class"] == "code"])):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "elements.json").write_bytes(output.read_bytes())
        assert command("request", "--revision", FIRST, "--stage", stage, "--label", "first", "--run-id", name,
                       "--output", folder / "request.json", "--manifest", folder / "elements.json", "--enable",
                       *(change["id"] for change in enabled)) == 0
        results[name] = len(enabled), command("run", folder / "request.json")
    assert results == {"all": (540, 1), "code": (493, 0)}
    assert (tmp_path / "code" / "results.csv").read_bytes() == held
    (diagnostic,) = stored(tmp_path / "all" / "response.json")["diagnostics"]
    assert "leave the state without input files of 5 of the 23 test folders" in diagnostic["message"]


def test_every_state_runs_on_the_inputs_of_the_first_one_and_some_on_their_own(git_dir, stretch):
    """Each of the 101 states is found for every stage on the input files of the first state. On its own it is
    refused where it lacks folders of the stage, as ``DOMAIN.md`` says."""
    states = [FIRST, *(revision.id for revision in stretch[2])]
    text = (CORE / "DOMAIN.md").read_text("utf-8")
    for name, stage in STAGES.items():
        refused = {}
        for number, state in enumerate(states):
            oasislmf_adapter._locate(git_dir, stage, state, FIRST)  # raises when the state cannot be restored
            try:
                oasislmf_adapter._locate(git_dir, stage, state, state)
            except Rejection as rejection:
                refused[number] = int(re.search(r"input files of (\d+) of the", str(rejection)).group(1))
        start, folders = LACKING.get(name, (101, 0))
        assert refused == dict.fromkeys(range(start, 101), folders), name
        if folders:
            (row,) = re.findall(rf"^\| {start} \| `{states[start]}` \| (.+) \|$", text, flags=re.MULTILINE)
            assert f"`{name}` ({folders} of {len(stage.folders)})" in row
