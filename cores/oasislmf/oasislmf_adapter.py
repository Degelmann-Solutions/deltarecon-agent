"""The adapter that connects the OasisLMF core to DeltaRecon.

Select it with

    --engine oasislmf_adapter:OasislmfAdapter --engine-path cores/oasislmf

It answers the protocol of DeltaRecon (``degelmann.deltarecon.protocol``) for the core
``OasisLMF/OasisLMF``. It uses the standard library, the protocol module and the worker count of
DeltaRecon, the ``git`` command, and modules of this repository: ``git_core`` in ``cores/shared/``,
which holds what every adapter does without knowing its core (reading the clone and the
descriptor of the environment, release identities, the history, the files of a revision, the
order of the checks in ``open`` and ``model_point_tables``), and, beside this one,
``oasislmf_stages`` (which test folders are computed and what their files hold) and the script
``oasislmf_worker``, which computes. ``DOMAIN.md`` says what the results mean. The core itself is
never imported here: it runs in worker processes in the pinned environment of the stretch.
Nothing of DeltaRecon is changed.

Stages
------
Nine stages, one per topic of the test folders below ``validation/``, with 235 folders in all;
``oasislmf_stages`` lists them, and the folders that belong to none. A model point is a location of
a test folder at one loss factor, with the id
``<folder>/<portfolio>/<account>/<location>/<loss factor>`` and exactly one period, whose index is 1
(time basis ``single_event``). The factors are 1.0 and 0.1, and those the ``loss_factors.csv`` of a
folder names. The quantities are ``loss_gul`` and ``loss_il``, and ``loss_ri`` in a stage with
reinsurance.

Release identity
----------------
A release is named by three references without an artifact:

- ``code_state``, ``git:<repository URL>@<full commit hash>``: the state commit, whose package
  ``oasislmf/`` is the code, with its rule tables and profiles;
- ``input_data``, of the same form: the commit the input files of the test folders are taken from.
  It is the state commit, or another one when a regression or a walk holds the input data;
- ``engine_version``: ``oasislmf-adapter <version>, Python <version>, <module> <version>, ...,
  lock <digits>, wheel <digits>``: the version of this adapter, the versions the descriptor of the
  pinned environment names, and the first 12 digits of the SHA-256 of the lock and of the wheel
  the environment was built from. The compiled programs come from that wheel. No revision
  determines it.

There is no ``parameter_set``, and the parameter inventory of a run is empty: the terms of the
policies and the reinsurance programme stand in the input files, the rule tables of the core in its
package. A missing or a surplus reference, another repository, a hash that is no commit of the
clone, a commit without the package, a commit that lacks input files of the stage, a commit
whose files the clone does not hold, and an ``engine_version`` other than the present one are
rejected with ``unknown_reference``. ``git_core`` says which operation reads which reference and how
the clone, ``<repositories>/oasislmf``, is read. ``fetch.py`` makes it.

A folder of a stage must hold ``location.csv`` and ``account.csv``, and in a stage with reinsurance
``ri_info.csv`` and ``ri_scope.csv``. A commit that lacks one in any folder of the stage has no
state of it: a result without these model points would read as a loss of them. From state 41 on
the stretch lacks folders of five stages, from state 51 on of seven, so their later code runs only
on held input data, or on an ``input_data`` reference to an earlier commit.

Running a state
---------------
``open`` checks that the scratch folder has a path the shell reads as one word, because the core
does not quote every path it hands to the shell; another path is a usage error. It takes the
input files of the stage from the input-data commit, the package from the state commit, lays the
contents of enabled elements over both, reads the model points from the locations, and starts
``oasislmf_worker.py`` with the interpreter of the pinned environment, which imports the core and
reports the versions it runs with. A state that cannot be imported, and versions other than those
of the release identity, end the run with the outcome ``error``.

``project_many`` starts the worker again with one call per test folder and loss factor the
selection needs. A call computes a whole folder, because a value can hang on what else is in the
call, so a run of a selection returns the values of a full run. ``--workers`` is the number of calls
at a time; it changes no value. The worker gets a fixed list of variables and nothing of the
caller's environment. Every compiled function checks the bounds of its arrays and is compiled for
any processor of the kind (``NUMBA``), so that a value never hangs on the memory behind an array
or on the machine.

A call sees the input files of its folder alone, whatever else the folder holds. All its model
points fail when the core raises, a program fails, a table is incomplete, the call passes
``TIME_LIMIT`` or its process dies; ``oasislmf_worker`` says how each is found. A model point also
fails when the output has not exactly one row for it, or a value that is no finite number. After
``open`` nothing but such failures leaves the session.

The package of a whole state is restored once per content, into ``packages/<hash>`` below the folder of
the environment, because numba stores the functions it compiles beside their source: compiling
takes most of the time of a run without them. The hash covers the content of the package and the
settings of numba. The folder is made under another name and renamed; every use compares its files
with the commit, ``__pycache__`` aside, and replaces a folder that differs as a whole. ``packages/``
may be deleted at any time while no run is active. A state with an element of the package is
restored in the scratch folder and compiles anew.

The pinned environment is ``environments/oasislmf-development`` of this repository, built by
``build_environment.py``, or the folder the variable ``OASISLMF_ADAPTER_ENVIRONMENT`` names; a
relative path counts from the folder DeltaRecon is called in.

The session computes no target on its own (it has no ``project_target``): DeltaRecon rejects a
target-only run with ``target_not_supported``.

Changes
-------
The adapter realises changes of two types of the source ``git``. A ``revision`` names a commit: the
adapter restores the state after the last enabled revision, on the input files of that commit or,
with ``changes.hold`` naming ``input_data``, on those of the release. A ``revision_element`` names a
part of one commit, from the files ``revision_files`` gives: the files of the class ``code`` and the
input files of the folders of the stage. The enabled elements, of one commit or of every commit
between two states, give a subset state: the release of the request with the contents
``degelmann.deltarecon.elements.subset_contents`` computes laid over its files. An input file of
another stage, or of a folder in no stage, is left out. A state whose folders lack an input file,
and a package that cannot be imported, end the run with the outcome ``error``. What is refused
before that stands in ``git_core``.

Model point tables
------------------
``model_point_tables`` gives the table ``points``, one row per model point, and one table per input
file: ``location``, ``account`` and, in a stage with reinsurance, ``ri_info`` and ``ri_scope``, with the
columns ``oasislmf_stages`` declares. They are read from the files the calls of the same state
see. No environment is read, no worker is started and nothing is written.

A file is UTF-8 with an optional byte order mark. Its first row is the header; a name that stands
there twice names its first column, as the core reads it. A line without any value is no row. A
column a file does not have, and a field a row lacks, are empty. A value is the text of the file,
with one exception: in a column of the kind ``number`` blanks around a number are dropped, and a
number that begins with its point is given a zero before it (``.50`` becomes ``0.50``). The value
stays the same; the number format of DeltaRecon knows neither spelling. A text that is no number,
such as a field of blanks, stays as it stands.

History
-------
The history between two identities is the first-parent chain between their state commits. The
class of a touched path, without rename detection:

- ``oasislmf/**`` ending in ``.py``, ``.json`` or ``.csv`` is ``code``;
- the five input files below ``validation/``, outside a folder ``expected/`` or ``runs/``, are ``data``;
- every other path has no class.

Options
-------
None. Any ``--engine-option`` is a usage error, before anything is read.
"""
from __future__ import annotations

import csv
import fcntl
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from degelmann.deltarecon.protocol import (DomainReference, ModelPointFailure, ModelPointTable, Rejection,
                                           StageDeclaration, TableColumn, UsageError)
from degelmann.deltarecon.workers import worker_count

# ``--engine-path`` names this folder alone; the modules every adapter shares lie beside it.
SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import git_core
import oasislmf_stages as declared

# Part of ``engine_version``. Raise it with every change of the adapter, the scripts of the worker, the
# stage lists or the modules in ``cores/shared/`` that can change a result: nothing else tells a record
# of the older code from a new one.
ADAPTER_VERSION = "1"
REPOSITORY_URL = "https://github.com/OasisLMF/OasisLMF"
PACKAGE = "oasislmf"                                  # the folder of the core's package in its repository
CODE = (".py", ".json", ".csv")                       # the files of the package a calculation reads
APART = {"expected", "runs"}                          # folders of a test folder that hold no input
ROOT = Path(__file__).resolve().parents[2]
REPOSITORIES = ROOT / "repositories"
ENVIRONMENT_VARIABLE = "OASISLMF_ADAPTER_ENVIRONMENT"
DEFAULT_ENVIRONMENT = ROOT / "environments" / "oasislmf-development"
WORKER = Path(__file__).resolve().parent / "oasislmf_worker.py"
PROGRAMS = "programs"                                 # the compiled programs, below the environment
PACKAGES = "packages"                                 # the restored packages, below the environment
TIME_LIMIT = 900                                      # seconds for loading the core, and for each call
GRACE = 10                                            # seconds a call has after a program of it failed
PLAIN_PATH = re.compile(r"[\w/.,+@%=-]+")             # a path the shell reads as one word, unquoted
# A number of an input file, with blanks around it: its sign, the digits before its point, and the rest.
NUMBER = re.compile(r"\s*(-?)(?=\.?[0-9])([0-9]*)((?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)\s*")
# What numba compiles hangs on these: every access is checked against the bounds of its array, and the
# code is made for any processor of the kind, not for the one at hand.
NUMBA = {"NUMBA_BOUNDSCHECK": "1", "NUMBA_CPU_NAME": "generic"}
THREADS = ("NUMBA_NUM_THREADS", "NUMEXPR_NUM_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
           "MKL_NUM_THREADS")

CORE = git_core.GitCore(
    name="OasisLMF", adapter=f"oasislmf-adapter {ADAPTER_VERSION}", repository_url=REPOSITORY_URL,
    clone_name="oasislmf", kinds=("code_state", "input_data"), state_kinds=("code_state",),
    folders=(PACKAGE, declared.TEST_FOLDERS), environment_variable=ENVIRONMENT_VARIABLE,
    fetch_hint="uv run python cores/oasislmf/fetch.py",
    build_hint="uv run python cores/oasislmf/build_environment.py",
    digests=(("lock", "lock_sha256"), ("wheel", "wheel_sha256")))


def path_class(path: str) -> str | None:
    """The class of a path of the repository: ``data``, ``code``, or none."""
    *folders, name = path.split("/")
    if folders[:1] == [PACKAGE] and name.endswith(CODE):
        return "code"
    if folders[:1] == [declared.TEST_FOLDERS] and name in declared.INPUT_FILES and not APART.intersection(folders):
        return "data"
    return None


def _test_folder(path: str) -> str:
    """The test folder of an input file, as the stage lists name it."""
    return path.removeprefix(f"{declared.TEST_FOLDERS}/").rpartition("/")[0]


def _uses(stage: declared.Stage, path: str) -> bool:
    """Whether a run of ``stage`` uses the path of a revision: the code, and the input files of its folders."""
    kind = path_class(path)
    return kind == "code" or (kind == "data" and _test_folder(path) in stage.folders)


# --- a state ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class State:
    """What a run restores, by path and object id: the package of the state commit, and the input files
    of the stage from the input-data commit."""

    package: dict[str, str]
    inputs: dict[str, str]

    def object_id(self, path: str) -> str | None:
        return (self.inputs if path_class(path) == "data" else self.package).get(path)


def _lacking(stage: declared.Stage, inputs) -> list[str]:
    """The folders of ``stage`` that lack a file a run needs; ``inputs`` holds the paths that are there."""
    return [folder for folder in stage.folders
            if any(f"{declared.TEST_FOLDERS}/{folder}/{name}" not in inputs for name in stage.required)]


def _lack(stage: declared.Stage, folders: list[str]) -> str:
    named = ", ".join(folders[:3]) + (f" and {len(folders) - 3} more" if len(folders) > 3 else "")
    return (f"input files of {len(folders)} of the {len(stage.folders)} test folders of the stage {stage.id} "
            f"({', '.join(stage.required)}): {named}")


def _locate(git_dir: Path, stage: declared.Stage, revision: str, input_revision: str) -> State:
    """The files of the state. Raises ``unknown_reference`` when a commit, the package, an input file of
    the stage, or the content of a file is not there."""
    for commit in (revision, input_revision):
        CORE.require_commit(git_dir, commit)
    package = CORE.tree(git_dir, revision, PACKAGE)
    if f"{PACKAGE}/__init__.py" not in package:
        raise Rejection("unknown_reference", f"The commit {revision} holds no package {PACKAGE}/.")
    CORE.require_regular(revision, package)
    inputs = {path: entry for path, entry in CORE.tree(git_dir, input_revision, declared.TEST_FOLDERS).items()
              if _uses(stage, path)}
    CORE.require_regular(input_revision, inputs)
    lacking = _lacking(stage, inputs)
    if lacking:
        raise Rejection("unknown_reference", f"The commit {input_revision} lacks {_lack(stage, lacking)}.")
    state = State(*({path: object_id for path, (_, object_id) in files.items()} for files in (package, inputs)))
    CORE.require_contents(git_dir, [*state.package.values(), *state.inputs.values()], f"{revision} and {input_revision}")
    return state


def _laid_over(git_dir: Path, files: dict[str, str], changed: dict[str, bytes | None], kind: str) -> dict[str, bytes]:
    """The contents of ``files`` with those of ``changed`` that have the class ``kind`` laid over them."""
    contents = dict(zip(files, CORE.blobs(git_dir, list(files.values()))))
    contents |= {path: content for path, content in changed.items() if path_class(path) == kind}
    return {path: content for path, content in contents.items() if content is not None}


def _inputs(git_dir: Path, stage: declared.Stage, state: State,
            changed: dict[str, bytes | None]) -> dict[str, dict[str, bytes]]:
    """The input files of each folder of the stage, by name, as a call sees them. Raises ``RuntimeError``
    when the changed contents leave a folder without a file a run needs."""
    contents = _laid_over(git_dir, state.inputs, changed, "data")
    lacking = _lacking(stage, contents)
    if lacking:
        raise RuntimeError(f"the enabled elements leave the state without {_lack(stage, lacking)}")
    folders: dict[str, dict[str, bytes]] = {folder: {} for folder in stage.folders}
    for path, content in contents.items():
        folders[_test_folder(path)][path.rpartition("/")[2]] = content
    return folders


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for path, content in files.items():
        file = folder.joinpath(*path.split("/"))
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)


# --- the packages of whole states ------------------------------------------------------------


def _holds(folder: Path, package: dict[str, str]) -> bool:
    """Whether ``folder`` holds the files of ``package`` with their contents and no other file, apart from
    ``__pycache__``, where Python and numba store what they compiled."""
    found = {}
    for parent, folders, names in os.walk(folder):
        if any(Path(parent, name).is_symlink() for name in (*folders, *names)):
            return False
        folders[:] = [name for name in folders if name != "__pycache__"]
        for name in names:
            file = Path(parent, name)
            content = file.read_bytes()
            # The object id Git gives a file with this content.
            found[file.relative_to(folder).as_posix()] = hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()
    return found == package


def _stored(git_dir: Path, environment: git_core.Environment, package: dict[str, str]) -> Path:
    """The folder below the environment that holds ``package``, the package of a commit. It is made when
    it is not there, and made again when its files are not those of the commit."""
    packages = environment.folder / PACKAGES
    folder = packages / hashlib.sha256(json.dumps([NUMBA, package], sort_keys=True).encode("utf-8")).hexdigest()
    packages.mkdir(exist_ok=True)
    with (packages / "lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)  # until the file is closed; one run at a time looks and writes
        if not _holds(folder, package):
            fresh, old = packages / "new", packages / "old"
            for left in (fresh, old):  # of a run that was stopped here
                shutil.rmtree(left, ignore_errors=True)
            _write(fresh, _laid_over(git_dir, package, {}, "code"))
            if folder.exists():
                folder.rename(old)
            fresh.rename(folder)
            shutil.rmtree(old, ignore_errors=True)
    return folder


# --- the model points ------------------------------------------------------------------------


@dataclass(frozen=True)
class Rows:
    """The rows of one input file, read by the name of a column. A name the header holds twice names its
    first column; a column that is not there, and a field a row lacks, are empty."""

    position: dict[str, int]
    rows: list[list[str]]

    def values(self, names) -> list[tuple[str, ...]]:
        """The values of the columns ``names`` in each row."""
        places = [self.position.get(name, sys.maxsize) for name in names]
        return [tuple(row[place] if place < len(row) else "" for place in places) for row in self.rows]


def _read(folder: str, name: str, content: bytes) -> Rows:
    """The rows of the input file ``name`` of a test folder, without the lines that hold no value."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise RuntimeError(f"{name} of the test folder {folder} is not UTF-8: {error}") from None
    header, *rows = [*csv.reader(io.StringIO(text, newline=""))] or [[]]
    needed = {"location.csv": declared.LOCATION_KEY, declared.FACTOR_FILE: ("loss_factor",)}.get(name, ())
    absent = [column for column in needed if column not in header]
    if absent:
        raise RuntimeError(f"{name} of the test folder {folder} lacks the column {absent[0]}")
    return Rows({column: header.index(column) for column in header}, [row for row in rows if any(row)])


@dataclass(frozen=True)
class Point:
    """A model point: a location of a test folder at one loss factor."""

    folder: str
    location: tuple[str, str, str]  # portfolio, account and location, as the location file writes them
    factor: str

    @property
    def id(self) -> str:
        return "/".join((self.folder, *self.location, self.factor))


def _factors(folder: str, files: dict[str, bytes]) -> list[str]:
    """The loss factors a test folder is computed at: those of every folder, then further ones of its own."""
    factors = list(declared.LOSS_FACTORS)
    if declared.FACTOR_FILE in files:
        for (text,) in _read(folder, declared.FACTOR_FILE, files[declared.FACTOR_FILE]).values(("loss_factor",)):
            try:
                factor = float(text)
            except ValueError:
                factor = math.nan
            if not math.isfinite(factor):
                raise RuntimeError(f"{declared.FACTOR_FILE} of the test folder {folder} holds {text!r}, which is no "
                                   "loss factor")
            if repr(factor) not in factors:
                factors.append(repr(factor))
    return factors


def _points(stage: declared.Stage, inputs: dict[str, dict[str, bytes]]) -> list[Point]:
    """The model points of a state, by folder, location and factor. A location can have several rows in its
    file, such as one per condition, and is one all the same."""
    points = []
    for folder in stage.folders:
        locations = _read(folder, "location.csv", inputs[folder]["location.csv"]).values(declared.LOCATION_KEY)
        factors = _factors(folder, inputs[folder])
        points.extend(Point(folder, location, factor) for location in dict.fromkeys(locations) for factor in factors)
    return points


def _number(text: str) -> str:
    """A number without the blanks around it and with the zero before its point, as the number format of
    DeltaRecon writes it. The value stays the same. A text that is no number stays as it stands."""
    number = NUMBER.fullmatch(text)
    return f"{number[1]}{number[2] or '0'}{number[3]}" if number else text


def model_point_tables(stage: declared.Stage, inputs: dict[str, dict[str, bytes]]) -> tuple[ModelPointTable, ...]:
    """The model point tables of the input files ``inputs`` of the stage; see "Model point tables"."""
    names = (declared.MODEL_POINT_ID, declared.FOLDER, *declared.LOCATION_KEY)
    columns = [*((name, "key") for name in names), ("test_folder", "category"), ("loss_factor", "number")]
    tables = [ModelPointTable("points", tuple(TableColumn(*column) for column in columns), tuple(
        (point.id, point.folder, *point.location, point.folder, point.factor) for point in _points(stage, inputs)))]
    for table in stage.tables:
        read = [(name, kind) for name, kind in table.columns if name != declared.FOLDER]
        rows = []
        for folder in stage.folders:
            for row in _read(folder, f"{table.name}.csv", inputs[folder][f"{table.name}.csv"]).values(
                    [name for name, _ in read]):
                rows.append((folder, *(_number(text) if kind == "number" else text
                                       for text, (_, kind) in zip(row, read))))
        tables.append(ModelPointTable(table.name, tuple(TableColumn(*column) for column in table.columns),
                                      tuple(rows), table.links))
    return tuple(tables)


# --- the worker ------------------------------------------------------------------------------


class Worker:
    """The worker for one state: the package in the folder ``package`` on the input files ``inputs``, with a
    scratch folder and ``processes`` calls at a time."""

    def __init__(self, environment: git_core.Environment, package: Path, inputs: dict[str, dict[str, bytes]],
                 scratch: Path, processes: int):
        self._environment, self._package, self._scratch, self._processes = environment, package, scratch, processes
        # A folder inside another one is replaced first.
        self._names = sorted([(str(scratch), "<scratch>"), (str(package), "<state>"),
                              (str(environment.folder), "<environment>")], key=lambda pair: len(pair[0]), reverse=True)
        self._folders = {folder: scratch / "input" / str(number) for number, folder in enumerate(inputs)}
        for folder, files in inputs.items():
            _write(self._folders[folder], files)
        self._starts = 0

    def _start(self, calls: list[dict]) -> tuple[dict, str]:
        """Run the worker with ``calls``. Its answer about loading the core, empty when it gave none, and why a
        call may have no result. The worker has a session of its own, so a signal of the terminal reaches this
        process alone. When this process is interrupted, it tells the worker to end; when it dies, the worker
        sees that it is gone, once the core is imported. Either way the worker ends every process it started."""
        self._starts += 1
        folder = self._scratch / f"start-{self._starts}"  # nothing of an earlier start is there
        wrappers = folder / "wrappers"
        wrappers.mkdir(parents=True)
        job = {"state": str(self._package), "modules": list(self._environment.modules), "loaded": str(folder / "loaded"),
               "programs": str(self._environment.folder / PROGRAMS), "wrappers": str(wrappers),
               "scratch": str(folder / "calls"), "processes": self._processes,
               # Without stored functions every call would compile the same ones; the first call stores most of them.
               "alone": next(self._package.rglob("*.nbi"), None) is None,
               "time_limit": TIME_LIMIT, "grace": GRACE, "names": self._names, "adapter": os.getpid(), "calls": calls}
        (folder / "job").write_text(json.dumps(job), "utf-8")
        # Nothing of the caller's environment reaches the core.
        variables = {"PATH": str(wrappers), "HOME": str(folder), "LC_ALL": "C.UTF-8", "PYTHONHASHSEED": "0",
                     "PYTHONIOENCODING": "utf-8", **NUMBA, **dict.fromkeys(THREADS, "1")}
        with (folder / "said").open("wb") as said:
            process = subprocess.Popen([str(self._environment.interpreter), "-s", str(WORKER), str(folder / "job")],
                                       cwd=folder, env=variables, stdin=subprocess.DEVNULL, stdout=said, stderr=said,
                                       start_new_session=True)
            limit = TIME_LIMIT * (1 + len(calls))  # the worker holds each call to its own
            try:
                reason = f"the worker ended with status {process.wait(limit)}"
            except subprocess.TimeoutExpired:
                reason = f"the worker passed its time limit of {limit} seconds"
            finally:
                if process.returncode is None:
                    process.terminate()
                    try:
                        process.wait(GRACE)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        lines = (folder / "said").read_text("utf-8", "replace").strip().splitlines()
        if lines:
            reason += f": {self._plain(lines[-1].strip())}"
        try:
            loaded = json.loads((folder / "loaded").read_text("utf-8"))
        except (OSError, ValueError):
            loaded = {}
        return loaded, f"the core cannot be loaded: {loaded['error']}" if "error" in loaded else reason

    def _plain(self, text: str) -> str:
        """``text`` without the folders of one run."""
        for folder, name in self._names:
            text = text.replace(folder, name)
        return text

    def load(self) -> None:
        """Import the core once and compare the versions. Raises ``RuntimeError`` when the state cannot be
        computed at all. It names what an import raised, and then both lists of versions when they differ."""
        loaded, reason = self._start([])
        if not loaded:
            raise RuntimeError(f"{reason}, before it had loaded the core")
        reasons = [reason] if "error" in loaded else []
        imported = git_core.versions(loaded["python"], loaded["modules"])
        if imported != self._environment.versions:
            reasons.append(f"the worker imports {imported}; the release identity names {self._environment.versions}")
        if reasons:
            raise RuntimeError("; ".join(reasons))

    def compute(self, calls: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
        """The result of each call, a test folder at a loss factor: ``rows``, the output of the core as text, or
        ``failure``, why there is none. Whatever happens, every call has one."""
        try:
            results = {call: self._scratch / f"result-{self._starts}-{number}" for number, call in enumerate(calls)}
            _, reason = self._start([{"input": str(self._folders[folder]), "factor": factor,
                                      "result": str(results[folder, factor])} for folder, factor in calls])
        except OSError as error:
            return dict.fromkeys(calls, {"failure": self._plain(f"the worker cannot be started: {error}")})
        answers = {}
        for call, path in results.items():
            try:
                answers[call] = json.loads(path.read_text("utf-8"))
            except (OSError, ValueError):
                answers[call] = {"failure": f"{reason}, without a result of this call"}
        return answers


# --- the session and the adapter -------------------------------------------------------------


class OasislmfSession:
    """One state of a stage. The model points are read from its input files; values are computed when they
    are asked for, one call of the core per test folder and loss factor."""

    time_basis = declared.TIME_BASIS

    def __init__(self, stage: declared.Stage, points: list[Point], worker: Worker):
        self.quantities = stage.quantities
        self._stage, self._worker = stage, worker
        self._points = {point.id: point for point in points}
        self._ids = [point.id for point in points]
        self._outputs = {}  # by test folder and loss factor what _output gives

    def model_point_ids(self) -> list[str]:
        return list(self._ids)

    def _output(self, result: dict) -> dict[tuple, list[tuple]] | str:
        """The rows of values the output of a call has for each location, or why there are none."""
        if "failure" in result:
            return result["failure"]
        header, *rows = result["rows"] or [[]]
        names = [name.lower() for name in declared.LOCATION_KEY]
        absent = [name for name in (*names, *self._stage.names) if name not in header]
        if absent:
            return f"the output of the core lacks the column {absent[0]}"
        output: dict[tuple, list[tuple]] = {}
        table = Rows({name: header.index(name) for name in header}, rows)
        for location, values in zip(table.values(names), table.values(self._stage.names)):
            output.setdefault(location, []).append(values)
        return output

    def _outcome(self, point: Point) -> list[tuple[int, list[float]]] | ModelPointFailure:
        output = self._outputs[point.folder, point.factor]
        if isinstance(output, str):
            return ModelPointFailure(output)
        rows = output.get(point.location, [])
        if len(rows) != 1:
            return ModelPointFailure(f"the output of the core has {len(rows) or 'no'} row{'s' * (len(rows) > 1)} for "
                                     "the location")
        values = []
        for name, text in zip(self._stage.names, rows[0]):
            try:
                value = float(text)
            except ValueError:
                value = math.nan
            if not math.isfinite(value):
                return ModelPointFailure(f"the output of the core has no finite number for {name}: {text!r}")
            values.append(value)
        return [(declared.PERIOD, values)]

    def project_many(self, model_point_ids) -> list:
        """The one period of each model point, with one value per quantity, or its failure."""
        points = [self._points[model_point_id] for model_point_id in model_point_ids]
        calls = [call for call in dict.fromkeys((point.folder, point.factor) for point in points)
                 if call not in self._outputs]
        if calls:
            for call, result in self._worker.compute(calls).items():
                self._outputs[call] = self._output(result)
        return [self._outcome(point) for point in points]

    def project(self, model_point_id: str) -> list[tuple[int, list[float]]]:
        outcome, = self.project_many([model_point_id])
        if isinstance(outcome, ModelPointFailure):
            raise outcome
        return outcome

    def parameters(self) -> list[dict]:
        """None: what an insurer sets for this core stands in its input files or in its package."""
        return []


class OasislmfAdapter(git_core.GitAdapter):
    """The adapter of the OasisLMF core. The worker count is the number of calls of the core at a time."""

    core = CORE
    stages = {stage.id: StageDeclaration(DomainReference(f"deltarecon-agent/{stage.id}", "1"), stage.names)
              for stage in declared.STAGES.values()}
    determines = frozenset(CORE.kinds)

    def __init__(self, workers=None):
        self.workers = worker_count(workers)

    def repositories_folder(self, given) -> Path:
        return Path(given) if given is not None else REPOSITORIES

    def path_class(self, path) -> str | None:
        return path_class(path)

    def uses(self, stage, path) -> bool:
        return _uses(declared.STAGES[stage], path)

    def environment(self) -> git_core.Environment:
        """The pinned environment: the folder the variable names, else the one of this repository."""
        return CORE.environment(DEFAULT_ENVIRONMENT)

    def locate(self, git_dir, stage, revision, input_revision) -> State:
        return _locate(git_dir, declared.STAGES[stage], revision, input_revision)

    def session(self, git_dir, stage, state, environment, scratch, changed) -> OasislmfSession:
        scratch = scratch.resolve()  # the core names real paths, and a message names none
        if not PLAIN_PATH.fullmatch(str(scratch)):
            raise UsageError(f"the scratch folder {scratch} has a path the shell does not read as one word, and the "
                             "core does not quote every path it hands to the shell; name a folder in TMPDIR whose "
                             "path holds letters, digits and / . , _ + @ % = - alone")
        declaration = declared.STAGES[stage]
        inputs = _inputs(git_dir, declaration, state, changed)
        points = _points(declaration, inputs)
        if any(path_class(path) == "code" for path in changed):
            package = scratch / "state"
            _write(package, _laid_over(git_dir, state.package, changed, "code"))
        else:
            package = _stored(git_dir, environment, state.package)
        worker = Worker(environment, package, inputs, scratch, self.workers)
        worker.load()
        return OasislmfSession(declaration, points, worker)

    def tables(self, git_dir, stage, state, changed) -> tuple[ModelPointTable, ...]:
        declaration = declared.STAGES[stage]
        return model_point_tables(declaration, _inputs(git_dir, declaration, state, changed))
