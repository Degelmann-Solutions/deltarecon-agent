"""Derive the case list of a stretch from the walks over it.

    uv run python cases/case_list.py <core> <stretch> --engine MODULE:CLASS [--engine-path FOLDER]
        [--walks FOLDER] [--output FILE] [--repositories FOLDER] [--rule FILE]

A walk of DeltaRecon runs one stage of a core on every state of a stretch. This script reads one
walk per stage, cuts the stretch into sections by the cut rule ``cut_rule.toml`` beside it, and
compares the results of the two end states of each section. A case is one quantity of one stage
that deviates between them. Nobody picks a case by hand, and no case comes from the steps of a walk
alone: contributions can cancel each other between the ends.

For every stage the script

- checks the walk in ``<walks>/<stage>/walk`` against its recorded runs and the history. Both ends
  reproduce the recorded results. The walk covers the first-parent chain of the stretch on all
  model points, with the input data of the first state of the stretch held throughout. An adapter
  that can hold no kind has no input data in a revision: it computes the same at every state, and
  there is nothing to hold;
- requires a failed run in ``<walks>/<stage>/did-not-run/<number>`` for every state before the start
  or after the end of the walk. The number counts from 0 at the start of the stretch. The run must
  name that state, on the same inputs and in full, without enabled changes;
- moves each boundary of a section whose state did not run, as the header of the rule says: to the
  next later state that ran, else to the nearest earlier one, for both sections it separates. A
  section left without a revision is dropped;
- compares the results of the two end states of each section, under the tolerance of the walk. The
  walk folder holds them, so nothing is run. As in DeltaRecon, a model point in a period that only
  one of the two states has is a deviation of every quantity of the stage;
- does the same for the merged sections of the rule, in a list of their own.

It stops at the first error and writes nothing then. It reads the clone of the core without network,
through the checks of ``cut_rule.py``: the clipped clone for the development stretch, the full clone
for a held-back one. It requires exactly the stages the adapter declares. It cannot establish which
commits of the adapter and DeltaRecon ran the walks. After a change of either that can move a result,
walk again.

The list is a JSON document. Its head names the core, the stretch, the first and the last state, the
target length, the sections before any move, the SHA-256 of the rule, the commit of DeltaRecon and
the commit of this repository that last changed what the list follows from (:func:`agent_commit`),
and the ``counts`` of cases and groups. A state is given by its number, counted from the first state of
the stretch, and its full hash. ``stages`` holds an entry per stage, also for one without a case:

- ``walk_result_sha256``: the SHA-256 of ``walk.result.json``;
- ``tolerance``: the tolerance profile of the walk; the comparison is exact for a quantity it does not
  name;
- ``walked``: the first and the last state of the walk; ``did_not_run``: all states of the stretch
  that did not run, each with the code of the reason;
- ``moves``: every boundary that moved. Boundary ``k`` ends section ``k`` and starts the next one;
  boundary 0 is the first state of the stretch;
- ``dropped``: the sections and merged sections left without a revision;
- ``counts``: the numbers of cases and groups.

``cases`` holds the cases of the sections and ``merged`` those of the merged sections, which never
count towards the threshold. Per case:

- ``id``: core, stretch, stage, section and quantity; ``group``: the same without the quantity, so
  the quantities that deviate together share it; ``sections``: the first and the last section it
  covers;
- ``older`` and ``newer``: the two end states, after the moves;
- ``sum`` and ``absolute_sum``: of the differences, newer less older, over all model points and
  periods; a model point in a period that only one of the two has counts as 0 in the other;
- ``deviating_model_points`` and ``deviating_coordinates``: how many model points deviate, and in how
  many coordinates, a model point in one period, where both ends have a value; ``added_coordinates``
  and ``removed_coordinates``: how many only the newer and only the older end has;
- ``contributing_steps``: the steps of the walk inside the section that change the quantity, each with
  its revisions and sums. They are no answer to the case: two of them may cancel each other;
- ``not_shown``: the revisions of the section that change a held input of this stage, whose effect on
  it no result shows. A walk whose engine does not name them for the stage gives those that touch a
  path of the class at all;
- ``features``, counts alone: the revisions of the section, and the authors of the commits they bring
  in, told apart by address; the contributing steps, and the sum of their absolute sums, which exceeds
  the absolute sum of the case where contributions cancel; and per revision these steps carry its
  classes, its elements, the files and lines it changes against its first parent, a renamed file counted
  as removed and added, the commits it brings in and the characters of their messages. A revision
  brings in one commit, a merge also those of the side line it merges. The elements are the changes a
  search inside the revision can select: those DeltaRecon cuts the files of the stage into, without
  those of a class the walk holds. Files and lines count tests and texts too, elements do not.

No commit message, author, file name or diff of the core enters the list, and no date: the same input
gives the same bytes. A list that exists is never replaced: with the same bytes it is accepted,
otherwise the script stops.

For the development stretch the folders have defaults: ``runs/<core>/development`` for the walks,
``repositories/`` for the clone and ``cases/<core>/development.json`` for the list. For a held-back
stretch all three have to be named, the script refuses walks and a list inside the working tree, and
it prints the number of cases and the hash of the list, nothing else.

``--engine`` and ``--engine-path`` name the adapter the walks ran on, as on the commands of DeltaRecon,
and have the same defaults. The script asks it to check the releases, derive the history and name
the files a contributing revision changes, to count the elements. It runs no state.

An error goes to standard error as a line that starts with ``error:``, and the exit status is not 0. It
can name a stage, a state or a quantity, of a held-back stretch as well. The script uses the standard
library, the ``git`` command, ``cut_rule.py`` beside it and DeltaRecon, whose own functions load the
adapter, read and compare the walk, and cut a revision into elements; some of them are internal, so a
new pin of DeltaRecon can break them. The script itself imports nothing from ``cores/``.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass, field
from functools import cache
from importlib import metadata
from pathlib import Path

import cut_rule
from cut_rule import fail, plural
from degelmann.deltarecon.compare import CheckedRun
from degelmann.deltarecon.derive import splitter
from degelmann.deltarecon.documents import (CHANGES_SCHEMA, RECORD_SCHEMA, RUN_SCHEMA, Rejection, check_artifact,
                                            document_bytes, parse_document, read_document, same_release, sha256_bytes,
                                            sha256_file)
from degelmann.deltarecon.elements import split
from degelmann.deltarecon.engine_selection import engine_class
from degelmann.deltarecon.protocol import Engine, UsageError
from degelmann.deltarecon.replay import check_compared_stage, check_repeated, listed_artifact
from degelmann.deltarecon.search import read_walk_state
from degelmann.deltarecon.walk import (LOCALISE_SCHEMA, RECORD_NAME, RESULT_NAME, as_checked, ask_stage_classes,
                                       closure, compare_in_memory, exact_sums, flags, prepare, read_walk_folder)

WALK_FOLDER = "walk"  # in the folder of a stage
DID_NOT_RUN = "state_did_not_run"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # Git knows it in every repository


# The sections and their boundaries


def merged_sections(count: int) -> list[tuple[int, int]]:
    """The first and the last section of each group of merged sections, by the header of the rule: groups of
    2, 4, 6 and so on while that is less than ``count``, then all sections once; an incomplete last group
    is left out, and one section alone is not merged."""
    sizes = [*range(2, count, 2), count] if count > 1 else []
    return [((group - 1) * size + 1, group * size) for size in sizes for group in range(1, count // size + 1)]


def moved(boundary: int, ran: list[int]) -> int:
    """The state a boundary lies at: its own when that ran, else the next later one that ran, else the
    nearest earlier one. ``ran`` holds the states that ran, in order."""
    return next((state for state in ran if state >= boundary), ran[-1])


def section_name(first: int, last: int) -> str:
    return f"section-{first}" if first == last else f"sections-{first}-{last}"


# The walk of one stage


@dataclass
class Walk:
    """The walk of one stage. Its states are counted as the states of the stretch."""

    stage: str
    folder: Path
    result: dict = field(repr=False)
    classes: dict[str, list[str]] = field(repr=False)  # per revision
    start: int  # the state of the stretch the walk starts at
    ran: list[int]
    engine: Engine = field(repr=False)
    repositories: Path  # the folder the engine finds the clone of the core in
    failures: dict[int, str] = field(default_factory=dict)  # state of the stretch to diagnostic code
    values: dict[int, CheckedRun] = field(default_factory=dict, repr=False)
    counted: dict[str, int] = field(default_factory=dict, repr=False)

    @property
    def end(self) -> int:
        return self.start + len(self.result["states"]) - 1

    def state(self, number: int) -> CheckedRun:
        """The checked result of a state that ran, read once."""
        if number not in self.values:
            run, _ = read_walk_state(self.folder, self.result["states"][number - self.start], values=True)
            self.values[number] = as_checked(run)
        return self.values[number]

    def hidden(self) -> set[str]:
        """The revisions whose effect on a held input is not shown: those the walk names for the stage, or,
        where the engine does not tell them apart, those that touch a path of the held classes."""
        return {revision for held in self.result["held"]
                for revision in held.get("not_shown_for_stage", held["not_shown"])}

    def elements(self, revision: str) -> int:
        """The number of elements of a revision a search inside it can select, counted once: those DeltaRecon cuts
        its files of this stage into, without those of a held class, which an isolation leaves out as well."""
        if revision not in self.counted:
            held = {name for entry in self.result["held"] for name in entry["classes"]}
            try:
                elements = split(splitter(self.engine)(self.stage, revision, self.repositories))
            except (Rejection, UsageError) as error:
                fail(f"the elements of the revision {revision} cannot be counted for {self.stage}: {error}")
            self.counted[revision] = sum(element["class"] not in held for element in elements)
        return self.counted[revision]


def failure_code(response: dict) -> str:
    """Use the same diagnostic as DeltaRecon's walk for an unsuccessful run."""
    return "model_point_failed" if response["outcome"] == "failed" else response["diagnostics"][0]["code"]


def edge_failure(folder: Path, number: int, states: list[str], engine: Engine, repositories: Path) -> str:
    """The diagnostic of a run outside the walk. DeltaRecon's replay reader does not take a run
    with failed model points, so check the run record and its two artifacts here."""
    stage = folder.name
    run = (folder / "did-not-run" / str(number)).resolve()
    path = run / "run-record.json"
    if not path.is_file():
        fail(f"the walk of {stage} omits state {number} without a record of a failed run at {path}")
    record = read_document(path, RECORD_SCHEMA, "run_record")
    if (record["procedure"] != {"type": "run"} or record["stage"] != stage
            or record["outcome"] not in ("failed", "error")
            or len(record["inputs"]) != 1 or len(record["outputs"]) != 1):
        fail(f"{path} is no record of a failed run of {stage}")
    closure(run, [path.name], procedure="run")
    request = read_document(run / listed_artifact(record["inputs"], "request")["path"], RUN_SCHEMA, "run_request")
    response = read_document(run / listed_artifact(record["outputs"], "response")["path"], RUN_SCHEMA, "run_response")
    if (request["stage"] != stage or response["outcome"] != record["outcome"]
            or record["releases"] != [request["release"]]):
        fail(f"the request and response of state {number} of {stage} disagree with {path}")
    check_repeated(request, response)
    check_compared_stage(response, engine.stages[stage])
    expected = engine.describe(stage, request["release"]["label"], states[number], {}, repositories, states[0])
    if (not same_release(request["release"], expected) or request["changes"] != {"enabled": []}
            or request["selection"]["mode"] != "full" or "target" in request):
        fail(f"{path} must record a full run of state {number} of {stage} on the input data of state 0")
    return failure_code(response)


def checked_state(folder: Path, stage: str, state: dict, engine: Engine) -> dict:
    """Bind the walk entry to the run. read_walk_folder already checked the hashes and the
    schemas of each request and record, but only reads responses of states that succeeded."""
    path = folder / state["response"]["path"]
    request = parse_document((path.parent / "request.json").read_bytes())
    record = parse_document((path.parent / "run-record.json").read_bytes())
    response = read_document(path, RUN_SCHEMA, "run_response")
    if (record["procedure"] != {"type": "run"}
            or not stage == record["stage"] == request["stage"] == response.get("stage")
            or not state["run_id"] == request["run_id"] == response.get("run_id")
            or not state["outcome"] == record["outcome"] == response["outcome"]
            or listed_artifact(record["inputs"], "request")["path"] != "request.json"
            or listed_artifact(record["outputs"], "response")["path"] != path.name):
        fail(f"state {state['state']} of the walk of {stage} disagrees with its recorded run")
    check_compared_stage(response, engine.stages[stage])
    # A rejected response repeats only the stage and run id, checked above.
    if response["outcome"] != "rejected":
        check_repeated(request, response)
    export = listed_artifact(record["outputs"], "export", required=False)
    if (export != response.get("export", {}).get("artifact")
            or export and (path.parent / export["path"] != folder / state["export"]["path"]
                           or export["sha256"] != state["export"]["sha256"])):
        fail(f"state {state['state']} of the walk of {stage} disagrees with its recorded export")
    return response


def read_walk(folder: Path, states: list[str], engine: Engine, repositories: Path) -> Walk:
    """The walk of the stage ``folder`` is named after, once it passed the checks. ``states`` are the states
    of the stretch, ``engine`` is the adapter, and ``repositories`` the folder it finds the clone in."""
    stage, walk_folder = folder.name, (folder / WALK_FOLDER).resolve()
    path = walk_folder / RESULT_NAME
    if not path.is_file():
        fail(f"{folder} holds no walk: there is no {path}")
    result = read_document(path, LOCALISE_SCHEMA, "walk_result")
    if result["stage"] != stage:
        fail(f"{folder} holds a walk of the stage {result['stage']}; the folder is named after the stage")
    if stage not in engine.stages:
        fail(f"the engine {type(engine).__name__} has no stage {stage}; name the adapter the walks ran on with "
             "--engine and --engine-path")
    for end, side in (("zero", "older"), ("n", "newer")):
        outcome = result["ends"][end]["outcome"]
        if outcome != "reproduced":
            fail(f"the walk of {stage} does not reproduce its {side} recorded result ({outcome}); "
                 "no case follows from it")
    for finding in result["findings"]:
        if finding["code"] != DID_NOT_RUN:
            fail(f"the walk of {stage} has a finding this script has no rule for, {finding['code']}: "
                 f"{finding['message']}")
    manifest = read_document(check_artifact(walk_folder, result["manifest"]), CHANGES_SCHEMA)
    walked = [manifest["history"]["from"], *(change["id"] for change in manifest["changes"])]
    if walked[0] not in states:
        fail(f"the walk of {stage} starts at {walked[0]}, which is no state of the stretch")
    start = states.index(walked[0])
    for number, state in enumerate(walked, start):
        if number >= len(states):
            fail(f"the walk of {stage} goes on after the last state of the stretch, to {state}")
        if state != states[number]:
            fail(f"the revisions of the walk of {stage} are not the first-parent chain of the stretch: "
                 f"its state {number} is {state}, that of the stretch {states[number]}")
    inputs = read_document(walk_folder / RECORD_NAME, RECORD_SCHEMA, "run_record")["inputs"]

    def recorded(role: str, required: bool = True) -> Path | None:
        artifact = listed_artifact(inputs, role, required, "a walk")
        return check_artifact(walk_folder, artifact) if artifact else None

    prepared = prepare(recorded("older_record"), recorded("newer_record"), engine, repositories,
                       recorded("tolerance", required=False))
    if prepared.older.request["selection"]["mode"] != "full":
        fail(f"the walk of {stage} must run all model points")
    if engine.holdable and ("input_data" not in prepared.hold or any(engine.input_revision(release) != states[0]
                                                                      for release in prepared.releases)):
        fail(f"the walk of {stage} must hold the input data of state 0 of the stretch")
    ask_stage_classes(prepared, engine, repositories)
    result = read_walk_folder(walk_folder, prepared).result
    failed = [state["state"] for state in result["states"] if state["outcome"] != "succeeded"]
    if [finding.get("state") for finding in result["findings"]] != failed or any(
            "diagnostic" not in finding for finding in result["findings"]):
        fail(f"the findings of the walk of {stage} do not account for the states that did not run")
    failures = {start + finding["state"]: finding["diagnostic"]["code"] for finding in result["findings"]}
    for k, state in enumerate(result["states"]):
        response = checked_state(walk_folder, stage, state, engine)
        if start + k in failures and failures[start + k] != failure_code(response):
            fail(f"the failure of state {start + k} of {stage} disagrees with its recorded run")
    for number in (*range(start), *range(start + len(walked), len(states))):
        failures[number] = edge_failure(folder, number, states, engine, repositories)
    classes = {change["id"]: change["class"] for change in manifest["changes"]}
    ran = [start + state["state"] for state in result["states"] if state["outcome"] == "succeeded"]
    return Walk(stage, walk_folder, result, classes, start, ran, engine, repositories, failures)


# What the list counts in the history of the core


@cache
def commits_between(clone: Path, older: str, newer: str) -> list[tuple[str, int]]:
    """The commits the revisions between two states bring in, those of merged side lines included: per commit
    the address of its author and the length of its message, without the white space at its ends."""
    listed = cut_rule.git(clone, "log", "-z", "--no-show-signature", "--encoding=UTF-8", "--format=%ae%n%B",
                          f"{older}..{newer}").stdout.decode("utf-8", "replace")
    parts = [commit.partition("\n") for commit in listed.split("\0") if commit]
    return [(address.strip().lower(), len(message.strip())) for address, _, message in parts]


@cache
def change_size(clone: Path, before: str, revision: str) -> tuple[int, int, int]:
    """The files, the added and the removed lines between two states; a binary file counts as a file without
    lines. The numbers follow from the two states alone: renames are not searched for, and no attributes are
    read, since those of a working tree in the clone or of the user could call a text file binary."""
    listed = cut_rule.git(clone, "-c", f"attr.tree={EMPTY_TREE}", "-c", f"core.attributesFile={os.devnull}",
                          "diff-tree", "-r", "-z", "--numstat", "--no-renames", before, revision)
    files = [entry.split("\t", 2) for entry in listed.stdout.decode("utf-8", "replace").split("\0") if entry]
    added, removed = (sum(int(entry[column]) for entry in files if entry[column] != "-") for column in (0, 1))
    return len(files), added, removed


# The cases


def cases_between(walk: Walk, covered: tuple[int, int], older: int, newer: int, prefix: str, states: list[str],
                  clone: Path) -> list[dict]:
    """The cases of ``walk`` between the states ``older`` and ``newer``, the ends of the sections ``covered``
    after the moves: one per quantity that deviates, in the order of the stage."""
    group = f"{prefix}/{walk.stage}/{section_name(*covered)}"
    left, right = walk.state(older), walk.state(newer)
    compared, rows = compare_in_memory(walk.stage, group, walk.result["tolerance"], left, right)
    if compared["outcome"] != "compared":
        fail(f"the end states {older} and {newer} of {group} cannot be compared: "
             f"{compared['diagnostics'][0]['message']}")
    names = [quantity["name"] for quantity in left.response["quantities"]]
    revisions = states[older + 1:newer + 1]
    # A step leads from a state that ran to the next one that ran, and both ends ran: no step crosses an end.
    steps = [step for step in walk.result["steps"] if older <= walk.start + step["from_state"] < newer]
    hidden = walk.hidden()
    added, removed = (sum(entry["last_period"] - entry["first_period"] + 1 for entry in compared[side])
                      for side in ("added", "removed"))
    cases = []
    for name, deviates, total, size in zip(names, flags(compared, rows, names), *exact_sums(left, right, names)):
        if not deviates:
            continue
        if total is None or size is None:
            fail(f"the sum of the differences of {group}/{name} does not fit a finite number")
        points = [row["model_point_id"] for row in rows if row["quantity"] == name]
        contributing = [{"revisions": step["revisions"], "sum": entry["sum"], "absolute_sum": entry["absolute_sum"]}
                        for step in steps for entry in step["contributions"]
                        if entry["quantity"] == name and entry["contributes"]]
        carried = []
        for revision in (revision for step in contributing for revision in step["revisions"]):
            before = states[states.index(revision) - 1]
            files, lines_added, lines_removed = change_size(clone, before, revision)
            commits = commits_between(clone, before, revision)
            carried.append({"revision": revision, "class": walk.classes[revision],
                            "elements": walk.elements(revision), "files": files,
                            "lines_added": lines_added, "lines_removed": lines_removed, "commits": len(commits),
                            "message_length": sum(length for _, length in commits)})
        cases.append({
            "id": f"{group}/{name}", "group": group, "stage": walk.stage, "sections": list(covered), "quantity": name,
            "older": state_entry(older, states), "newer": state_entry(newer, states),
            "sum": total, "absolute_sum": size,
            "deviating_model_points": len(set(points)), "deviating_coordinates": len(points),
            "added_coordinates": added, "removed_coordinates": removed,
            "contributing_steps": contributing,
            "not_shown": [revision for revision in revisions if revision in hidden],
            "features": {
                "revisions": len(revisions),
                "authors": len({address for address, _ in commits_between(clone, states[older], states[newer])}),
                "contributing_steps": len(contributing),
                "steps_absolute_sum": math.fsum(step["absolute_sum"] for step in contributing),
                "contributing_revisions": carried,
            },
        })
    return cases


def state_entry(number: int, states: list[str]) -> dict:
    return {"state": number, "commit": states[number]}


def counts(cases: list[dict], merged: list[dict]) -> dict:
    """The numbers of cases and of groups, of the sections and of the merged sections."""
    return {"cases": len(cases), "groups": len({case["group"] for case in cases}),
            "merged_cases": len(merged), "merged_groups": len({case["group"] for case in merged})}


def stage_cases(walk: Walk, spans: list[tuple[int, int]], prefix: str, states: list[str],
                clone: Path) -> tuple[dict, list[dict], list[dict]]:
    """The entry of a stage, its cases, and its cases over merged sections. ``spans`` are the sections of the
    rule, before any move."""
    boundaries = [0, *(last for _, last in spans)]
    places = [moved(boundary, walk.ran) for boundary in boundaries]
    dropped, found = [], ([], [])
    sections = [(number, number) for number in range(1, len(spans) + 1)]
    for listed, cases in zip((sections, merged_sections(len(spans))), found):
        for first, last in listed:
            older, newer = places[first - 1], places[last]
            if older == newer:
                dropped.append(section_name(first, last))
            else:
                cases += cases_between(walk, (first, last), older, newer, prefix, states, clone)
    entry = {
        "stage": walk.stage, "walk_result_sha256": sha256_file(walk.folder / RESULT_NAME),
        "tolerance": walk.result["tolerance"],
        "walked": {"first": state_entry(walk.start, states), "last": state_entry(walk.end, states)},
        "did_not_run": [{**state_entry(number, states), "code": code}
                        for number, code in sorted(walk.failures.items())],
        "moves": [{"boundary": number, "from": state_entry(boundary, states), "to": state_entry(place, states)}
                  for number, (boundary, place) in enumerate(zip(boundaries, places)) if boundary != place],
        "dropped": dropped, "counts": counts(*found),
    }
    return entry, *found


# The list


def deltarecon_commit() -> str:
    """The commit the installed DeltaRecon was built from, which is the pin of ``pyproject.toml`` after ``uv sync``."""
    origin = json.loads(metadata.distribution("degelmann-deltarecon").read_text("direct_url.json") or "{}")
    commit = origin.get("vcs_info", {}).get("commit_id")
    if commit is None:
        fail("the installed DeltaRecon names no commit; install the pinned one with: uv sync")
    return commit


def agent_commit(name: str) -> str:
    """The commit of this repository that last changed what a list follows from: this script, the cut rule and
    its script, and the adapter with the modules every adapter shares (``cores/shared/``), both apart from their
    Markdown texts. A later commit that leaves these as they are gives the same list, so the list can be made
    again and compared after it was committed itself. The folder of an adapter is named after its core, with an
    underscore for a hyphen."""
    folders = [f"cores/{name.replace('-', '_')}", "cores/shared"]
    if not (cut_rule.WORKING_TREE / folders[0]).is_dir():
        fail(f"there is no folder {folders[0]} with the adapter of {name}")
    paths = ["cases/case_list.py", "cases/cut_rule.py", "cases/cut_rule.toml", *folders,
             *(f":(exclude,glob){folder}/**/*.md" for folder in folders)]

    def git(*arguments: str) -> str:
        return cut_rule.git(cut_rule.WORKING_TREE, *arguments).stdout.decode("utf-8", "replace").strip()

    if git("rev-parse", "--is-shallow-repository") != "false":
        fail("the history of this repository is cut off (a shallow clone), so the commit a list names is unknown")
    if git("status", "--porcelain", "--untracked-files=all", "--", *paths):
        fail(f"the scripts, the rule, the adapter of {name} or the shared modules hold changes that are not committed; "
             "a list names the commit it follows from, so commit them first")
    commit = git("rev-list", "-1", "HEAD", "--", *paths)
    if not commit:
        fail("no commit of this repository holds the script")
    return commit


def case_list(name: str, core: dict, stretch: str, rule: Path, walks: Path, clone: Path, engine: Engine,
              repositories: Path) -> dict:
    """The case list of one stretch, from the walk folders of its stages."""
    states = cut_rule.chain(clone, name, stretch, core[stretch])
    revisions, length = len(states) - 1, core["target_length"]
    spans = cut_rule.sections(revisions, length)
    cut_rule.check_sections(spans, revisions, f"{name}, {stretch}")
    commits = {"deltarecon_agent_commit": agent_commit(name), "deltarecon_commit": deltarecon_commit()}
    folders = sorted(path for path in walks.iterdir() if path.is_dir()) if walks.is_dir() else []
    if not folders:
        fail(f"{walks} holds no folder of a stage")
    missing = sorted(set(engine.stages) - {folder.name for folder in folders})
    if missing:
        fail(f"{walks} is missing the walks of these stages: {', '.join(missing)}")
    stages, cases, merged = [], [], []
    for folder in folders:
        try:
            walk = read_walk(folder, states, engine, repositories)
            entry, found, over_merged = stage_cases(walk, spans, f"{name}/{stretch}", states, clone)
        except Rejection as rejection:
            fail(f"the walk in {folder} cannot be used: {rejection.message}")
        except (UsageError, OSError) as error:
            fail(f"the walk in {folder} cannot be used: {error}")
        stages.append(entry)
        cases += found
        merged += over_merged
    return {
        "document": "case_list", "core": name, "repository": core["repository"], "stretch": stretch,
        "first": state_entry(0, states), "last": state_entry(revisions, states),
        "target_length": length, "sections": [list(span) for span in spans],
        "cut_rule_sha256": sha256_file(rule), **commits, "counts": counts(cases, merged),
        "stages": stages, "cases": cases, "merged": merged,
    }


def write(output: Path, data: bytes) -> bool:
    """Write the list, or accept the one that is there when it holds the same bytes; whether it was written."""
    if os.path.lexists(output):
        if output.is_file() and output.read_bytes() == data:
            return False
        fail(f"{output} exists and differs from the list these walks give; it stays as it is. Move it away to write "
             "the new one")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(data)
    return True


def report(entry: dict) -> list[str]:
    """What a stage gave, in lines."""
    def number(kind: str) -> str:
        cases, groups = entry["counts"][f"{kind}cases"], entry["counts"][f"{kind}groups"]
        return f"{plural(cases, 'case')} in {plural(groups, 'group')}" if cases else "no case"

    lines = [f"{entry['stage']}: {number('')}; merged sections: {number('merged_')}"]
    lines += [f"  state {state['state']} did not run: {state['code']}" for state in entry["did_not_run"]]
    lines += [f"  boundary {move['boundary']} moved from state {move['from']['state']} to state {move['to']['state']}"
              for move in entry["moves"]]
    return lines + [f"  {name} dropped: no revision is left in it" for name in entry["dropped"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Derive the case list of a stretch from the walks over it.")
    parser.add_argument("core", help="a core of the rule")
    parser.add_argument("stretch", choices=cut_rule.STRETCHES)
    parser.add_argument("--engine", metavar="MODULE:CLASS",
                        help="the adapter the walks ran on, as on the commands of DeltaRecon, with the same default")
    parser.add_argument("--engine-path", metavar="FOLDER",
                        help="the folder that holds the module of the adapter, as on the commands of DeltaRecon")
    parser.add_argument("--walks", type=Path, metavar="FOLDER",
                        help="the folder that holds a folder per stage with the walk in walk/ "
                             "(default for the development stretch: runs/<core>/development)")
    parser.add_argument("--output", type=Path, metavar="FILE",
                        help="the list to write (default for the development stretch: cases/<core>/development.json)")
    parser.add_argument("--repositories", type=Path, metavar="FOLDER",
                        help="the folder that holds the clone of the core (default for the development stretch: "
                             "repositories/ of this repository)")
    parser.add_argument("--rule", type=Path, default=cut_rule.RULE,
                        help="the rule (default: cut_rule.toml beside this script)")
    arguments = parser.parse_args(argv)
    name, stretch, development = arguments.core, arguments.stretch, arguments.stretch == "development"
    cores = cut_rule.load_rule(arguments.rule)
    if name not in cores:
        fail(f"the rule names no core {name}; it names {', '.join(cores)}")
    walks, output, repositories = arguments.walks, arguments.output, arguments.repositories
    if development:
        walks = walks or cut_rule.WORKING_TREE / "runs" / name / stretch
        output = output or cut_rule.WORKING_TREE / "cases" / name / f"{stretch}.json"
        repositories = repositories or cut_rule.REPOSITORIES
    elif None in (walks, output, repositories):
        fail(f"the {stretch} stretch is held back and has no default folders; name --walks, --output and "
             "--repositories")
    else:
        for path, what in ((walks, "the walks"), (output, "the case list")):
            if cut_rule.inside(path, cut_rule.WORKING_TREE):
                fail(f"{path} lies inside the working tree; {what} of a held-back stretch must lie outside it")
    clone = cut_rule.open_clone(name, cores[name], arguments.rule, repositories, development)
    try:
        engine = engine_class(arguments.engine, arguments.engine_path)()
    except UsageError as error:
        fail(str(error))
    document = case_list(name, cores[name], stretch, arguments.rule, walks, clone, engine,
                         engine.repositories_folder(repositories))
    data = document_bytes(document)
    written = write(output, data)
    if development:
        for entry in document["stages"]:
            print("\n".join(report(entry)))
        print(f"{'made' if written else 'accepted'} {output}")
    print(f"cases: {document['counts']['cases']}")
    print(f"SHA-256: {sha256_bytes(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
