"""The adapter that connects the delib-testbed core to DeltaRecon.

Select it with

    --engine delib_testbed_adapter:DelibTestbedAdapter --engine-path cores/delib_testbed

It answers the protocol of DeltaRecon (``degelmann.deltarecon.protocol``) for the core
``Degelmann-Solutions/delib-testbed``, life insurance models for modelx. It uses the standard library,
the protocol module and the worker count of DeltaRecon, the ``git`` command, and modules of this
repository: ``git_core`` in ``cores/shared/``, which holds what every adapter does without knowing its
core (reading the clone and the descriptor of the environment, release identities, the history, the
files of a revision, the order of the checks in ``open`` and ``model_point_tables``), and, beside this
one, ``delib_testbed_stages`` (the products, their quantities, the kinds of the columns) and the script
``delib_testbed_worker``, which computes. ``DOMAIN.md`` says what the results mean. The core itself is
never imported here: it runs in worker processes in the pinned environment of the stretch. Nothing of
DeltaRecon is changed.

Stages
------
Ten stages, one per product of the core, named ``testbed_<product>``. A model point is a contract of the
stock (see ``delib_testbed_points``), its id is the ``point_id`` there. Its periods are months, counted
from 0 at the first month the core computes for it (time basis ``projection_month``). The month of the
core's own clock is not exported.

Release identity
----------------
A release is named by three references without an artifact:

- ``code_state`` and ``parameter_set``, both ``git:<repository URL>@<full commit hash>`` of one commit, the
  state commit: it holds the models and the tables they read;
- ``engine_version``: ``delib-testbed-adapter <version>, Python <version>, <module> <version>, ..., lock
  <digits>, points <digits>``: the version of this adapter, the versions the descriptor of the pinned
  environment names, and the first 12 digits of the SHA-256 of the lock and of the model points the
  environment was built from (``delib_testbed_points.digest``). No revision determines it.

There is no ``input_data``: no revision holds the model points of a run, so a run on other points is
another ``engine_version``, a walk has no input to hold, and an input revision named to ``describe``
changes nothing. The model point table the core ships is never read and has no class.

A missing or a surplus reference, two state commits, another repository, a hash that is no commit of
the clone, a commit without the core or without the model of the product, a commit whose files the
clone does not hold, a symbolic link other than the three of each product, and an ``engine_version``
other than the present one are rejected with ``unknown_reference``. ``git_core`` says which operation
reads which reference and how the clone, ``<repositories>/delib-testbed``, is read. ``fetch.py`` makes it.

Running a state
---------------
``open`` restores the files of the stage that have a class, those of the shared core and of the product,
in the scratch folder, lays the contents of enabled elements over them, and makes the links of the
product, by which its model reaches the shared core. As the model point table it writes the points of
the environment, with the columns the schema of the state declares: a column the schema does not know
is left out, because the core refuses a table with a column more. A column the schema declares and the
points lack ends the run with the outcome ``error``.

``project_many`` starts ``delib_testbed_worker.py`` with the interpreter of the pinned environment. It gets
the whole table whatever the selection is, and computes the selected points in ``--workers`` processes;
neither changes a value. The worker gets a fixed list of variables and nothing of the caller's
environment but ``PATH``. A model point the core raises for fails, as the worker describes; a message
names no folder of the run. A model that cannot be read, a process that dies, and versions other than
those of the release identity end the run with the outcome ``error``.

The pinned environment is ``environments/delib-testbed-development`` of this repository, built by
``build_environment.py``, or the folder the variable ``DELIB_TESTBED_ADAPTER_ENVIRONMENT`` names; a
relative path counts from the folder DeltaRecon is called in.

The session computes no target on its own (it has no ``project_target``): DeltaRecon rejects a
target-only run with ``target_not_supported``.

Parameters
----------
The parameter inventory of a run holds one keyed table per file of the class ``parameter``, under its path
in the repository. Its key is the shortest run of columns from the left that tells the rows apart, and
the number of the row where none does. The other columns are its values, without ``basis`` and
``provenance``, which say where a value comes from. A text that writes a number is a number.

Changes
-------
The adapter realises changes of two types of the source ``git``. A ``revision`` names a commit: the
adapter restores the state after the last enabled revision. A ``revision_element`` names a part of one
commit, from the files ``revision_files`` gives: those of the shared core and of the product of the stage
that have a class. The enabled elements, of one commit or of every commit between two states, give a
subset state: the release of the request with the contents
``degelmann.deltarecon.elements.subset_contents`` computes laid over its files. What is refused before
anything is restored stands in ``git_core``.

Model point tables
------------------
``model_point_tables`` gives one table, ``points``: the model points of the stage with the columns the
schema of the state declares, in the order of the stock and with the kinds ``delib_testbed_stages``
gives. It reads the points of the present environment, so it rejects a release whose ``engine_version``
names other points with ``unknown_reference``; its other parts are not checked.

History
-------
The history between two identities is the first-parent chain between their state commits. The class of
a touched path, without rename detection:

- ``.py`` and ``.json`` files below ``core/Core/`` and below the model folder of a product are ``code``, and
  so are the schema files ``schema_*.csv`` in ``core/Core/Data/`` and in the folder of a product;
- every other ``.csv`` file directly in these two places is ``parameter``, but for
  ``model_point_table.csv``;
- every other path has no class.

A path of the shared core is used by every stage, one of a product by its own stage alone.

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
from array import array
from dataclasses import dataclass
from pathlib import Path

from degelmann.deltarecon.protocol import (DomainReference, ModelPointFailure, ModelPointTable, Rejection,
                                           StageDeclaration, TableColumn)
from degelmann.deltarecon.workers import worker_count

# ``--engine-path`` names this folder alone; the modules every adapter shares lie beside it.
SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import delib_testbed_stages as declared
import git_core

# Part of ``engine_version``. Raise it with every change of the adapter, the worker, the stage list or
# the modules in ``cores/shared/`` that can change a result: nothing else tells a record of the older
# code from a new one. The model points have a digest of their own there.
ADAPTER_VERSION = "1"
REPOSITORY_URL = "https://github.com/Degelmann-Solutions/delib-testbed"
SHARED_CORE = "core/Core"                             # the folder of the cells all products share
PRODUCTS = "products"
TABLE = "model_point_table.csv"
SCHEMA = "schema_columns.csv"                         # declares columns of the model point table
NO_VALUE = ("basis", "provenance")                    # the columns of a parameter table that say where it comes from
ROOT = Path(__file__).resolve().parents[2]
REPOSITORIES = ROOT / "repositories"
ENVIRONMENT_VARIABLE = "DELIB_TESTBED_ADAPTER_ENVIRONMENT"
DEFAULT_ENVIRONMENT = ROOT / "environments" / "delib-testbed-development"
WORKER = Path(__file__).resolve().parent / "delib_testbed_worker.py"
POINTS = "points"                                     # the model points, below the environment
THREADS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
NUMBER = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][+-]?[0-9]+)?")
# The links by which the model of each product reaches the shared core, with their targets.
LINKS = {f"{PRODUCTS}/{product.folder}/{product.model}/Core{space}": f"../../../{SHARED_CORE}/{space}"
         for product in declared.PRODUCTS for space in ("Data", "Projection", "Tables")}

CORE = git_core.GitCore(
    name="delib-testbed", adapter=f"delib-testbed-adapter {ADAPTER_VERSION}", repository_url=REPOSITORY_URL,
    clone_name="delib-testbed", kinds=("code_state", "parameter_set"), state_kinds=("code_state", "parameter_set"),
    folders=(SHARED_CORE, PRODUCTS), environment_variable=ENVIRONMENT_VARIABLE,
    fetch_hint="uv run python cores/delib_testbed/fetch.py",
    build_hint="uv run python cores/delib_testbed/build_environment.py",
    digests=(("lock", "lock_sha256"), ("points", "points_sha256")), links=LINKS)
MODELS = {product.folder: product.model for product in declared.PRODUCTS}


def path_class(path: str) -> str | None:
    """The class of a path of the repository: ``parameter``, ``code``, or none."""
    folder, _, name = path.rpartition("/")
    top, _, rest = folder.partition("/")
    product, _, below = rest.partition("/")
    in_core = f"{folder}/".startswith(f"{SHARED_CORE}/")
    in_product = top == PRODUCTS and product in MODELS
    if name.endswith((".py", ".json")):
        return "code" if in_core or (in_product and below.split("/")[0] == MODELS[product]) else None
    if not name.endswith(".csv") or not (folder == f"{SHARED_CORE}/Data" or (in_product and not below)):
        return None
    return "code" if name.startswith("schema_") else None if name == TABLE else "parameter"


def _uses(product: declared.Product, path: str) -> bool:
    """Whether a run of ``product`` uses the path of a revision: the shared core, and the product's own files."""
    return path_class(path) is not None and path.startswith((f"{SHARED_CORE}/", f"{PRODUCTS}/{product.folder}/"))


# --- a state ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class State:
    """What a run restores: the files of the state commit a stage uses, by path and object id, and the links
    of the product that commit holds."""

    files: dict[str, str]
    links: tuple[str, ...]

    def object_id(self, path: str) -> str | None:
        return self.files.get(path)


def _locate(git_dir: Path, product: declared.Product, revision: str) -> State:
    """The files of the state. Raises ``unknown_reference`` when the commit, the shared core, the model of the
    product, or the content of a file is not there."""
    CORE.require_commit(git_dir, revision)
    folder = f"{PRODUCTS}/{product.folder}"
    tree = CORE.tree(git_dir, revision, SHARED_CORE, folder)
    for model in (SHARED_CORE, f"{folder}/{product.model}"):
        if f"{model}/_system.json" not in tree:
            raise Rejection("unknown_reference", f"The commit {revision} holds no model {model}.")
    links = tuple(path for path in tree if path in LINKS and tree[path][0] == git_core.LINK)
    used = {path: entry for path, entry in tree.items() if path in links or _uses(product, path)}
    CORE.require_regular(revision, used)
    files = {path: object_id for path, (_, object_id) in used.items() if path not in links}
    CORE.require_contents(git_dir, files.values(), revision)
    return State(files, links)


def _contents(git_dir: Path, state: State, changed: dict[str, bytes | None]) -> dict[str, bytes]:
    """The contents of the files of ``state`` with ``changed`` laid over them."""
    contents = dict(zip(state.files, CORE.blobs(git_dir, list(state.files.values())))) | changed
    return {path: content for path, content in contents.items() if content is not None}


def _rows(path: str, content: bytes) -> list[dict[str, str]]:
    """The rows of a table of the state by column. Raises ``RuntimeError`` when it is not one."""
    try:
        header, *rows = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        return [dict(zip(header, row, strict=True)) for row in rows if row]
    except (ValueError, csv.Error) as error:
        raise RuntimeError(f"{path} is no table with one field per column in every row: {error}") from None


# --- the model points ------------------------------------------------------------------------


@dataclass(frozen=True)
class Points:
    """The model points of a stage with the columns a state declares."""

    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    @property
    def ids(self) -> list[str]:
        place = self.columns.index(declared.MODEL_POINT_ID)
        return [row[place] for row in self.rows]


def _points(environment: git_core.Environment, product: declared.Product, contents: dict[str, bytes]) -> Points:
    """The model points of the environment as the state with the files ``contents`` takes them. Raises
    ``RuntimeError`` when the state declares a column they lack."""
    known = set()
    for path in (f"{SHARED_CORE}/Data/{SCHEMA}", f"{PRODUCTS}/{product.folder}/{SCHEMA}"):
        if path not in contents:
            raise RuntimeError(f"the state holds no {path}, which declares the columns of a model point")
        known.update(row.get("column", "") for row in _rows(path, contents[path]))
    with (environment.folder / POINTS / f"{product.folder}.csv").open(encoding="utf-8", newline="") as stream:
        header, *rows = csv.reader(stream)
    lacking = sorted(known - set(header))
    if lacking:
        raise RuntimeError(f"the state declares the column {lacking[0]!r} of a model point, which the points of the "
                           "environment lack")
    places = [place for place, name in enumerate(header) if name in known]
    return Points(tuple(header[place] for place in places), tuple(tuple(row[place] for place in places) for row in rows))


# --- the parameters --------------------------------------------------------------------------


def _value(text: str) -> int | float | str:
    if not NUMBER.fullmatch(text):
        return text
    return int(text) if text.lstrip("-").isdigit() else float(text)


def parameter_table(path: str, content: bytes) -> dict:
    """One table of the class ``parameter`` as an entry of the parameter inventory; see "Parameters"."""
    rows = _rows(path, content)
    columns = [name for name in (rows[0] if rows else ()) if name not in NO_VALUE]
    cells = [tuple(_value(row[name]) for name in columns) for row in rows]
    # Compared as DeltaRecon compares keys: 1 and 1.0 are one number. At least one column stays a value.
    width = next((n for n in range(1, len(columns)) if len({row[:n] for row in cells}) == len(cells)), 0)
    if not width:
        columns, cells, width = ["row", *columns], [(number, *row) for number, row in enumerate(cells, 1)], 1
    return {"name": path, "type": "keyed_table", "key_columns": columns[:width], "value_columns": columns[width:],
            "rows": [{"key": list(row[:width]), "values": list(row[width:])} for row in cells]}


# --- the session and the adapter -------------------------------------------------------------


class DelibTestbedSession:
    """One state of a stage, restored in ``scratch``. Values are computed when they are asked for."""

    time_basis = declared.TIME_BASIS

    def __init__(self, product: declared.Product, points: Points, parameters: dict[str, bytes],
                 environment: git_core.Environment, scratch: Path, processes: int):
        self.quantities = product.quantities
        self._product, self._points, self._parameters = product, points, parameters
        self._environment, self._scratch, self._processes = environment, scratch, processes
        self._starts = 0

    def model_point_ids(self) -> list[str]:
        return self._points.ids

    def _plain(self, text: str) -> str:
        """``text`` without the folders of one run."""
        for folder in sorted({str(self._scratch), str(self._scratch.resolve())}, key=len, reverse=True):
            text = text.replace(folder, "<scratch>")
        return text

    def run(self, model_point_ids, values: bool = True) -> dict[str, list[tuple[int, list[float]]] | str]:
        """Per model point its months with one value per quantity, or the message of its failure. Without
        ``values`` a model point that can be computed has no months."""
        self._starts += 1
        results = self._scratch / f"results-{self._starts}"
        results.mkdir()
        job = {"model": str(self._scratch / "state" / PRODUCTS / self._product.folder / self._product.model),
               "points": [int(model_point_id) for model_point_id in model_point_ids],
               "quantities": list(self._product.names), "values": values, "results": str(results),
               "processes": self._processes, "modules": list(self._environment.modules), "adapter": os.getpid()}
        (results / "job").write_text(json.dumps(job), "utf-8")
        # Nothing of the caller's environment reaches the core but the search path of programs.
        variables = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(results), "LC_ALL": "C.UTF-8",
                     "PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8", **dict.fromkeys(THREADS, "1")}
        done = subprocess.run([str(self._environment.interpreter), "-s", "-B", str(WORKER), str(results / "job")],
                              cwd=results, env=variables, stdin=subprocess.DEVNULL, capture_output=True)
        try:
            answer = json.loads((results / "answer.json").read_text("utf-8"))
        except (OSError, ValueError):
            lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
            raise RuntimeError(self._plain(f"the worker ended with status {done.returncode} and wrote no answer"
                                           + (f": {lines[-1].strip()}" if lines else ""))) from None
        imported = git_core.versions(answer["python"], answer["modules"])
        if imported != self._environment.versions:
            raise RuntimeError(f"the worker imports {imported}; the release identity names {self._environment.versions}")
        if "error" in answer:
            raise RuntimeError(self._plain(f"the worker cannot compute the state: {answer['error']}"))
        width, outcomes = len(self._product.names), {}
        for number in range(min(self._processes, len(job["points"]))):
            with (results / f"{number}.values").open("rb") as stream:
                for point, result in json.loads((results / f"{number}.json").read_text("utf-8")):
                    if isinstance(result, str):
                        outcomes[str(point)] = self._plain(result)
                        continue
                    row = array("d")
                    if values:
                        row.fromfile(stream, result * width)
                    flat = row.tolist()
                    outcomes[str(point)] = [(month, flat[month * width:(month + 1) * width])
                                            for month in range(result if values else 0)]
        return outcomes

    def project_many(self, model_point_ids) -> list:
        """The months of each model point, or its failure."""
        model_point_ids = list(model_point_ids)
        outcomes = self.run(model_point_ids) if model_point_ids else {}
        return [ModelPointFailure(outcome) if isinstance(outcome := outcomes[model_point_id], str) else outcome
                for model_point_id in model_point_ids]

    def project(self, model_point_id: str) -> list[tuple[int, list[float]]]:
        outcome, = self.project_many([model_point_id])
        if isinstance(outcome, ModelPointFailure):
            raise outcome
        return outcome

    def parameters(self) -> list[dict]:
        """The parameter tables of the restored state; see "Parameters"."""
        return [parameter_table(path, content) for path, content in self._parameters.items()]


class DelibTestbedAdapter(git_core.GitAdapter):
    """The adapter of the delib-testbed core. The worker count is the number of processes that compute."""

    core = CORE
    stages = {stage: StageDeclaration(DomainReference(f"deltarecon-agent/{stage}", "1"), product.names)
              for stage, product in declared.STAGES.items()}
    determines = frozenset(CORE.kinds)
    holdable = {}  # the model points of a run are in no revision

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
        return _locate(git_dir, declared.STAGES[stage], revision)

    def session(self, git_dir, stage, state, environment, scratch, changed) -> DelibTestbedSession:
        product, contents = declared.STAGES[stage], _contents(git_dir, state, changed)
        points = _points(environment, product, contents)
        table = io.StringIO(newline="")
        csv.writer(table, lineterminator="\n").writerows([points.columns, *points.rows])
        restored = scratch / "state"
        for path, content in (contents | {f"{PRODUCTS}/{product.folder}/{TABLE}": table.getvalue().encode()}).items():
            file = restored.joinpath(*path.split("/"))
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        for path in state.links:
            restored.joinpath(*path.split("/")).symlink_to(LINKS[path])
        parameters = {path: content for path, content in contents.items() if path_class(path) == "parameter"}
        return DelibTestbedSession(product, points, parameters, environment, scratch, self.workers)

    def tables(self, git_dir, stage, state, changed) -> tuple[ModelPointTable, ...]:
        points = _points(self.environment(), declared.STAGES[stage], _contents(git_dir, state, changed))
        columns = tuple(TableColumn(name, declared.column_kind(name)) for name in points.columns)
        return (ModelPointTable("points", columns, points.rows),)

    def model_point_tables(self, stage, release, enabled, manifest_dir, repositories,
                           hold=frozenset()) -> tuple[ModelPointTable, ...]:
        """The table of the points of the present environment, which must be those the release names."""
        CORE.refuse_foreign(enabled)
        present = f"points {self.environment().digests['points'][:git_core.DIGITS]}"
        named = CORE.values(release, (git_core.ENGINE_VERSION,))[git_core.ENGINE_VERSION]
        if present not in named.split(", "):
            raise Rejection("unknown_reference", f"The release identity names the engine_version {named!r}; the "
                            f"pinned environment holds other model points, {present}.")
        return super().model_point_tables(stage, release, enabled, manifest_dir, repositories, hold)
