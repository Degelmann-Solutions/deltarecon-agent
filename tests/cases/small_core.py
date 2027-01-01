"""A small core and the engine that connects it to DeltaRecon, for the tests of the case list.

The core is a Git repository that ``test_case_list.py`` writes. Its stages are the keys of
``QUANTITIES``. A commit holds

- ``<stage>.json``, class ``code``: per quantity its value per unit in each period, and ``runs``,
  false on a state on which no model point of the stage can be calculated;
- ``points.csv`` (``id,units``), class ``data``: the model points of every stage, the input data a
  walk holds;
- ``notes.csv``, class ``data``, which no stage reads;
- any other file, without a class.

The engine reads the clone ``small`` in the folder ``--repositories`` names. It uses the protocol
of DeltaRecon alone, and the first parents of the history are its main line. It names the files of a
revision, so that the list can count its elements, and runs any of them on the state before them.
:class:`FixedInputs` is the same core with input data no revision holds.
"""
from __future__ import annotations

import csv
import json
import subprocess
from contextlib import contextmanager
from pathlib import Path

from degelmann.deltarecon.elements import subset_contents
from degelmann.deltarecon.protocol import (ChangedFile, DomainReference, History, ModelPointFailure, Revision,
                                           RevisionFiles, StageDeclaration)

CLONE = "small"
QUANTITIES = {"alpha": ("claims", "premium"), "beta": ("reserve",), "gamma": ("cost",)}
CLASSES = {"points.csv": "data", "notes.csv": "data", **{f"{stage}.json": "code" for stage in QUANTITIES}}


def git(repositories: Path, *arguments: str) -> str:
    done = subprocess.run(["git", "-C", str(repositories / CLONE), *arguments], capture_output=True, check=True)
    return done.stdout.decode("utf-8")


class Session:
    """One state of a stage: its values and the model points of the input data."""

    time_basis = "projection_year"

    def __init__(self, stage: str, values: dict, points: str):
        self.quantities = [(name, "EUR") for name in QUANTITIES[stage]]
        self.values = values
        self.units = {row["id"]: float(row["units"]) for row in csv.DictReader(points.splitlines())}

    def model_point_ids(self) -> list[str]:
        return list(self.units)

    def project(self, model_point_id: str) -> list[tuple[int, list[float]]]:
        if not self.values["runs"]:
            raise ModelPointFailure("this state does not run")
        per_period = zip(*(self.values[name] for name, _ in self.quantities), strict=True)
        return [(period, [self.units[model_point_id] * value for value in values])
                for period, values in enumerate(per_period)]

    def parameters(self) -> list[dict]:
        return []


class SmallCore:
    stages = {stage: StageDeclaration(DomainReference(f"small/{stage}", "1"), names)
              for stage, names in QUANTITIES.items()}
    realisations = frozenset({"revision", "revision_element"})
    determines = frozenset({"code_state", "input_data"})
    holdable = {"input_data": frozenset({"data"})}

    def __init__(self, workers=None):
        """The small core has no use for workers."""

    def repositories_folder(self, given):
        return Path(given)

    @staticmethod
    def _identity(label: str, code: str, inputs: str) -> dict:
        return {"label": label, "references": [{"kind": "code_state", "value": code},
                                               {"kind": "input_data", "value": inputs},
                                               {"kind": "engine_version", "value": "small-core 1"}]}

    @staticmethod
    def _state(release: dict, kind: str) -> str:
        (value,) = [reference["value"] for reference in release["references"] if reference["kind"] == kind]
        return value

    def describe(self, stage, label, revision, options, repositories, input_revision=None):
        state = git(repositories, "rev-parse", "--verify", f"{revision}^{{commit}}").strip()
        return self._identity(label, state, input_revision or state)

    def input_revision(self, release):
        return self._state(release, "input_data")

    def state_release(self, base, revision, hold, repositories):
        inputs = self._state(base, "input_data")
        if revision is None:
            return self._identity(base["label"], self._state(base, "code_state"), inputs)
        return self._identity(base["label"], revision, inputs if "input_data" in hold else revision)

    def resolve(self, stage, release, repositories):
        """Every state of the clone can be restored."""

    def _touched(self, older: dict, newer: dict, repositories: Path) -> dict[str, set[str]]:
        """Per revision of the main line between the two states the files it changes, oldest first."""
        first, last = (self._state(release, "code_state") for release in (older, newer))
        line = git(repositories, "rev-list", "--first-parent", "--reverse", f"{first}..{last}").split()
        return {after: set(git(repositories, "diff-tree", "-r", "--name-only", before, after).splitlines())
                for before, after in zip([first, *line], line)}

    def history(self, older, newer, repositories):
        revisions = tuple(Revision(revision, git(repositories, "show", "--no-patch", "--format=%B", revision),
                                   frozenset(CLASSES[name] for name in files & CLASSES.keys()))
                          for revision, files in self._touched(older, newer, repositories).items())
        return History("git", self._state(older, "code_state"), self._state(newer, "code_state"), revisions)

    def revision_files(self, stage, revision, repositories):
        before = git(repositories, "rev-parse", "--verify", f"{revision}^1").strip()
        touched = git(repositories, "diff-tree", "-r", "--name-only", before, revision).splitlines()
        used = [name for name in touched if name in ("points.csv", f"{stage}.json")]
        old, new = ([git(repositories, "show", f"{state}:{name}").encode("utf-8") for name in used]
                    for state in (before, revision))
        return RevisionFiles("git", before, revision, tuple(map(ChangedFile, used, map(CLASSES.get, used), old, new)),
                             tuple(name for name in touched if name not in used))

    def stage_classes(self, stage, older, newer, repositories):
        return {revision: frozenset(CLASSES[name] for name in files & {"points.csv", f"{stage}.json"})
                for revision, files in self._touched(older, newer, repositories).items()}

    @contextmanager
    def open(self, stage, release, enabled, manifest_dir, repositories, hold=frozenset()):
        elements = bool(enabled) and enabled[-1]["realisation"]["type"] == "revision_element"
        if enabled and not elements:
            release = self.state_release(release, enabled[-1]["realisation"]["revision"], hold, repositories)
        code = self._state(release, "code_state")
        files = {name: git(repositories, "show", f"{code}:{name}").encode("utf-8")
                 for name in (f"{stage}.json", "points.csv")}
        changed = subset_contents(enabled, "git", lambda revision: self.revision_files(stage, revision, repositories),
                                  files.get) if elements else {}
        values = json.loads(changed.get(f"{stage}.json", files[f"{stage}.json"]))
        yield Session(stage, values, git(repositories, "show", f"{self._state(release, 'input_data')}:points.csv"))


class FixedInputs(SmallCore):
    """The small core on model points of its own, the same at every state: no identity names input data, no
    kind can be held, and ``points.csv`` has no class."""

    determines = frozenset({"code_state"})
    holdable = {}

    @staticmethod
    def _identity(label, code, inputs):
        return {"label": label, "references": [{"kind": "code_state", "value": code},
                                               {"kind": "engine_version", "value": "small-core 1, points 1"}]}

    def input_revision(self, release):
        return self._state(release, "code_state")

    def state_release(self, base, revision, hold, repositories):
        return self._identity(base["label"], revision or self._state(base, "code_state"), "")

    def history(self, older, newer, repositories):
        history = super().history(older, newer, repositories)
        return History(history.source, history.older, history.newer, tuple(
            Revision(revision.id, revision.message, revision.classes - {"data"}) for revision in history.revisions))

    def revision_files(self, stage, revision, repositories):
        files = super().revision_files(stage, revision, repositories)
        return RevisionFiles(files.source, files.before, files.revision,
                             tuple(file for file in files.files if file.change_class != "data"),
                             (*files.left_out, *(file.path for file in files.files if file.change_class == "data")))

    def stage_classes(self, stage, older, newer, repositories):
        return {revision: classes - {"data"} for revision, classes in
                super().stage_classes(stage, older, newer, repositories).items() if classes - {"data"}}

    @contextmanager
    def open(self, stage, release, enabled, manifest_dir, repositories, hold=frozenset()):
        code = enabled[-1]["realisation"]["revision"] if enabled else self._state(release, "code_state")
        values = json.loads(git(repositories, "show", f"{code}:{stage}.json"))
        yield Session(stage, values, "id,units\np1,1\np2,2\n")
