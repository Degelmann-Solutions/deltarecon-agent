"""The delib-testbed adapter on the real core: the clipped clone under ``repositories/`` and the pinned
environment under ``environments/``.

    uv run pytest -m real_core tests/cores/delib_testbed

Every test here is marked ``real_core`` and deselected by default. The session makes the clone and builds the
environment by script; both scripts do nothing when their work is done. No file of the core is part of this
repository: the tests read the schemas of the core from the clone.

The runs of a stage are large, so they are made once per stage and removed after its tests. To work on several
stages at a time, start one process per stage: ``-k sofortrente``.

The acceptance of the adapter, by test:

- every stage runs at the first state with the points of the stretch and the pinned export, and a replay with
  another number of processes writes the same bytes: ``test_the_first_state_runs_and_is_replayed``;
- every stage runs at the last state, and the comparison of the two ends has the pinned result:
  ``test_the_two_ends_of_the_stretch_are_compared``;
- the months count from 0 without a gap and start with the policies of the model point:
  ``test_the_months_start_with_the_policies_of_the_model_point``;
- the quantities ``DOMAIN.md`` names as 0 at both ends are those: ``test_the_quantities_the_text_calls_zero``;
- a selection of model points gives the lines of the full run: ``test_a_selection_gives_the_lines_of_the_full_run``;
- ``model-points`` gives the points of the stock: ``test_the_model_points_of_the_first_state``;
- the points the list leaves out at the first state are those that fail there, with their messages:
  ``test_the_points_left_out_fail_at_the_first_state``;
- the history and its classes, for every stage: ``test_the_history_of_the_development_stretch``,
  ``test_the_classes_of_the_development_stretch``;
- every stage can be restored at every state: ``test_every_state_of_the_stretch_can_be_restored``;
- the kinds of the columns agree with the types the schemas of the core name:
  ``test_the_kinds_of_the_columns_agree_with_the_schemas``;
- none and all of the elements of a revision give the states before and after it:
  ``test_the_empty_and_the_full_set_give_the_states_before_and_after``;
- the elements of the whole stretch on the first state give the last one:
  ``test_the_elements_of_the_whole_stretch_give_the_last_state``.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

import delib_testbed_adapter
import delib_testbed_points
import delib_testbed_stages
from degelmann.deltarecon.__main__ import main

CORE = Path(delib_testbed_adapter.__file__).resolve().parent
pytestmark = pytest.mark.real_core

ENGINE = ["--engine", "delib_testbed_adapter:DelibTestbedAdapter", "--engine-path", str(CORE)]
FIRST = "3efd34e37467ee6fcbce5094d8d8e6e6ad91d8f3"
LAST = "6c6596c3dfcacf3904ab92d40533413778f33424"
STAGES = delib_testbed_stages.STAGES
REPOSITORIES = CORE.parents[1] / "repositories"
# Per stage: the SHA-256 of the export at the first state; the number of model points whose results differ
# between the two ends of the stretch; the parameter tables of the first state. Computed in the pinned
# environment on x86-64 Linux on 2026-12-28. A pinned value is never overwritten to make a test pass: a
# difference means the adapter, the environment, the points or the platform computes otherwise.
PINNED = {
    "testbed_kapitallebensversicherung": ("0c5ff37dacb6778d595e4b61ab4d299c5df7ea35ccd7a78e0e7077a2fea55b02", 1643, 7),
    "testbed_risikolebensversicherung": ("df83ae703a509054b37b1ce6dd85e1001338e9997406f3e54c40ffa2c71373d2", 1919, 7),
    "testbed_klassische_rentenversicherung": ("0011eae7a09ea80bd622ced48c9187740ae83bce37b546661bd02a2d8155b148", 149, 8),
    "testbed_basisrente": ("4289c49795bac200a238c08b843776d3a036f2d98ac6ea578f1ef96d0ab04882", 124, 9),
    "testbed_riester_rente": ("03691a84891208fe4a16252859cc0f1acfe252683419f985cb6930dc43552358", 231, 8),
    "testbed_fondsgebundene_rentenversicherung": ("06ae925d0bd3336151a56eb5857a7e35bc40580da9dc41effeb04e4a4bac0fac", 111, 9),
    "testbed_indexpolice": ("ddf20481a81b849fed9580e3bdfa64da2db3c658999472ade9cdd992308c73e1", 154, 9),
    "testbed_sofortrente": ("162529ade68b4afab8d09b7987e066fabdd277e7484684f754e263b0333ec98c", 0, 6),
    "testbed_berufsunfaehigkeit": ("d2ed589f7393dae12a236c4d2bd30ccc891a0f73470a35459b71e3ebdd419921", 184, 8),
    "testbed_pflegerentenversicherung": ("274c4df6705b46b099b05202675980458e1ccb943eebee748ecb2c21a1399411", 159, 9),
}
# The revisions of the stretch that change something the stage uses: all, and those that change a parameter.
CLASSES = {"testbed_kapitallebensversicherung": (93, 32), "testbed_risikolebensversicherung": (47, 5),
           "testbed_klassische_rentenversicherung": (45, 5), "testbed_basisrente": (46, 5),
           "testbed_riester_rente": (47, 5), "testbed_fondsgebundene_rentenversicherung": (45, 5),
           "testbed_indexpolice": (46, 5), "testbed_sofortrente": (46, 5), "testbed_berufsunfaehigkeit": (44, 5),
           "testbed_pflegerentenversicherung": (46, 5)}


def stored(path: Path) -> dict:
    return json.loads(Path(path).read_text("utf-8"))


def command(name: str, *arguments) -> int:
    return main([name, *(str(argument) for argument in arguments), *ENGINE])


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def request(folder: Path, state: str, stage: str, *options) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "request.json"
    assert command("request", "--revision", state, "--stage", stage, "--label", "first", "--run-id", folder.name,
                   "--output", path, *options) == 0
    return path


@pytest.fixture(scope="session")
def real_core():
    """The clipped clone, which ends at the last state of the development stretch, and the pinned environment,
    by script."""
    for script in ("fetch.py", "build_environment.py"):
        done = subprocess.run([sys.executable, str(CORE / script)], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr


@pytest.fixture(scope="module", params=STAGES)
def stage(request) -> str:
    return request.param


@pytest.fixture(scope="module")
def runs(real_core, stage, tmp_path_factory):
    """The run of a stage at the first state in ``first``, and its regression to the last state in ``last``."""
    folder = tmp_path_factory.mktemp(stage)
    assert command("run", request(folder / "first", FIRST, stage)) == 0
    assert command("regression", folder / "first" / "run-record.json", "--revision", LAST, "--output",
                   folder / "last") in (0, 1)
    yield folder
    shutil.rmtree(folder)


def points_of(stage: str) -> list[dict[str, str]]:
    content = delib_testbed_points.of_stretch("development")[f"{STAGES[stage].folder}.csv"]
    return list(csv.DictReader(io.StringIO(content.decode("utf-8"), newline="")))


def test_the_first_state_runs_and_is_replayed(runs, stage):
    run, response = runs / "first", stored(runs / "first" / "response.json")
    reference = f"git:https://github.com/Degelmann-Solutions/delib-testbed@{FIRST}"
    version = delib_testbed_adapter.DelibTestbedAdapter(1).environment().engine_version
    assert version.startswith("delib-testbed-adapter 1, Python 3.12.13, modelx 0.33.0, numpy 2.5.4, pandas 3.1.0, lock ")
    assert response["outcome"] == "succeeded" and response["release"]["references"] == [
        {"kind": "code_state", "value": reference}, {"kind": "parameter_set", "value": reference},
        {"kind": "engine_version", "value": version}]
    assert response["quantities"] == [{"name": name, "unit": unit} for name, unit in STAGES[stage].quantities]
    assert sorted(point["model_point_id"] for point in response["model_points"]) == sorted(
        point["point_id"] for point in points_of(stage))
    export, _, tables = PINNED[stage]
    assert response["export"]["artifact"]["sha256"] == export
    assert len(stored(run / "run-record.json")["parameters"]) == tables
    assert command("replay", run / "run-record.json", "--workers", "3") == 0
    assert stored(run / "replay-record.json")["outcome"] == "reproduced_exactly"
    assert sha256(run / "replay" / "results.csv") == sha256(run / "results.csv") == export


def test_the_two_ends_of_the_stretch_are_compared(runs, stage):
    """Two groups of endowment contracts have months at one end that the other lacks: the last state opens those
    within a policy year later, and ends those whose term is no whole number of years later."""
    compared = stored(runs / "last" / "compare.result.json")
    assert stored(runs / "last" / "run" / "response.json")["outcome"] == "succeeded"
    assert compared["outcome"] == "compared"
    for side, column in (("removed", "duration_m_init"), ("added", "policy_term_m")):
        assert {entry["model_point_id"] for entry in compared[side]} == {
            point["point_id"] for point in points_of(stage)
            if stage == "testbed_kapitallebensversicherung" and int(point[column]) % 12}
    assert len(compared["deviating_model_points"]) == PINNED[stage][1]


def lines(path: Path):
    """The header of an export, then per line the model point, the month and the texts of the values."""
    with path.open(encoding="utf-8", newline="") as stream:
        for line in stream:
            yield line.rstrip("\n").split(",")


def test_the_months_start_with_the_policies_of_the_model_point(runs, stage):
    """The first quantity is ``pols_if``; the points hold the count of the first month."""
    count = {point["point_id"]: float(point["pols_if_init"]) for point in points_of(stage)}
    for path in (runs / "first" / "results.csv", runs / "last" / "run" / "results.csv"):
        rows, months = lines(path), Counter()
        assert next(rows)[:3] == ["model_point_id", "period", "pols_if"]
        for point, month, policies, *_ in rows:
            assert int(month) == months[point], point
            assert month != "0" or float(policies) == count[point], point
            months[point] += 1
        assert set(months) == set(count)


def test_the_quantities_the_text_calls_zero(runs, stage):
    zero = set(STAGES[stage].names)
    for path in (runs / "first" / "results.csv", runs / "last" / "run" / "results.csv"):
        rows = lines(path)
        _, _, *names = next(rows)
        places = [(place, name) for place, name in enumerate(names, 2) if name in zero]
        for row in rows:
            moved = [entry for entry in places if row[entry[0]] not in ("0.0", "-0.0", "0")]
            if moved:
                zero -= {name for _, name in moved}
                places = [entry for entry in places if entry not in moved]
    text = (CORE / "DOMAIN.md").read_text("utf-8")
    section = text.split(f"### `deltarecon-agent/{stage}`", 1)[1].split("\n### ", 1)[0]
    named = section.split("0 at both ends of the stretch:", 1)[1]
    assert set(re.findall(r"`(\w+)`", named)) == zero


def test_a_selection_gives_the_lines_of_the_full_run(runs, stage, tmp_path):
    ids = [point["point_id"] for point in points_of(stage)]
    chosen = [ids[0], ids[len(ids) // 2], ids[-1]]
    assert command("run", request(tmp_path / "selected", FIRST, stage, "--subset", *chosen)) == 0
    full = [row for row in lines(runs / "first" / "results.csv") if row[0] in {"model_point_id", *chosen}]
    assert list(lines(tmp_path / "selected" / "results.csv")) == full


def test_the_model_points_of_the_first_state(runs, stage, tmp_path):
    """One table with the points of the stretch, without the columns the schemas of the state do not declare."""
    adapter = delib_testbed_adapter.DelibTestbedAdapter(1)
    release = stored(runs / "first" / "response.json")["release"]
    (table,) = adapter.model_point_tables(stage, release, [], None, REPOSITORIES)
    points, names = points_of(stage), [column.name for column in table.columns]
    assert set(names) == {row["column"] for row in schema(FIRST, stage)}
    assert len(points[0]) - len(names) == (stage == "testbed_fondsgebundene_rentenversicherung")
    assert [dict(zip(names, row)) for row in table.rows] == [{name: point[name] for name in names} for point in points]
    assert command("model-points", runs / "first" / "run-record.json", "--output", tmp_path / "points") == 0


def schema(state: str, stage: str) -> list[dict[str, str]]:
    """The rows of the two files in which a state declares the columns of a model point."""
    core = delib_testbed_adapter.CORE
    git_dir, rows = core.clone(REPOSITORIES), []
    for path in ("core/Core/Data/schema_columns.csv", f"products/{STAGES[stage].folder}/schema_columns.csv"):
        (content,) = core.blobs(git_dir, [core.tree(git_dir, state, path)[path][1]])
        rows += csv.DictReader(io.StringIO(content.decode("utf-8"), newline=""))
    return rows


def test_the_kinds_of_the_columns_agree_with_the_schemas(real_core):
    """The core names a type per column, and the kind follows from it: a number is a number, a value of a list a
    category. A whole number is a category where it can only be 0 or 1. Among the texts are the keys and the date."""
    seen = {}
    for stage in STAGES:
        for state in (FIRST, LAST):
            for row in schema(state, stage):
                name, flag = row["column"], (row["min"], row["max"]) == ("0", "1")
                kinds = {"number": {"number"}, "list": {"category"}, "class_list": {"category"},
                         "int": {"category"} if flag else {"key"} if name == "point_id" else {"number"},
                         "text": {"key", "date", "category"}}[row["type"]]
                assert delib_testbed_stages.column_kind(name) in kinds, name
                seen[name] = row["type"]
    text = {name for name, type_ in seen.items() if type_ == "text"}
    assert delib_testbed_stages.KEYS | delib_testbed_stages.DATES == text - {
        name for name in text if delib_testbed_stages.column_kind(name) == "category"} | {"point_id"}
    assert delib_testbed_stages.NUMBERS <= set(seen)


@pytest.mark.parametrize("stage", ["testbed_risikolebensversicherung", "testbed_sofortrente"])
def test_the_points_left_out_fail_at_the_first_state(real_core, stage, tmp_path):
    """The whole stock at the first state: the points that fail are those of the list, with their messages."""
    product = STAGES[stage]
    (tmp_path / "points").mkdir()
    (tmp_path / "points" / f"{product.folder}.csv").write_bytes(delib_testbed_points.stock(product.folder))
    adapter, core = delib_testbed_adapter.DelibTestbedAdapter(), delib_testbed_adapter.CORE
    git_dir = core.clone(REPOSITORIES)
    session = adapter.session(git_dir, stage, adapter.locate(git_dir, stage, FIRST, FIRST),
                              replace(adapter.environment(), folder=tmp_path), tmp_path / "scratch", {})
    outcomes = session.run(session.model_point_ids(), values=False)
    listed = stored(delib_testbed_points.POINTS / "development.json")["products"][product.folder]
    assert {int(point): outcome for point, outcome in outcomes.items() if isinstance(outcome, str)} == {
        entry["point"]: entry["message"] for entry in listed if entry["state"] == 0}


# --- the history ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def ends(real_core) -> tuple[dict, dict]:
    adapter = delib_testbed_adapter.DelibTestbedAdapter(1)
    return tuple(adapter.describe(next(iter(STAGES)), "x", state, {}, REPOSITORIES) for state in (FIRST, LAST))


def test_the_history_of_the_development_stretch(ends):
    history = delib_testbed_adapter.DelibTestbedAdapter(1).history(*ends, REPOSITORIES)
    ids = [revision.id for revision in history.revisions]
    assert (history.source, history.older, history.newer) == ("git", FIRST, LAST)
    assert len(ids) == len(set(ids)) == 148 and ids[-1] == LAST
    assert Counter(tuple(sorted(revision.classes)) for revision in history.revisions) == {
        ("code",): 81, ("code", "parameter"): 30, ("parameter",): 2, (): 35}


def test_the_classes_of_the_development_stretch(ends):
    """113 revisions change something a stage uses, 42 of them something every stage uses."""
    adapter, used = delib_testbed_adapter.DelibTestbedAdapter(1), Counter()
    for stage, (revisions, parameters) in CLASSES.items():
        classes = adapter.stage_classes(stage, *ends, REPOSITORIES)
        assert (len(classes), sum("parameter" in found for found in classes.values())) == (revisions, parameters)
        used.update(list(classes))
    assert len(used) == 113 and sum(count == len(STAGES) for count in used.values()) == 42
    revision = next(revision for revision, found in classes.items() if "parameter" in found)
    assert {file.change_class for file in adapter.revision_files(stage, revision, REPOSITORIES).files} == classes[revision]


def test_every_state_of_the_stretch_can_be_restored(stage, ends):
    """Each of the 149 states holds the model of the product with its three links and the contents of its files,
    and one key tells the rows of every parameter table apart."""
    adapter, core = delib_testbed_adapter.DelibTestbedAdapter(1), delib_testbed_adapter.CORE
    git_dir = core.clone(REPOSITORIES)
    for state in [FIRST, *(revision.id for revision in adapter.history(*ends, REPOSITORIES).revisions)]:
        located = adapter.locate(git_dir, stage, state, state)  # raises when the state cannot be restored
        assert len(located.links) == 3 and all(path.startswith(f"products/{STAGES[stage].folder}/")
                                               for path in located.links)


# --- the elements --------------------------------------------------------------------------


def export_of(folder: Path, state: str, stage: str, manifest: Path | None = None, enabled=()) -> str:
    """The SHA-256 of the export of ``state`` with the elements ``enabled`` of ``manifest``."""
    options = []
    if manifest:
        folder.mkdir()
        (folder / "elements.json").write_bytes(manifest.read_bytes())
        options = ["--manifest", folder / "elements.json", *(["--enable", *enabled] if enabled else [])]
    assert command("run", request(folder, state, stage, *options)) == 0
    return sha256(folder / "results.csv")


# A revision of the shared core that moves the product, and one of the product.
@pytest.mark.parametrize("stage, revision", [("testbed_kapitallebensversicherung", "d71b6f3"),
                                             ("testbed_risikolebensversicherung", "5be0e27")])
def test_the_empty_and_the_full_set_give_the_states_before_and_after(real_core, tmp_path, stage, revision):
    manifest = tmp_path / "elements.json"
    assert command("elements", "--revision", revision, "--stage", stage, "--label", "first", "--output", manifest) == 0
    document = stored(manifest)
    before, after = document["manifest_id"].removeprefix("elements-").split("-")
    states = [export_of(tmp_path / name, state, stage) for name, state in (("before", before), ("after", after))]
    assert states[0] != states[1]
    assert states == [export_of(tmp_path / "none", before, stage, manifest),
                      export_of(tmp_path / "all", before, stage, manifest, [c["id"] for c in document["changes"]])]


def test_the_elements_of_the_whole_stretch_give_the_last_state(real_core, tmp_path):
    stage, manifest = "testbed_kapitallebensversicherung", tmp_path / "elements.json"
    assert command("elements", "--older", FIRST, "--newer", LAST, "--stage", stage, "--label", "first", "--output",
                   manifest) == 0
    changes = stored(manifest)["changes"]
    assert len({change["realisation"]["revision"] for change in changes}) == CLASSES[stage][0]
    last = export_of(tmp_path / "last", LAST, stage)
    assert export_of(tmp_path / "all", FIRST, stage, manifest, [change["id"] for change in changes]) == last
