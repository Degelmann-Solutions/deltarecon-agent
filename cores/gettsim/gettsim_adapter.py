"""The adapter that connects the GETTSIM core to DeltaRecon.

Select it with

    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim

It answers the protocol of DeltaRecon (``degelmann.deltarecon.protocol``) for the core
``ttsim-dev/gettsim``. It uses the standard library, the protocol module and the elements
module of DeltaRecon (``degelmann.deltarecon.elements``, which splits a revision and gives the
content of a subset of it), the ``git`` command, and the two modules beside it:
``gettsim_stages`` (what is computed from each table) and ``gettsim_worker`` (the script that
computes). ``DOMAIN.md`` says what the results mean. The core
itself is never imported here: it runs in a worker process in the pinned environment of the
stretch. Nothing of DeltaRecon is changed.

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
lock. A missing environment, or a descriptor that lacks one of them, is a usage error. The worker reports the versions it imports; when they are not
those the release identity names, the run ends with the outcome ``error`` and names both.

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

A change of the type ``revision_element`` names a part of one commit; DeltaRecon's command
``elements`` splits a commit into them, from what ``revision_files`` gives: the files of the
classes ``code`` and ``parameter`` the commit changes against its first parent, and the table of
the stage under each of its file names. A path without a class, a table of another stage, and a
path whose content stays the same, as when only its mode changes, are left out. The enabled
elements give a subset state: the release of the request with the contents
``degelmann.deltarecon.elements.subset_contents`` computes laid over its files, a table of the
stage over the table of the input-data commit, every other file over the package of the state
commit. The adapter writes no diff code of its own. A file an element touches must be, in that
release, the file before the commit; for the table that is the table the worker reads, never
the copy in the package of the state commit. A set that mixes elements with revisions, elements
of two commits, and a faulty element are rejected with ``invalid_manifest``, an element of
another source with ``unsupported_realisation``, all before anything is restored. A subset state
whose elements delete the table file and leave no other file name of it ends the run with the
outcome ``error``. ``revision_files`` reads a commit by any name Git reads, as ``describe``
does; a commit without a first parent, a name the clone lacks, and a tree with a file that is
not a regular one or whose content the clone does not hold are rejected with
``unknown_reference``.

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
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from degelmann.deltarecon.elements import REVISION_ELEMENT, subset_contents
from degelmann.deltarecon.protocol import (SCRATCH_PREFIX, ChangedFile, DomainReference, History,
                                           ModelPointFailure, ModelPointTable, Rejection, Revision, RevisionFiles,
                                           StageDeclaration, TableColumn, UsageError)

import gettsim_stages as declared

# Part of ``engine_version``. Raise it with every change of the adapter, the worker or the stage
# lists that can change a result: nothing else tells a record of the older code from a new one.
ADAPTER_VERSION = "1"
LOCK_DIGITS = 12  # how much of the SHA-256 of the environment's lock ``engine_version`` names
SOURCE = "git"
REPOSITORY_URL = "https://github.com/ttsim-dev/gettsim"
CLONE_NAME = "gettsim"
PACKAGE = "gettsim"                        # the folder of the core's package in its repository
PARAMETER_FOLDER = "gettsim/parameters"
KINDS = ("code_state", "parameter_set", "input_data")  # the kinds one revision fixes, in identity order
STATE_KINDS = ("code_state", "parameter_set")          # the kinds that name the state commit
REVISION_VALUE = re.compile(r"git:(?P<repository>[^@\s]+)@(?P<revision>[0-9a-f]{40})")
FULL_HASH = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
ROOT = Path(__file__).resolve().parents[2]
REPOSITORIES = ROOT / "repositories"
ENVIRONMENT_VARIABLE = "GETTSIM_ADAPTER_ENVIRONMENT"
DEFAULT_ENVIRONMENT = ROOT / "environments" / "gettsim-development"
DESCRIPTOR = "environment.json"
WORKER = Path(__file__).resolve().parent / "gettsim_worker.py"
FETCH_HINT = "uv run python cores/gettsim/fetch.py"
BUILD_HINT = "uv run python cores/gettsim/build_environment.py"
# The reader grammar of the number format of DeltaRecon: a person and a year of a model point
# table are read under it.
READER_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?")
BLANKS = " \t"  # a line of these alone is skipped, as pandas skips it


# --- the clone -----------------------------------------------------------------------------


def _git(git_dir: Path, *arguments: str, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    """Run ``git`` on the repository ``git_dir``, reading only: no configuration of the user or
    the system, no replace references, no lazy fetch, no prompt, no lock."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1",
                   "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    try:
        return subprocess.run(["git", f"--git-dir={git_dir}", *arguments], input=stdin, capture_output=True,
                              env=environment)
    except FileNotFoundError:
        raise UsageError("the git command is not found; the GETTSIM adapter reads its clone with it") from None


def _clone(repositories: Path) -> Path:
    """The Git folder of the clone below ``repositories``. It is named explicitly, so that Git
    never looks for a repository in a folder above."""
    clone = Path(repositories).resolve() / CLONE_NAME
    if (clone / ".git").exists():
        git_dir = clone / ".git"
    elif (clone / "HEAD").is_file() and (clone / "objects").is_dir():
        git_dir = clone
    else:
        raise Rejection("unknown_reference", f"There is no clone of {REPOSITORY_URL} at {clone}. "
                        f"Create it with: {FETCH_HINT}")
    if _git(git_dir, "rev-parse", "--git-dir").returncode:
        raise Rejection("unknown_reference", f"The clone at {clone} cannot be read as a Git repository.")
    return git_dir


def _is_commit(git_dir: Path, revision: str) -> bool:
    return bool(FULL_HASH.fullmatch(revision)) and not _git(git_dir, "cat-file", "-e",
                                                            f"{revision}^{{commit}}").returncode


def _require_commit(git_dir: Path, revision: str) -> None:
    if not _is_commit(git_dir, revision):
        raise Rejection("unknown_reference", f"The clone of {REPOSITORY_URL} holds no commit {revision}.")


def _named_commit(git_dir: Path, name: str) -> str:
    """The full hash of the commit ``name`` names, as Git reads a revision."""
    done = _git(git_dir, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}")
    revision = done.stdout.decode("ascii", "replace").strip()
    if not name or done.returncode or not FULL_HASH.fullmatch(revision):
        raise Rejection("unknown_reference", f"The clone of {REPOSITORY_URL} holds no commit named {name!r}.")
    return revision


def _refuse_cut_off(git_dir: Path, repositories: Path) -> None:
    """A shallow clone lacks parents, so its main line would end early."""
    if _git(git_dir, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true":
        raise UsageError(f"the history of the clone of {REPOSITORY_URL} is cut off (a shallow clone); the "
                         f"history of revisions is read from a complete clone. Move "
                         f"{Path(repositories).resolve() / CLONE_NAME} away and make the clone with: {FETCH_HINT}")


def _touched(git_dir: Path, parent: str, revision: str) -> dict[str, bool]:
    """The paths that differ between the commit ``revision`` and ``parent``, without rename detection,
    each with whether its content differs: it does not where the mode of the file alone changed."""
    done = _git(git_dir, "diff-tree", "-r", "--no-renames", "--raw", "--no-abbrev", "-z", parent, revision)
    if done.returncode:
        raise Rejection("unknown_reference", f"The difference of the commit {revision} to its first "
                        "parent cannot be read.")
    # One entry is two fields: ":<mode> <mode> <object id> <object id> <status>" and the path.
    fields = done.stdout.split(b"\0")
    touched = {}
    for head, path in zip(fields[::2], fields[1::2]):
        _old_mode, _new_mode, before, after, _status = head.split(b" ")
        touched[path.decode("utf-8", "replace")] = before != after
    return touched


def _tree(git_dir: Path, revision: str, path: str) -> dict[str, tuple[str, str]]:
    """Mode and object id of every file of the commit ``revision`` at or below ``path``."""
    done = _git(git_dir, "ls-tree", "-r", "-z", "--full-tree", revision, "--", path)
    if done.returncode:
        raise Rejection("unknown_reference", f"The tree of the commit {revision} cannot be read.")
    files = {}
    for entry in done.stdout.split(b"\0"):
        if entry:
            head, _, name = entry.partition(b"\t")
            mode, _kind, object_id = head.decode("ascii").split(" ")
            files[name.decode("utf-8", "replace")] = (mode, object_id)
    return files


def _require_regular(revision: str, files: dict[str, tuple[str, str]]) -> None:
    """Every entry of ``files`` is a regular file a run can restore."""
    for path, (mode, _) in files.items():
        if mode not in ("100644", "100755") or "\\" in path or any(
                part in ("", ".", "..", ".git") for part in path.split("/")):
            raise Rejection("unknown_reference", f"The commit {revision} holds {path}, which is not a regular "
                            "file; the adapter restores regular files only.")


def _require_contents(git_dir: Path, object_ids, commits: str) -> None:
    """The clone holds the content of every object of ``object_ids``, files of ``commits``."""
    wanted = sorted(set(object_ids))
    answer = _git(git_dir, "cat-file", "--batch-check", stdin="".join(f"{i}\n" for i in wanted).encode("ascii"))
    absent = [line.split()[0] for line in answer.stdout.decode("ascii", "replace").splitlines()
              if line.endswith(" missing")]
    if answer.returncode or absent:
        raise Rejection("unknown_reference", f"The clone of {REPOSITORY_URL} does not hold the content of "
                        f"{len(absent)} files of the commits {commits}; move it away and make it again with: "
                        f"{FETCH_HINT}")


def _translator(git_dir: Path, revision: str, renames):
    """The names of the first state as the commit ``revision`` has them: a rename applies when its
    revision is ``revision`` or one of its ancestors. The rule of a whole state, and the fallback
    of a subset state."""
    applied = [rename for rename in renames
               if _git(git_dir, "merge-base", "--is-ancestor", rename.revision, revision).returncode == 0]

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


def _blobs(git_dir: Path, object_ids: list[str]) -> list[bytes]:
    """The content of each object, in the given order."""
    done = _git(git_dir, "cat-file", "--batch", stdin="".join(f"{i}\n" for i in object_ids).encode("ascii"))
    contents, output, position = [], done.stdout, 0
    for object_id in object_ids:
        end = output.find(b"\n", position)
        head = output[position:end].decode("ascii", "replace").split(" ") if end >= 0 else []
        if done.returncode or len(head) != 3 or head[0] != object_id:
            raise RuntimeError(f"the clone of {REPOSITORY_URL} does not hold the object {object_id}; "
                               f"move it away and make it again with: {FETCH_HINT}")
        size = int(head[2])
        contents.append(output[end + 1:end + 1 + size])
        position = end + 1 + size + 1
    return contents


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


# --- the pinned environment ----------------------------------------------------------------


@dataclass(frozen=True)
class Environment:
    """The pinned environment as its descriptor names it."""

    interpreter: Path
    python: str
    modules: dict[str, str]
    lock: str  # the SHA-256 of the lock the environment was built from

    @property
    def versions(self) -> str:
        return _versions(self.python, self.modules)

    @property
    def engine_version(self) -> str:
        return f"gettsim-adapter {ADAPTER_VERSION}, {self.versions}, lock {self.lock[:LOCK_DIGITS]}"


def _versions(python, modules) -> str:
    named = [f"{name} {version if version is not None else 'not importable'}"
             for name, version in (modules or {}).items()]
    return ", ".join([f"Python {python}", *named])


def _environment() -> Environment:
    """The pinned environment: the folder the variable names, else the one of this repository."""
    # Resolved, because the worker runs in another folder. The interpreter is not: behind the
    # symbolic link of a virtual environment lies a Python without its packages.
    folder = Path(os.environ.get(ENVIRONMENT_VARIABLE) or DEFAULT_ENVIRONMENT).resolve()
    path = folder / DESCRIPTOR
    try:
        document = json.loads(path.read_text("utf-8"))
        interpreter = folder / document["interpreter"]
        python, modules, lock = document["python"], document["modules"], document["lock_sha256"]
        if not isinstance(python, str) or not isinstance(modules, dict) or not all(
                isinstance(version, str) for version in modules.values()):
            raise ValueError("python is a text and modules a mapping of texts")
        if not isinstance(lock, str) or not SHA256.fullmatch(lock):
            raise ValueError("lock_sha256 is the SHA-256 of the lock, 64 lowercase hexadecimal digits")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise UsageError(f"the pinned environment has no readable descriptor {path} "
                         f"({type(error).__name__}: {error}); build it with: {BUILD_HINT}") from None
    if not interpreter.is_file():
        raise UsageError(f"the pinned environment {folder} names the interpreter {interpreter}, which is no "
                         f"file; build it with: {BUILD_HINT}")
    return Environment(interpreter, python, dict(modules), lock)


# --- release identities --------------------------------------------------------------------


def _reference(revision: str) -> str:
    return f"{SOURCE}:{REPOSITORY_URL}@{revision}"


def _references(revision: str, input_revision: str, engine_version: str) -> list[dict]:
    value = _reference(revision)
    return [{"kind": "code_state", "value": value}, {"kind": "parameter_set", "value": value},
            {"kind": "input_data", "value": _reference(input_revision)},
            {"kind": "engine_version", "value": engine_version}]


def _named_revision(value: str) -> str:
    """The commit hash a reference value names."""
    match = REVISION_VALUE.fullmatch(value)
    if not match:
        raise Rejection("unknown_reference", "A release is named by a value of the form "
                        "git:<repository URL>@<full commit hash>, the hash as 40 lowercase hexadecimal digits.")
    if match["repository"] != REPOSITORY_URL:
        raise Rejection("unknown_reference", f"The adapter knows no repository {match['repository']}; "
                        f"it knows {REPOSITORY_URL}.")
    return match["revision"]


def _values(release: dict, kinds) -> dict[str, str]:
    """The one value of each kind of ``kinds`` in ``release``; none of them names an artifact."""
    named = [reference for reference in release["references"] if reference["kind"] in kinds]
    if sorted(reference["kind"] for reference in named) != sorted(kinds):
        raise Rejection("unknown_reference", "The release identity holds exactly one reference of each kind "
                        f"{', '.join(kinds)}; of these it holds "
                        f"{', '.join(sorted(r['kind'] for r in named)) or 'none'}.")
    if any("artifact" in reference for reference in named):
        raise Rejection("unknown_reference", "A reference of the release identity names an artifact; "
                        "the adapter resolves references without an artifact only.")
    return {reference["kind"]: reference["value"] for reference in named}


def _state_revision(release: dict) -> str:
    """The state commit of an identity: the one ``code_state`` and ``parameter_set`` name. No other
    reference is read."""
    values = _values(release, STATE_KINDS)
    if values["code_state"] != values["parameter_set"]:
        raise Rejection("unknown_reference", "The references of the kinds code_state and parameter_set "
                        "name more than one revision.")
    return _named_revision(values["code_state"])


def _recorded(release: dict) -> tuple[str, str]:
    """The state commit and the input-data commit of a recorded identity. Only the three references
    that name them are read and checked: the identity may name another ``engine_version``, none,
    or a kind this adapter does not record."""
    return _state_revision(release), _named_revision(_values(release, ("input_data",))["input_data"])


def _present(release: dict, engine_version: str) -> tuple[str, str]:
    """The state commit and the input-data commit of an identity that holds the four references
    and nothing else, and names the present ``engine_version``."""
    kinds = sorted(reference["kind"] for reference in release["references"])
    if kinds != sorted([*KINDS, "engine_version"]):
        raise Rejection("unknown_reference", "The release identity holds exactly one reference of each kind "
                        f"{', '.join(KINDS)}, and engine_version; it holds {', '.join(kinds)}.")
    named = _values(release, ("engine_version",))["engine_version"]
    if named != engine_version:
        raise Rejection("unknown_reference", f"The release identity names the engine_version {named!r}; "
                        f"this adapter with its pinned environment is {engine_version!r}.")
    return _recorded(release)


def _refuse_foreign(enabled: list[dict]) -> None:
    """A revision of another history source is a change this adapter cannot realise; it is refused
    before anything else is read."""
    foreign = [change["id"] for change in enabled
               if change["realisation"]["type"] == "revision" and change["realisation"]["source"] != SOURCE]
    if foreign:
        raise Rejection("unsupported_realisation", f"The change {foreign[0]} is a revision of another history "
                        f"source than {SOURCE}, which the GETTSIM adapter cannot realise.", change_ids=foreign)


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


def _locate(git_dir: Path, stage: declared.Stage, revision: str, input_revision: str) -> State:
    """The files of the state. Raises ``unknown_reference`` when a commit, the package, the table,
    or the content of a file is not there."""
    for commit in (revision, input_revision):
        _require_commit(git_dir, commit)
    files = _tree(git_dir, revision, PACKAGE)
    if f"{PACKAGE}/__init__.py" not in files:
        raise Rejection("unknown_reference", f"The commit {revision} holds no package {PACKAGE}/.")
    _require_regular(revision, files)
    at_data = _translator(git_dir, input_revision, declared.COLUMN_RENAMES)
    table_file = _translator(git_dir, input_revision, declared.TABLE_RENAMES)(stage.file)
    table_path = f"{declared.TABLE_FOLDER}/{table_file}"
    found = _tree(git_dir, input_revision, table_path)
    if table_path not in found or found[table_path][0] not in ("100644", "100755"):
        raise Rejection("unknown_reference", f"The commit {input_revision} lacks the table {table_path} of the "
                        f"stage {stage.id}.")
    package = {path: object_id for path, (_, object_id) in files.items()}
    _require_contents(git_dir, [*package.values(), found[table_path][1]], f"{revision} and {input_revision}")
    return State(package, table_file, found[table_path][1],
                 _translator(git_dir, revision, declared.COLUMN_RENAMES), at_data)


def _job(stage: declared.Stage, state: State, environment: Environment, scratch: Path) -> dict:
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


def _compute(git_dir: Path, stage: declared.Stage, state: State, environment: Environment,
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


class GettsimAdapter:
    """The adapter of the GETTSIM core. One worker process computes a state; the worker count is
    accepted and ignored."""

    stages = {stage.id: StageDeclaration(DomainReference(f"deltarecon-agent/{stage.id}", "1"), stage.targets)
              for stage in declared.STAGES.values()}
    realisations = frozenset({"revision", REVISION_ELEMENT})
    determines = frozenset(KINDS)
    holdable = {"input_data": frozenset({"data"})}  # the table of the stage, the class ``data``

    def __init__(self, workers=None):
        """``workers`` is the worker count of the command line; it is not used."""

    def repositories_folder(self, given) -> Path:
        return Path(given) if given is not None else REPOSITORIES

    # --- release identities ----------------------------------------------------------------

    def describe(self, stage, label, revision, options, repositories, input_revision=None) -> dict:
        if options:
            raise UsageError(f"the GETTSIM adapter takes no --engine-option, not {sorted(options)[0]!r}")
        environment = _environment()
        commit = _named_commit(_clone(repositories), revision)
        return {"label": label,
                "references": _references(commit, input_revision or commit, environment.engine_version)}

    def resolve(self, stage, release, repositories) -> None:
        revision, input_revision = _present(release, _environment().engine_version)
        _locate(_clone(repositories), declared.STAGES[stage], revision, input_revision)

    def input_revision(self, release) -> str:
        return _recorded(release)[1]

    def state_release(self, base, revision, hold, repositories) -> dict:
        state, input_revision = _recorded(base)
        if revision is not None:
            state, input_revision = revision, (input_revision if "input_data" in hold else revision)
        return {"label": base["label"],
                "references": _references(state, input_revision, _environment().engine_version)}

    # --- the history -----------------------------------------------------------------------

    @staticmethod
    def _main_line(older, newer, repositories) -> tuple[Path, list[str]]:
        """The Git folder of the clone, and the first-parent chain between the state commits of two
        identities, oldest first: the older commit, then every revision up to the newer one."""
        old, new = _state_revision(older), _state_revision(newer)
        git_dir = _clone(repositories)
        _refuse_cut_off(git_dir, repositories)
        for revision in (old, new):
            _require_commit(git_dir, revision)
        listed = _git(git_dir, "rev-list", "--first-parent", new)
        if listed.returncode:
            raise Rejection("unknown_reference", f"The history of the commit {new} cannot be read.")
        line = listed.stdout.decode("ascii").split()
        if old not in line:
            raise Rejection("unrelated_revisions", f"The revision {old} does not lie on the main line of "
                            f"{new}: it is not reached from it by first parents. Name the older "
                            "result first; a revision inside a merged branch is no point of the main line.")
        return git_dir, line[:line.index(old) + 1][::-1]

    def history(self, older, newer, repositories) -> History:
        git_dir, line = self._main_line(older, newer, repositories)
        revisions = []
        for parent, revision, commit in zip(line, line[1:], _blobs(git_dir, line[1:])):
            # The message is everything after the first empty line of the commit object.
            _, separator, message = commit.partition(b"\n\n")
            classes = {path_class(path) for path in _touched(git_dir, parent, revision)}
            revisions.append(Revision(revision, message.decode("utf-8", "replace") if separator else "",
                                      frozenset(classes - {None})))
        return History(SOURCE, line[0], line[-1], tuple(revisions))

    def stage_classes(self, stage, older, newer, repositories) -> dict[str, frozenset[str]]:
        """Per revision of ``history`` the classes of the paths whose content it changes and the stage
        uses: those of the files ``revision_files`` gives for it. A revision without one is not named."""
        git_dir, line = self._main_line(older, newer, repositories)
        declaration, named = declared.STAGES[stage], {}
        for parent, revision in zip(line, line[1:]):
            classes = {path_class(path) for path, changed in _touched(git_dir, parent, revision).items()
                       if changed and _uses(declaration, path)}
            if classes:
                named[revision] = frozenset(classes)
        return named

    def revision_files(self, stage, revision, repositories) -> RevisionFiles:
        """The files the commit ``revision`` names changes against its first parent, for ``stage``.

        ``revision`` is read as ``describe`` reads it. The files are those of the classes
        ``code`` and ``parameter``, and the table of the stage under each of its file names. A path
        without a class, a table of another stage, and a path whose content is the same in both
        commits are left out. Both trees are checked as a run restores them."""
        git_dir = _clone(repositories)
        _refuse_cut_off(git_dir, repositories)
        commit = _named_commit(git_dir, revision)
        listed = _git(git_dir, "rev-list", "--first-parent", "--max-count=2", commit)
        line = listed.stdout.decode("ascii", "replace").split()
        if listed.returncode or not line:
            raise Rejection("unknown_reference", f"The history of the commit {commit} cannot be read.")
        if len(line) == 1:
            raise Rejection("unknown_reference", f"The commit {commit} is the first one of the history; there is "
                            "no state before it.")
        parent = line[1]
        trees = {name: _tree(git_dir, name, PACKAGE) for name in (parent, commit)}
        for name, files in trees.items():
            _require_regular(name, files)
        _require_contents(git_dir, [object_id for files in trees.values() for _, object_id in files.values()],
                          f"{parent} and {commit}")
        before, after = ({path: object_id for path, (_, object_id) in trees[name].items()} for name in (parent, commit))
        differences = _touched(git_dir, parent, commit)
        touched = sorted(differences)
        used = [path for path in touched if differences[path] and _uses(declared.STAGES[stage], path)]

        def contents(ids: dict[str, str]) -> dict[str, bytes]:
            paths = [path for path in used if path in ids]
            return dict(zip(paths, _blobs(git_dir, [ids[path] for path in paths])))

        old, new = contents(before), contents(after)
        return RevisionFiles(SOURCE, parent, commit,
                             tuple(ChangedFile(path, path_class(path), old.get(path), new.get(path)) for path in used),
                             tuple(path for path in touched if path not in used))

    # --- a release state -------------------------------------------------------------------

    def _state(self, stage, revision, input_revision, enabled, repositories, hold):
        """The state of ``open`` and ``model_point_tables``, from the state commit and the
        input-data commit of the release: the Git folder of the clone, the stage, the files of the
        state, and the content of each file the enabled elements of one revision touch, empty
        without an element. Raises the rejections that follow the identity, in the order of
        ``open``, and a ``RuntimeError`` when the state after the last enabled revision cannot be
        restored."""
        git_dir = _clone(repositories)
        declaration = declared.STAGES[stage]
        state = _locate(git_dir, declaration, revision, input_revision)
        tables, table_path = _table_paths(declaration), f"{declared.TABLE_FOLDER}/{state.table_file}"

        def base_content(path: str) -> bytes | None:
            """A file of the release as the run computes from it: the table of the stage is the one of
            the input-data commit the worker reads, never the copy in the package of the state commit."""
            if path in tables:
                return _blobs(git_dir, [state.table])[0] if path == table_path else None
            return _blobs(git_dir, [state.package[path]])[0] if path in state.package else None

        # A set that mixes elements with revisions is refused here, before the revisions.
        changed = subset_contents(enabled, SOURCE, lambda name: self.revision_files(stage, name, repositories),
                                  base_content)
        revisions = [change for change in enabled if change["realisation"]["type"] == "revision"]
        if revisions:  # the state after the last enabled revision; the state of the request is the base
            for change in revisions:
                if not _is_commit(git_dir, change["realisation"]["revision"]):
                    raise Rejection("invalid_manifest", f"The change {change['id']} names the revision "
                                    f"{change['realisation']['revision']!r}, which is no commit of the clone.",
                                    change_ids=[change["id"]])
            last = revisions[-1]["realisation"]["revision"]
            try:
                state = _locate(git_dir, declaration, last, input_revision if "input_data" in hold else last)
            except Rejection as rejection:  # the request is accepted; the state cannot be restored
                raise RuntimeError(rejection.message) from None
        return git_dir, declaration, state, changed

    @contextmanager
    def open(self, stage, release, enabled, manifest_dir, repositories, hold=frozenset()):
        _refuse_foreign(enabled)
        environment = _environment()
        revision, input_revision = _present(release, environment.engine_version)
        git_dir, declaration, state, changed = self._state(stage, revision, input_revision, enabled, repositories,
                                                           hold)
        with tempfile.TemporaryDirectory(prefix=SCRATCH_PREFIX) as scratch:
            folder = Path(scratch)
            yield GettsimSession(declaration, _compute(git_dir, declaration, state, environment, folder, changed),
                                 folder)

    def model_point_tables(self, stage, release, enabled, manifest_dir, repositories,
                           hold=frozenset()) -> tuple[ModelPointTable, ...]:
        """The model point table of the state ``open`` restores for the same arguments; see "Model
        point tables". The identity is read as ``state_release`` reads it; no environment is read,
        no worker is started, and nothing is written."""
        _refuse_foreign(enabled)
        revision, input_revision = _recorded(release)
        git_dir, declaration, state, changed = self._state(stage, revision, input_revision, enabled, repositories,
                                                           hold)
        state, _, table = _contents(git_dir, declaration, state, changed, package=False)
        return (model_point_table(declaration, table, state.at_data),)
