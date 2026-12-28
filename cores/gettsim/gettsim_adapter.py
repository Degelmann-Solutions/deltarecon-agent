"""The adapter that connects the GETTSIM core to DeltaRecon.

Select it with

    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim

It answers the protocol of DeltaRecon (``degelmann.deltarecon.protocol``) for the core
``ttsim-dev/gettsim``. It uses the standard library, the protocol module of DeltaRecon, the
``git`` command, and three modules of this repository: ``git_core`` in ``cores/shared/``, which
holds what every adapter does without knowing its core (reading the clone and the descriptor of
the environment, release identities, the history, the files of a revision, the order of the
checks in ``open`` and ``model_point_tables``), and, beside this one, ``gettsim_stages`` (what is
computed from each table) and ``gettsim_worker`` (the script that computes). ``DOMAIN.md`` says
what the results mean. The core itself is never imported here: it runs in a worker process in
the pinned environment of the stretch. Nothing of DeltaRecon is changed.

Stages
------
One stage per table of test input the core ships at the first state of the development
stretch, 16 in all, named ``gettsim_<table>``. The quantities of a stage are the targets the
test module of that state computes from the table. A model point is one row of the table, a
person in a year, with the id ``<table>/<person>/<year>`` and exactly one period, whose index
is the calendar year (time basis ``calendar_year``).

Release identity
----------------
A release is named by four references without an artifact:

- ``code_state`` and ``parameter_set``, both ``git:<repository URL>@<full commit hash>`` of one
  commit, the state commit: its package ``gettsim/`` is the code and the parameters;
- ``input_data``, of the same form: the commit the table of the stage is taken from. It is the
  state commit, or another one when a regression or a walk holds the input data;
- ``engine_version``: ``gettsim-adapter <version>, Python <version>, <module> <version>, ...,
  lock <digits>``: the version of this adapter, the versions the descriptor of the pinned
  environment names, and the first 12 digits of the SHA-256 of the lock the environment was
  built from. An environment built from another lock is another identity, also when the named
  versions stay the same. No revision determines it.

A missing or a surplus reference, two state commits, another repository, a hash that is no
commit of the clone, a commit without the package or without the table of the stage, a commit
whose files the clone does not hold, and an ``engine_version`` other than the present one are
rejected with ``unknown_reference``. ``history``, ``stage_classes``, ``input_revision``,
``state_release`` and ``model_point_tables`` read less of a recorded identity: ``history`` and
``stage_classes`` the two references of the state commit, the other three the reference of the
input data as well. They neither read nor check any other reference, so they take an identity
that names another ``engine_version``, none, or a kind this adapter does not record.

The clone is ``<repositories>/gettsim``; without ``--repositories`` the folder is
``repositories/`` of this repository. ``fetch.py`` creates it as a clipped clone: it ends at the
last state of the development stretch, holds every file of that state and its ancestors, and
stores no remote, so a later commit is no commit of the clone. It is read with ``git``, with
the user's and the system's configuration, replace references and lazy fetching switched off:
nothing is written to it and no network is used. Git honours the switch for lazy fetching
(``GIT_NO_LAZY_FETCH``) from version 2.45 on; with an older Git a partial clone would fetch a
file it lacks.

Renamed names
-------------
The stage lists hold the names of the first state. ``gettsim_stages`` lists the revisions that
rename a column or a table. In a whole state, a commit that has such a revision among its
ancestors, or is it, uses the new name: the state commit in everything passed to the core
(inputs, derived and overriding columns, replaced functions, targets), the input-data commit in
the file name and the header of the table.

In a subset state (see "Changes") the names follow its content. Of the names a column or the
table file has had, the one that stands there applies if it is exactly one; otherwise the name
of the release of the request, by the rule above. A column passed to the core stands as a whole
word in the files of the class ``code``; a column read from the table stands in the header of
that table; the table file is among the files present. Code and table are judged each for
itself, so they may use different names, and the adapter bridges no half of a rename: code that
holds both names is passed the name of the release, and what the core then raises fails the
model points. The export and the model point tables always carry the names of the first state.

Running a state
---------------
``open`` restores the folder ``gettsim/`` of the state commit to ``<scratch>/state`` and the
table of the input-data commit to ``<scratch>/input``, byte for byte from the object store, lays
the contents of enabled elements over both (see "Changes"), writes ``<scratch>/job.json``, and
starts ``gettsim_worker.py`` with the interpreter of the pinned environment. The worker
computes every row of the table, group by group (see ``gettsim_worker``), and writes
``<scratch>/result.json``. The session serves model points, values and parameters from that
result, so a run of a subset of the model points returns the values of a full run. The worker
runs with ``PYTHONHASHSEED=0``, one numeric thread, and no variable of the caller's environment
but ``PATH``.

The pinned environment is ``environments/gettsim-development`` of this repository, built by
``build_environment.py``, or the folder the variable ``GETTSIM_ADAPTER_ENVIRONMENT`` names; a
relative path counts from the folder DeltaRecon is called in.
Its descriptor ``environment.json`` names the interpreter, the versions and the hash of the
lock. A missing environment, or a descriptor that lacks one of them, is a usage error. The
worker reports the versions it imports; when they are not those the release identity names, the
run ends with the outcome ``error`` and names both.

A row whose group raises in the core, or whose value is not a finite number, fails as a model
point. Anything else that goes wrong in the worker ends the run with the outcome ``error``.

The session computes no target on its own (it has no ``project_target``): DeltaRecon rejects a
target-only run with ``target_not_supported``.

Changes
-------
The adapter realises changes of two types of the source ``git``.

A change of the type ``revision`` names a commit: the adapter restores the state after the last
enabled revision. With ``changes.hold`` naming ``input_data``, the one kind it can hold, the
table stays that of the input-data commit of the request; otherwise it is that of the last
enabled revision. A revision of another source is rejected with ``unsupported_realisation``, an
enabled revision that is no commit of the clone with ``invalid_manifest``, both before anything
is restored. A revision state that lacks the package or the table cannot be restored and ends
the run with the outcome ``error``.

A change of the type ``revision_element`` names a part of one commit. DeltaRecon's command
``elements`` splits a commit into them, or every commit after an older state up to a newer one,
which it calls a span. It takes what ``revision_files`` gives for each commit: the files of the
classes ``code`` and ``parameter`` the commit changes against its first parent, and the table of the
stage under each of its file names. A path without a class, a table of another stage, and a path
whose content stays the same, as when only its mode changes, are left out. ``revision_files`` reads
a commit by any name Git reads, as ``describe`` does; a commit without a first parent, a name the
clone lacks, and a tree with a file that is not a regular one or whose content the clone does not
hold are rejected with ``unknown_reference``.

The enabled elements give a subset state: the release of the request with the contents
``degelmann.deltarecon.elements.subset_contents`` computes laid over its files, a table of the stage
over the table of the input-data commit, every other file over the package of the state commit. The
adapter writes no diff code of its own. For elements of one commit, each file they touch must be, in
that release, the file before the commit. For elements of a span, each file that any element of the
span touches, enabled or not, must be that of the older state, except the table when no element of
it is enabled. The table is always the one the worker reads, never the copy in the package of the
state commit.

A set that mixes elements with revisions, elements of two commits that name no span, and a faulty
element are rejected with ``invalid_manifest``, an element of another source with
``unsupported_realisation``, and an element of a span that needs an earlier one the set leaves out
with ``elements_not_applicable``, all before anything is restored. A subset state whose elements
delete the table file and leave no other file name of it ends the run with the outcome ``error``.

Model point tables
------------------
``model_point_tables`` gives one table, named as the stage's table without ``test_dfs_`` and
``.csv`` (``kindergeld``): the table of the state ``open`` restores for the same arguments, the
one the worker reads. That is the table of the input-data commit, of the last enabled revision,
or of the held input-data commit, with the contents of the enabled elements laid over it as
``open`` lays them, through the same function; the package of the state commit is read only
when elements are enabled. The identity is read as ``state_release`` reads it. The operation
reads no pinned environment, starts no worker and writes nothing. It refuses what ``open``
refuses, with the same rejections in the same order, except what it does not read: a missing
environment, and an identity that names another ``engine_version``, none, or a kind this adapter
does not record (see "Release identity"). In that order it refuses a revision of another source
first, then an identity it cannot read, the clone, the two commits and their files, and the
enabled changes. A revision state that cannot be restored and elements that leave no table raise
``RuntimeError``, as they end a run with an error.

The table is read as the worker reads it, with the ``csv`` module from the bytes of the state,
decoded as UTF-8 with an optional byte order mark: the first row is the header; an empty line and
a line of blanks and tabs are skipped; the fields of a row are read by the positions of the
columns the worker reads, a field a row lacks is the empty text, and a surplus field is not read.
The first column is ``model_point_id``, the id ``<table>/<person>/<year>`` composed as the worker
composes it. The further columns are those the worker reads, in the order of the table: the
person, the year, the month where the stage has one, and the inputs of the stage list; a name the
header holds twice is read from its first column, and no other column is given. Each column
carries its name of the first state and the kind ``gettsim_stages.column_kind`` gives that name.
A value is the text that stands in the table; no value is taken for a placeholder. The table
holds every row, also the rows of model points a run leaves out.

The person and the year are read under the reader grammar of the number format of DeltaRecon,
as the whole numbers pandas and the worker make of them: ``1.0`` is 1. A row whose person or year
is no whole number under that grammar has no id: its first column is the empty text, its other
values are given as they stand. A table that holds an id twice is given as it stands as well.
What becomes of such a row is DeltaRecon's matter: it leaves the row out and names it when the
row belongs to no model point of the run, and refuses the table otherwise. A header that lacks a
column the worker reads and a table that is not UTF-8 raise ``RuntimeError``.

History
-------
The revision of a release identity is its state commit. The history between two identities is
the first-parent chain from the newer state commit back to the older one. The class of a
touched path, without rename detection:

- ``gettsim/parameters/*.yaml`` is ``parameter``;
- ``gettsim/**/*.py`` outside ``gettsim/tests/`` is ``code``;
- ``gettsim/tests/test_data/*.csv`` is ``data``;
- every other path has no class.

The classes follow the paths: a value set by law that stands in a Python module counts as
``code``. A clone whose history is cut off (a shallow clone) is a usage error, for ``history``,
``stage_classes`` and ``revision_files``, found before the clone is asked for a commit.

``history`` is the same for every stage: a revision that changes the table of one stage carries
``data`` in the history of all of them. ``stage_classes`` says what a revision changes for one
stage, for the revisions of the same history: the classes of the paths ``revision_files`` gives
for the stage, that is of the paths of the classes ``code`` and ``parameter`` and of the table of
the stage under each of its file names, each only when its content differs from the first parent.
A revision that changes no such path is not named. DeltaRecon asks for it when a walk or a search
holds ``input_data``, and then names, beside every revision that touches a table, those that
change the table of the stage. It refuses what ``history`` refuses. It compares the object ids of
the two trees and reads no content, so it does not refuse a commit whose files the clone does
not hold, or a file that is not a regular one, as ``revision_files`` does.

Options
-------
None. Any ``--engine-option`` is a usage error, before anything is read.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from degelmann.deltarecon.protocol import (DomainReference, ModelPointFailure, ModelPointTable, Rejection,
                                           StageDeclaration, TableColumn)

# ``--engine-path`` names this folder alone; the modules every adapter shares lie beside it.
SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import gettsim_stages as declared
import git_core

# Part of ``engine_version``. Raise it with every change of the adapter, the worker, the stage lists or
# the modules in ``cores/shared/`` that can change a result: nothing else tells a record of the older
# code from a new one.
ADAPTER_VERSION = "1"
REPOSITORY_URL = "https://github.com/ttsim-dev/gettsim"
PACKAGE = "gettsim"                        # the folder of the core's package in its repository
PARAMETER_FOLDER = "gettsim/parameters"
ROOT = Path(__file__).resolve().parents[2]
REPOSITORIES = ROOT / "repositories"
ENVIRONMENT_VARIABLE = "GETTSIM_ADAPTER_ENVIRONMENT"
DEFAULT_ENVIRONMENT = ROOT / "environments" / "gettsim-development"
WORKER = Path(__file__).resolve().parent / "gettsim_worker.py"
# The reader grammar of the number format of DeltaRecon: a person and a year of a model point
# table are read under it.
READER_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?")
BLANKS = " \t"  # a line of these alone is skipped, as pandas skips it

CORE = git_core.GitCore(
    name="GETTSIM", adapter=f"gettsim-adapter {ADAPTER_VERSION}", repository_url=REPOSITORY_URL, clone_name="gettsim",
    kinds=("code_state", "parameter_set", "input_data"), state_kinds=("code_state", "parameter_set"),
    folders=(PACKAGE,), environment_variable=ENVIRONMENT_VARIABLE,
    fetch_hint="uv run python cores/gettsim/fetch.py",
    build_hint="uv run python cores/gettsim/build_environment.py")
# The shared parts under the names this module and its tests call them by.
DESCRIPTOR = git_core.DESCRIPTOR
_versions, _clone, _tree, _blobs = git_core.versions, CORE.clone, CORE.tree, CORE.blobs


def _environment() -> git_core.Environment:
    """The pinned environment: the folder the variable names, else the one of this repository."""
    return CORE.environment(DEFAULT_ENVIRONMENT)


# --- the names of a state --------------------------------------------------------------------


def _translator(git_dir: Path, revision: str, renames):
    """The names of the first state as the commit ``revision`` has them: a rename applies when its
    revision is ``revision`` or one of its ancestors. The rule of a whole state, and the fallback
    of a subset state."""
    applied = [rename for rename in renames
               if CORE.git(git_dir, "merge-base", "--is-ancestor", rename.revision, revision).returncode == 0]

    def translate(name: str) -> str:
        for rename in applied:
            if name == rename.old:
                name = rename.new
        return name
    return translate


def _names(name: str, renames) -> list[str]:
    """``name`` and every name the renames give it, in their order: the names it has had."""
    names = [name]
    for rename in renames:
        if rename.old in names and rename.new not in names:
            names.append(rename.new)
    return names


def _standing(names: list[str], stands, fallback: str) -> str:
    """The one of ``names`` that stands in the content, else ``fallback``."""
    found = [name for name in names if stands(name)]
    return found[0] if len(found) == 1 else fallback


def _by_content(stands, fallback):
    """The names of the first state as a content has them: of the names a column has had, the
    one that stands in it if it is exactly one, else the name ``fallback`` gives."""
    cache: dict[str, str] = {}

    def translate(name: str) -> str:
        if name not in cache:
            names = _names(name, declared.COLUMN_RENAMES)
            cache[name] = fallback(name) if len(names) == 1 else _standing(names, stands, fallback(name))
        return cache[name]
    return translate


def path_class(path: str) -> str | None:
    """The class of a path of the repository: ``data``, ``parameter``, ``code``, or none."""
    folder, _, name = path.rpartition("/")
    if folder == PARAMETER_FOLDER and name.endswith(".yaml"):
        return "parameter"
    if folder == declared.TABLE_FOLDER and name.endswith(".csv"):
        return "data"
    if path.startswith(f"{PACKAGE}/") and name.endswith(".py") and not path.startswith(f"{PACKAGE}/tests/"):
        return "code"
    return None


# --- a state ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class State:
    """What a run restores: the package of the state commit and the table of the input-data commit,
    by path and object id, and the names both commits use. For a subset state ``_subset`` lays
    the changed contents over these files and sets the names its content holds."""

    package: dict[str, str]
    table_file: str
    table: str
    at_code: object   # the name of the first state as the code of the state has it
    at_data: object   # the same for the table of the state
    tables: tuple[str, ...]  # the paths of the table of the stage under each file name it has had

    def object_id(self, path: str) -> str | None:
        """The object id of a file as the run computes from it, ``None`` when there is none: the table
        of the stage is the one of the input-data commit the worker reads, never the copy in the
        package of the state commit."""
        if path in self.tables:
            return self.table if path == f"{declared.TABLE_FOLDER}/{self.table_file}" else None
        return self.package.get(path)


def _locate(git_dir: Path, stage: declared.Stage, revision: str, input_revision: str) -> State:
    """The files of the state. Raises ``unknown_reference`` when a commit, the package, the table,
    or the content of a file is not there."""
    for commit in (revision, input_revision):
        CORE.require_commit(git_dir, commit)
    files = _tree(git_dir, revision, PACKAGE)
    if f"{PACKAGE}/__init__.py" not in files:
        raise Rejection("unknown_reference", f"The commit {revision} holds no package {PACKAGE}/.")
    CORE.require_regular(revision, files)
    at_data = _translator(git_dir, input_revision, declared.COLUMN_RENAMES)
    table_file = _translator(git_dir, input_revision, declared.TABLE_RENAMES)(stage.file)
    table_path = f"{declared.TABLE_FOLDER}/{table_file}"
    found = _tree(git_dir, input_revision, table_path)
    if table_path not in found or found[table_path][0] not in ("100644", "100755"):
        raise Rejection("unknown_reference", f"The commit {input_revision} lacks the table {table_path} of the "
                        f"stage {stage.id}.")
    package = {path: object_id for path, (_, object_id) in files.items()}
    CORE.require_contents(git_dir, [*package.values(), found[table_path][1]], f"{revision} and {input_revision}")
    return State(package, table_file, found[table_path][1],
                 _translator(git_dir, revision, declared.COLUMN_RENAMES), at_data, tuple(_table_paths(stage)))


def _job(stage: declared.Stage, state: State, environment: git_core.Environment, scratch: Path) -> dict:
    """The job of the worker: where the state lies and what the stage computes, in the names of
    the two commits."""
    code, data = state.at_code, state.at_data
    return {
        "state": str(scratch / "state"),
        "table": str(scratch / "input" / state.table_file),
        "result": str(scratch / "result.json"),
        "modules": list(environment.modules),
        "parameters": PARAMETER_FOLDER,
        "stage": {
            "table": stage.table,
            "person": data(declared.PERSON), "year": data(declared.YEAR),
            "month": data(stage.month) if stage.month is not None else None,
            "inputs": [[data(name), code(name)] for name in stage.inputs],
            "targets": [[name, code(name)] for name in stage.targets],
            "overriding": [code(name) for name in stage.overriding],
            "derived": [{"name": code(d.name), "of": code(d.of), "by": code(d.by), "times": d.times}
                        for d in stage.derived],
            "replaced": [{"name": code(r.name), "of": code(r.of), "by": code(r.by)} for r in stage.replaced],
            "date": stage.date, "calls": stage.calls,
        },
    }


def _table_paths(stage: declared.Stage) -> list[str]:
    """The paths of the table of ``stage`` under each file name it has had."""
    return [f"{declared.TABLE_FOLDER}/{name}" for name in _names(stage.file, declared.TABLE_RENAMES)]


def _uses(stage: declared.Stage, path: str) -> bool:
    """Whether a run of ``stage`` uses the path of a revision: the code, the parameters, and the table
    of the stage under each file name it has had, but no table of another stage."""
    return path_class(path) in ("code", "parameter") or path in _table_paths(stage)


def _subset(stage: declared.Stage, state: State, package: dict[str, bytes], table: bytes,
            changed: dict[str, bytes | None]) -> tuple[State, dict[str, bytes], bytes]:
    """The subset state: the contents ``changed`` laid over the package and the table of ``state``,
    with the names its content holds. A path of the stage's table lies over the table the worker
    reads, every other path over the package. Of the names a column or the table file has had, the
    one that stands in the content applies when it is exactly one, else the name of ``state``: the
    table file among the files present, a column in the header of that table and, as a whole word,
    in the files of the class ``code``. Raises ``RuntimeError`` when no table file is present."""
    tables = _table_paths(stage)
    inputs, package = {f"{declared.TABLE_FOLDER}/{state.table_file}": table}, dict(package)
    for path, content in changed.items():
        files = inputs if path in tables else package
        if content is None:
            files.pop(path, None)
        else:
            files[path] = content
    table_file = _standing(_names(stage.file, declared.TABLE_RENAMES),
                           lambda name: f"{declared.TABLE_FOLDER}/{name}" in inputs, state.table_file)
    table_path = f"{declared.TABLE_FOLDER}/{table_file}"
    if table_path not in inputs:
        present = sorted(path for path in tables if path in inputs)
        raise RuntimeError(f"the enabled elements leave no table of the stage {stage.id}: {table_path} is deleted, "
                           + (f"and the files {', '.join(present)} leave its file name open" if present else
                              "and no other file name of the table is present"))
    header = next(csv.reader(io.StringIO(inputs[table_path].decode("utf-8-sig", "replace"), newline="")), [])
    code = "\n".join(content.decode("utf-8", "replace") for path, content in sorted(package.items())
                     if path_class(path) == "code")

    def in_code(name: str) -> bool:
        return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", code) is not None

    named = replace(state, table_file=table_file, at_code=_by_content(in_code, state.at_code),
                    at_data=_by_content(header.__contains__, state.at_data))
    return named, package, inputs[table_path]


def _contents(git_dir: Path, stage: declared.Stage, state: State, changed: dict[str, bytes | None] | None,
              package: bool = True) -> tuple[State, dict[str, bytes], bytes]:
    """The state with the contents ``changed`` laid over it (see ``_subset``): its names, the
    contents of its package, and its table, the one the worker reads. Without ``package`` and
    without a changed content the package is not read and is given empty."""
    paths = sorted(state.package) if package or changed else []
    contents = _blobs(git_dir, [state.package[path] for path in paths] + [state.table])
    files, table = dict(zip(paths, contents)), contents[-1]
    if changed:
        state, files, table = _subset(stage, state, files, table, changed)
    return state, files, table


def _compute(git_dir: Path, stage: declared.Stage, state: State, environment: git_core.Environment,
             scratch: Path, changed: dict[str, bytes | None] | None = None) -> dict:
    """Restore the state into ``scratch``, with the contents ``changed`` laid over it (see
    ``_subset``), run the worker there, and return its result."""
    state, package, table = _contents(git_dir, stage, state, changed)
    for path, content in sorted(package.items()):
        file = (scratch / "state").joinpath(*path.split("/"))
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    (scratch / "input").mkdir()
    (scratch / "input" / state.table_file).write_bytes(table)
    job = _job(stage, state, environment, scratch)
    (scratch / "job.json").write_text(json.dumps(job, ensure_ascii=False), "utf-8")
    # Nothing of the caller's environment reaches the core but the search path of programs.
    variables = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(scratch), "LC_ALL": "C.UTF-8",
                 "PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8", "OMP_NUM_THREADS": "1",
                 "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    done = subprocess.run([str(environment.interpreter), "-s", "-B", str(WORKER), str(scratch / "job.json")],
                          cwd=scratch, env=variables, capture_output=True)
    try:
        result = json.loads(Path(job["result"]).read_text("utf-8"))
    except (OSError, ValueError):
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"the worker ended with status {done.returncode} and wrote no result"
                           + (f": {lines[-1].strip()}" if lines else "")) from None
    imported = _versions(result.get("python"), result.get("modules"))
    if imported != environment.versions:
        raise RuntimeError(f"the worker imports {imported}; the release identity names {environment.versions}")
    if "error" in result:
        raise RuntimeError(f"the worker cannot compute the state: {result['error']}")
    return result


# --- the model point table -------------------------------------------------------------------


def _whole(text: str) -> int | None:
    """The whole number ``text`` writes under the reader grammar of the number format, as pandas
    and the worker read it: ``1.0`` is 1. ``None`` when it writes none."""
    value = float(text) if READER_NUMBER.fullmatch(text) else None
    return int(value) if value is not None and value.is_integer() else None


def model_point_table(stage: declared.Stage, content: bytes, at_data=None) -> ModelPointTable:
    """The model point table of ``stage`` from the bytes of its table, read as the worker reads it.

    ``at_data`` gives the name in the header for a name of the first state; without it the header
    holds the names of the first state. The header is the first row; an empty line and a line of
    blanks are skipped. The first column is the model point id ``<table>/<person>/<year>``. The
    further columns are those the worker reads, in the order of the table, each under its name
    of the first state with the kind ``gettsim_stages.column_kind`` gives; a name the header holds
    twice names its first column. A value is the text that stands in the table, the empty text for
    a field a row lacks. The id of a row whose person or year is no whole number of the number format
    is the empty text. Raises ``RuntimeError`` for a table that is not UTF-8 and a header without a
    column the worker reads."""
    at_data = at_data or (lambda name: name)
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise RuntimeError(f"the table of the stage {stage.id} is not UTF-8: {error}") from None
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, [])
    absent = [at_data(name) for name in stage.read if at_data(name) not in header]
    if absent:
        raise RuntimeError(f"the table of the stage {stage.id} lacks the column {absent[0]}")
    position = {name: header.index(at_data(name)) for name in stage.read}
    names = sorted(stage.read, key=position.__getitem__)
    rows = []
    for row in reader:
        if not row or (len(row) == 1 and not row[0].strip(BLANKS)):
            continue
        values = {name: row[position[name]] if position[name] < len(row) else "" for name in names}
        person, year = _whole(values[declared.PERSON]), _whole(values[declared.YEAR])
        model_point_id = "" if person is None or year is None else "%s/%d/%d" % (stage.table, person, year)
        rows.append((model_point_id, *(values[name] for name in names)))
    columns = [TableColumn(name, declared.column_kind(name)) for name in (declared.MODEL_POINT_ID, *names)]
    return ModelPointTable(stage.table, tuple(columns), tuple(rows))


class GettsimSession:
    """One state of a stage: the result of the worker for the whole table."""

    time_basis = declared.TIME_BASIS

    def __init__(self, stage: declared.Stage, result: dict, scratch: Path):
        self.quantities = stage.quantities
        self._parameters = result["parameters"]
        self._entries = result["model_points"]
        self._by_id = {entry["id"]: entry for entry in self._entries}
        # A message names no folder of one run.
        self._scratch = sorted({str(scratch), str(scratch.resolve())}, key=len, reverse=True)

    def model_point_ids(self) -> list[str]:
        return [entry["id"] for entry in self._entries]

    def project(self, model_point_id: str) -> list[tuple[int, list[float]]]:
        """The one period of the model point, the calendar year of its row, with one value per quantity."""
        entry = self._by_id[model_point_id]
        if "failure" in entry:
            message = entry["failure"]
            for folder in self._scratch:
                message = message.replace(folder, "<scratch>")
            raise ModelPointFailure(message)
        return [(entry["period"], list(entry["values"]))]

    def parameters(self) -> list[dict]:
        """Every leaf of the YAML parameter files of the restored state, as a scalar: those of the
        state commit, with the contents of enabled elements laid over them in a subset state."""
        return self._parameters


class GettsimAdapter(git_core.GitAdapter):
    """The adapter of the GETTSIM core. One worker process computes a state; the worker count is
    accepted and ignored."""

    core = CORE
    stages = {stage.id: StageDeclaration(DomainReference(f"deltarecon-agent/{stage.id}", "1"), stage.targets)
              for stage in declared.STAGES.values()}
    determines = frozenset(CORE.kinds)

    def __init__(self, workers=None):
        """``workers`` is the worker count of the command line; it is not used."""

    def repositories_folder(self, given) -> Path:
        return Path(given) if given is not None else REPOSITORIES

    def path_class(self, path) -> str | None:
        return path_class(path)

    def uses(self, stage, path) -> bool:
        return _uses(declared.STAGES[stage], path)

    def environment(self) -> git_core.Environment:
        return _environment()

    def locate(self, git_dir, stage, revision, input_revision) -> State:
        return _locate(git_dir, declared.STAGES[stage], revision, input_revision)

    def session(self, git_dir, stage, state, environment, scratch, changed) -> GettsimSession:
        declaration = declared.STAGES[stage]
        return GettsimSession(declaration, _compute(git_dir, declaration, state, environment, scratch, changed),
                              scratch)

    def tables(self, git_dir, stage, state, changed) -> tuple[ModelPointTable, ...]:
        """The one table of the stage. The package of the state commit is read only when elements are
        enabled; see "Model point tables"."""
        declaration = declared.STAGES[stage]
        state, _, table = _contents(git_dir, declaration, state, changed, package=False)
        return (model_point_table(declaration, table, state.at_data),)
