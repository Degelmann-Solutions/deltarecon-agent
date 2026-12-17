"""The adapter that connects the GETTSIM core to DeltaRecon.

Select it with

    --engine gettsim_adapter:GettsimAdapter --engine-path cores/gettsim

It answers the protocol of DeltaRecon (``degelmann.deltarecon.protocol``) for the core
``ttsim-dev/gettsim``. It uses the standard library, the protocol module, the ``git`` command,
and the two modules beside it: ``gettsim_stages`` (what is computed from each table) and
``gettsim_worker`` (the script that computes). ``DOMAIN.md`` says what the results mean. The core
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
rejected with ``unknown_reference``. ``history``, ``input_revision`` and ``state_release`` read
less of a recorded identity: ``history`` the two references of the state commit, the other two
the reference of the input data as well. They neither read nor check any other reference, so
they take an identity that names another ``engine_version``, none, or a kind this adapter does
not record.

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
rename a column or a table. For a commit that has such a revision among its ancestors, or is
it, the new name is used: for the state commit in everything passed to the core (inputs,
derived and overriding columns, replaced functions, targets), for the input-data commit in
the file name and the header of the table. The export always carries the names of the first
state.

Running a state
---------------
``open`` restores the folder ``gettsim/`` of the state commit to ``<scratch>/state`` and the
table of the input-data commit to ``<scratch>/input``, byte for byte from the object store,
writes ``<scratch>/job.json``, and starts ``gettsim_worker.py`` with the interpreter of the
pinned environment. The worker computes every row of the table, group by group (see
``gettsim_worker``), and writes ``<scratch>/result.json``. The session serves model points,
values and parameters from that result, so a subset run returns the values of a full run.
The worker runs with ``PYTHONHASHSEED=0``, one numeric thread, and no variable of the caller's
environment but ``PATH``.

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
The adapter realises changes of the type ``revision`` of the source ``git``: it restores the
state after the last enabled revision. With ``changes.hold`` naming ``input_data``, the one
kind it can hold, the table stays that of the input-data commit of the request; otherwise it
is that of the last enabled revision. A revision of another source is rejected with
``unsupported_realisation``, an enabled revision that is no commit of the clone with
``invalid_manifest``, both before anything is restored. A revision state that lacks the
package or the table cannot be restored and ends the run with the outcome ``error``.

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
``code``. A clone whose history is cut off (a shallow clone) is a usage error.

Options
-------
None. Any ``--engine-option`` is a usage error, before anything is read.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from degelmann.deltarecon.protocol import (SCRATCH_PREFIX, DomainReference, History, ModelPointFailure,
                                           Rejection, Revision, StageDeclaration, UsageError)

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


def _translator(git_dir: Path, revision: str, renames):
    """The names of the first state as the commit ``revision`` has them: a rename applies when its
    revision is ``revision`` or one of its ancestors."""
    applied = [rename for rename in renames
               if _git(git_dir, "merge-base", "--is-ancestor", rename.revision, revision).returncode == 0]

    def translate(name: str) -> str:
        for rename in applied:
            if name == rename.old:
                name = rename.new
        return name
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


# --- a state ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class State:
    """What a run restores: the package of the state commit and the table of the input-data commit,
    by path and object id, and the names both commits use."""

    package: dict[str, str]
    table_file: str
    table: str
    at_code: object   # the name of the first state as the state commit has it
    at_data: object   # the same for the input-data commit


def _locate(git_dir: Path, stage: declared.Stage, revision: str, input_revision: str) -> State:
    """The files of the state. Raises ``unknown_reference`` when a commit, the package, the table,
    or the content of a file is not there."""
    for commit in (revision, input_revision):
        _require_commit(git_dir, commit)
    files = _tree(git_dir, revision, PACKAGE)
    if f"{PACKAGE}/__init__.py" not in files:
        raise Rejection("unknown_reference", f"The commit {revision} holds no package {PACKAGE}/.")
    for path, (mode, _) in files.items():
        if mode not in ("100644", "100755") or "\\" in path or any(
                part in ("", ".", "..", ".git") for part in path.split("/")):
            raise Rejection("unknown_reference", f"The commit {revision} holds {path}, which is not a regular "
                            "file; the adapter restores regular files only.")
    at_data = _translator(git_dir, input_revision, declared.COLUMN_RENAMES)
    table_file = _translator(git_dir, input_revision, declared.TABLE_RENAMES)(stage.file)
    table_path = f"{declared.TABLE_FOLDER}/{table_file}"
    found = _tree(git_dir, input_revision, table_path)
    if table_path not in found or found[table_path][0] not in ("100644", "100755"):
        raise Rejection("unknown_reference", f"The commit {input_revision} lacks the table {table_path} of the "
                        f"stage {stage.id}.")
    package = {path: object_id for path, (_, object_id) in files.items()}
    wanted = [*package.values(), found[table_path][1]]
    answer = _git(git_dir, "cat-file", "--batch-check", stdin="".join(f"{i}\n" for i in wanted).encode("ascii"))
    absent = [line.split()[0] for line in answer.stdout.decode("ascii", "replace").splitlines()
              if line.endswith(" missing")]
    if answer.returncode or absent:
        raise Rejection("unknown_reference", f"The clone of {REPOSITORY_URL} does not hold the content of "
                        f"{len(absent)} files of the commits {revision} and {input_revision}; move it away "
                        f"and make it again with: {FETCH_HINT}")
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


def _compute(git_dir: Path, stage: declared.Stage, state: State, environment: Environment,
             scratch: Path) -> dict:
    """Restore the state into ``scratch``, run the worker there, and return its result."""
    paths = sorted(state.package)
    contents = _blobs(git_dir, [state.package[path] for path in paths] + [state.table])
    for path, content in zip(paths, contents):
        file = (scratch / "state").joinpath(*path.split("/"))
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    (scratch / "input").mkdir()
    (scratch / "input" / state.table_file).write_bytes(contents[-1])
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
        """Every leaf of the YAML parameter files of the state commit, as a scalar."""
        return self._parameters


class GettsimAdapter:
    """The adapter of the GETTSIM core. One worker process computes a state; the worker count is
    accepted and ignored."""

    stages = {stage.id: StageDeclaration(DomainReference(f"deltarecon-agent/{stage.id}", "1"), stage.targets)
              for stage in declared.STAGES.values()}
    realisations = frozenset({"revision"})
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

    def history(self, older, newer, repositories) -> History:
        old, new = _state_revision(older), _state_revision(newer)
        git_dir = _clone(repositories)
        if _git(git_dir, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true":
            raise UsageError(f"the history of the clone of {REPOSITORY_URL} is cut off (a shallow clone); the "
                             f"history between two revisions is read from a complete clone. Move "
                             f"{Path(repositories).resolve() / CLONE_NAME} away and make the clone with: {FETCH_HINT}")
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
        between = line[:line.index(old)][::-1]  # after the older commit, oldest first
        revisions = []
        for parent, revision, commit in zip([old] + between, between, _blobs(git_dir, between)):
            # The message is everything after the first empty line of the commit object.
            _, separator, message = commit.partition(b"\n\n")
            touched = _git(git_dir, "diff-tree", "-r", "--no-renames", "--name-only", "-z", parent, revision)
            if touched.returncode:
                raise Rejection("unknown_reference", f"The difference of the commit {revision} to its first "
                                "parent cannot be read.")
            classes = {path_class(path.decode("utf-8", "replace")) for path in touched.stdout.split(b"\0") if path}
            revisions.append(Revision(revision, message.decode("utf-8", "replace") if separator else "",
                                      frozenset(classes - {None})))
        return History(SOURCE, old, new, tuple(revisions))

    # --- a release state -------------------------------------------------------------------

    @contextmanager
    def open(self, stage, release, enabled, manifest_dir, repositories, hold=frozenset()):
        # A revision of another history source is a change this adapter cannot realise.
        foreign = [change["id"] for change in enabled
                   if change["realisation"]["type"] == "revision" and change["realisation"]["source"] != SOURCE]
        if foreign:
            raise Rejection("unsupported_realisation", f"The change {foreign[0]} is a revision of another history "
                            f"source than {SOURCE}, which the GETTSIM adapter cannot realise.", change_ids=foreign)
        environment = _environment()
        revision, input_revision = _present(release, environment.engine_version)
        git_dir = _clone(repositories)
        state = _locate(git_dir, declared.STAGES[stage], revision, input_revision)
        if enabled:  # the state after the last enabled revision; the state of the request is the base
            for change in enabled:
                if not _is_commit(git_dir, change["realisation"]["revision"]):
                    raise Rejection("invalid_manifest", f"The change {change['id']} names the revision "
                                    f"{change['realisation']['revision']!r}, which is no commit of the clone.",
                                    change_ids=[change["id"]])
            last = enabled[-1]["realisation"]["revision"]
            try:
                state = _locate(git_dir, declared.STAGES[stage], last,
                                input_revision if "input_data" in hold else last)
            except Rejection as rejection:  # the request is accepted; the state cannot be restored
                raise RuntimeError(rejection.message) from None
        with tempfile.TemporaryDirectory(prefix=SCRATCH_PREFIX) as scratch:
            folder = Path(scratch)
            yield GettsimSession(declared.STAGES[stage],
                                 _compute(git_dir, declared.STAGES[stage], state, environment, folder), folder)
