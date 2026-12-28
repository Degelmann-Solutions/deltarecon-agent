"""Fixtures of the delib-testbed adapter tests: a small Git history of modelx models.

The default tests read no file of the core and use no network. They run the adapter on a history
written here, which has the layout of the core: cells two products share in ``core/Core``, one model per
product that reaches them through symbolic links, and the tables beside it. Two products are there, one
that counts months from issue (``LATER``) and one that counts them from the valuation date (``DIRECT``);
the others hold nothing, so their stages have no state. The worker runs with the interpreter of the tests,
which has modelx, through a descriptor the fixture writes and ``DELIB_TESTBED_ADAPTER_ENVIRONMENT`` names.

Every model computes, per model point and month ``t`` of its clock, from its first month on,

    pols_if(t)  = pols_if(t - 1) * (1 - lapse of the product)       1 in the first month
    premiums(t) = pols_if(t) * premium * FACTOR
    expenses(t) = pols_if(t) * expense of the core + SURCHARGE of the product + t
    net_cf(t)   = premiums(t) - expenses(t),   liability_cf(t) = -net_cf(t)

and gives 0 for every other quantity of its statement. So a value shows which code and which table was
restored, and :meth:`Standin.expected` computes the same value in plain Python. In ``FACTOR`` and in
``SURCHARGE`` the code of a state shows, in ``expense`` a table of the core, in ``lapse`` one of the product,
and in the last term of the expenses the clock of the model, which no export names.
The column ``word`` of a model point can hold an instruction to fail, see ``PROJECTION``. Like the core, the
models refuse a table with a column their schema does not declare.

The main line, oldest first: ``r0`` the first state; ``r1`` doubles the factor (code of the core); ``r2`` raises
the lapse of ``LATER`` (parameter); ``r3`` lets a point of ``LATER`` that is within a policy year open at the
valuation month and no longer at the start of that year (code); ``r4`` raises the expense and the surcharge of
``DIRECT`` (parameter of the core, code of a product); ``r5`` writes a text, the model points the core ships and
a runner (no class). Beside it, each a branch from ``r0``: ``parts`` does what ``r1``, ``r2`` and ``r4`` do in one
revision, with a surcharge in both products; ``declares`` declares a column the points of the environment
have and the other states do not know, ``asks`` one they lack; ``broken`` holds a model that cannot be read, and
``repaired``, the revision after it, one that can and has the higher expense; ``relinked`` has a link with
another target; ``emptied`` lacks the model of ``LATER``.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "cores" / "delib_testbed"
if str(CORE) not in sys.path:
    sys.path.append(str(CORE))  # never first: the scripts of another core have the same names

import delib_testbed_adapter
import delib_testbed_points
import delib_testbed_stages
from degelmann.deltarecon.__main__ import ENGINE_PATH_VARIABLE, ENGINE_VARIABLE, main

ENGINE = ["--engine", "delib_testbed_adapter:DelibTestbedAdapter", "--engine-path", str(CORE)]
LATER, DIRECT = "testbed_kapitallebensversicherung", "testbed_sofortrente"
STAGES = delib_testbed_stages.STAGES

SYSTEM = '{"modelx_version": [0, 32, 0], "serializer_version": 8}'
HEAD = '''\
# modelx: pseudo-python
from modelx.serialize.jsonvalues import *

'''
SPACE = HEAD + '''\
_formula = {formula}

_bases = {bases}

_allow_none = None

_spaces = []

# ---------------------------------------------------------------------------
# Cells

'''
REFERENCES = '''

# ---------------------------------------------------------------------------
# References

'''
DATA = SPACE.format(formula="None", bases="[]") + '''\
def folder():
    return _model.path.parent


def table(name, key):
    return pd.read_csv(folder() / name, index_col=key)


def declared():
    names = []
    for path in (_model.path / "CoreData" / "schema_columns.csv", folder() / "schema_columns.csv"):
        names.extend(pd.read_csv(path, dtype=str, keep_default_na=False)["column"])
    return names


def model_points():
    points = pd.read_csv(folder() / "model_point_table.csv", keep_default_na=False)
    if sorted(points.columns) != sorted(declared()):
        raise ValueError("the model point table does not have the columns of the schema")
    return points.set_index("point_id")


def expense():
    return float(pd.read_csv(_model.path / "CoreData" / "param_core.csv", index_col="item")["value"]["expense"])
''' + REFERENCES + 'pd = ("Module", "pandas")\n'
PROJECTION = SPACE.format(formula="lambda point_id: None", bases="[]") + '''\
def model_point():
    return data.model_points().loc[point_id]


def t_start():
    return 0


def t_end():
    return t_start() + int(model_point()["months"])


def pols_if(t):
    if model_point()["word"] == "circle":
        return pols_if(t + 1)
    if t == t_start():
        return 1.0
    return pols_if(t - 1) * (1 - lapse())


def premiums(t):
    factor = {factor}
    return pols_if(t) * float(model_point()["premium"]) * factor


def result_columns():
    return tuple((name, zero) for name in names)


def zero(t):
    return 0.0


def result_cf():
    word = model_point()["word"]
    if word == "raises":
        raise ValueError("no rule in %s\\nfor point %d" % (data.folder(), point_id))
    if word == "long":
        raise ValueError("long " * 200)
    if word == "dies":
        os._exit(3)
    months = list(range(t_start(), t_end()))
    own = {"pols_if": pols_if, "premiums": premiums, "expenses": expenses, "net_cf": net_cf}
    values = dict((name, [own.get(name, cell)(t) for t in months]) for name, cell in result_columns())
    values["liability_cf"] = [-value for value in values["net_cf"]]
    if word == "infinite":
        values["expenses"][1] = float("inf")
    if word == "narrow":
        del values["zzr"]
    if word == "gap":
        months[1:] = [t + 1 for t in months[1:]]
    return pd.DataFrame(values, index=pd.Index(months, name="t"))
''' + REFERENCES + 'pd = ("Module", "pandas")\n\nos = ("Module", "os")\n'
OWN = SPACE.format(formula="lambda point_id: None", bases='[".CoreProjection"]') + '''\
def lapse():
    return float(data.table("lapse_table.csv", "policy_year")["lapse_rate"][1])


{start}def net_cf(t):
    return premiums(t) - expenses(t)


# The expenses of the product
def expenses(t):
    surcharge = {surcharge}
    return pols_if(t) * data.expense() + surcharge + t
''' + REFERENCES + 'data = ("Interface", ("..", "Data"), "auto")\n\nnames = {names}\n\npoint_id = 1\n'
START = '''\
def t_start():
    return {start}


'''
MODEL = HEAD + '''\
_name = "{name}"

_allow_none = False

_spaces = {spaces}
'''


@dataclass(frozen=True)
class Spec:
    """What a state holds, apart from what every state holds."""

    factor: int = 1
    expense: str = "5"
    lapse: str = "0.25"              # of LATER; DIRECT has 0.5
    at_valuation: bool = False       # where a point of LATER opens
    surcharges: tuple[int, int] = (0, 0)  # of LATER and of DIRECT
    documented: bool = False
    declared: tuple[str, ...] = ()   # further columns the schema of LATER declares
    readable: bool = True
    target: str = "Data"             # of the link CoreData of LATER
    products: tuple[str, ...] = (LATER, DIRECT)


SPECS = {
    "r0": Spec(),
    "r1": Spec(factor=2),
    "r2": Spec(factor=2, lapse="0.5"),
    "r3": Spec(factor=2, lapse="0.5", at_valuation=True),
    "r4": Spec(factor=2, lapse="0.5", at_valuation=True, expense="8", surcharges=(0, 3)),
    "r5": Spec(factor=2, lapse="0.5", at_valuation=True, expense="8", surcharges=(0, 3), documented=True),
    "parts": Spec(factor=2, lapse="0.5", expense="8", surcharges=(1, 3)),
    "declares": Spec(declared=("later_column",)),
    "asks": Spec(declared=("absent_column",)),
    "broken": Spec(readable=False),
    "repaired": Spec(expense="8"),
    "relinked": Spec(target="Projection"),
    "emptied": Spec(products=(DIRECT,)),
}
MAIN_LINE = ("r0", "r1", "r2", "r3", "r4", "r5")

# The model points. ``since`` are the completed months at the valuation date. ``later_column`` is a column no
# state of the main line knows. The last ones fail, and are in the environment of the tests that say so.
COLUMNS = ("point_id", "policy_id", "issue_date", "premium", "months", "since", "word", "later_column")
POINTS = {
    1: ("V1", "2015-01-01", "100", "4", "24", "", "a"),
    2: ("V2", "2016-01-01", "40.5", "3", "0", "", "b"),
    4: ("V4", "2017-07-01", "70", "3", "18", "", "a"),  # within a policy year
    7: ("V7", "2018-01-01", "0", "1", "12", "", "a"),
}
FAILING = {number: (f"V{number}", "2019-01-01", "10", months, "0", word, "a") for number, months, word in (
    (11, "3", "raises"), (12, "3", "circle"), (13, "0", ""), (14, "3", "infinite"), (15, "3", "gap"),
    (16, "3", "narrow"), (17, "3", "long"))}


def table_of(rows, header=COLUMNS) -> bytes:
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows([header, *rows])
    return stream.getvalue().encode("utf-8")


def points_table(points: dict[int, tuple[str, ...]]) -> bytes:
    return table_of([(number, *members) for number, members in points.items()])


def state_files(spec: Spec) -> tuple[dict[str, str], dict[str, str]]:
    """The files of a state and its links."""
    schema = "column,type\n" + "".join(f"{name},text\n" for name in COLUMNS[:-1])
    files = {
        "README.md": "A stand-in for the core.\n",
        "core/Core/_system.json": SYSTEM,
        "core/Core/__init__.py": MODEL.format(name="Core", spaces='["Data", "Projection"]'),
        "core/Core/Data/__init__.py": DATA,
        "core/Core/Data/param_core.csv": f"item,value,basis,provenance\nexpense,{spec.expense},set,by us\n",
        "core/Core/Data/schema_columns.csv": schema,
        "core/Core/Projection/__init__.py": PROJECTION.replace("{factor}", str(spec.factor)),
        "core/param_usage.py": "# no part of a model\n",
    }
    links = {}
    for number, stage in enumerate((LATER, DIRECT)):
        if stage not in spec.products:
            continue
        product = STAGES[stage]
        folder, later = f"products/{product.folder}", stage == LATER
        start = "int(model_point()['since'])" + ("" if spec.at_valuation else " // 12 * 12")
        own = OWN.replace("{start}", START.replace("{start}", start) if later else "").replace(
            "{surcharge}", str(spec.surcharges[number])).replace("{names}", json.dumps(product.names))
        files |= {
            f"{folder}/{product.model}/_system.json": SYSTEM,
            f"{folder}/{product.model}/__init__.py": MODEL.format(
                name=product.model, spaces='["CoreData", "CoreProjection", "Data", "Projection"]'),
            f"{folder}/{product.model}/Data/__init__.py": SPACE.format(formula="None", bases='[".CoreData"]')
            + "def nothing():\n    return None\n" + REFERENCES + 'pd = ("Module", "pandas")\n',
            f"{folder}/{product.model}/Projection/__init__.py": own if spec.readable else "_formula = (\n",
            f"{folder}/lapse_table.csv": f"policy_year,lapse_rate,provenance\n1,{spec.lapse if later else '0.5'},ours\n",
            f"{folder}/rate_table.csv": "scenario_id,t,rate,label,provenance\nbase,1,0.01,flat,ours\nbase,2,0.02,flat,"
                                        "ours\nlow,1,-1e-3,,ours\n",
            f"{folder}/schema_columns.csv": "column,type\n" + "".join(
                f"{name},text\n" for name in (spec.declared if later else ())),
            f"{folder}/model_point_table.csv": f"point_id\n{999 * spec.documented}\n",
            f"{folder}/run.py": f"print({spec.documented})\n",
        }
        links |= {f"{folder}/{product.model}/Core{space}": f"../../../core/Core/{space}"
                  for space in ("Data", "Projection", "Tables")}
        if later:
            links[f"{folder}/{product.model}/CoreData"] = f"../../../core/Core/{spec.target}"
    if spec.documented:
        files["docs/guide.md"] = "How to read the stand-in.\n"
    return files, links


def git(folder: Path, *arguments: str) -> str:
    """The output of a Git command in ``folder``, with a fixed author and no configuration of the user."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
                   "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, env=environment)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8").strip()


def write_state(folder: Path, spec: Spec) -> None:
    """Replace the working tree of ``folder`` by the state ``spec``."""
    for entry in folder.iterdir():
        if entry.name != ".git":
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    files, links = state_files(spec)
    for path, text in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text, "utf-8")
    for path, target in links.items():
        (folder / path).symlink_to(target)


def folder_hashes(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


@dataclass
class Standin:
    """The history of the stand-in and what its states compute."""

    repositories: Path           # the folder that holds the clone
    environment: Path            # the folder of the descriptor and the model points
    revisions: dict[str, str]    # the commit of each named state

    @property
    def clone(self) -> Path:
        return self.repositories / "delib-testbed"

    def reference(self, name: str) -> str:
        return f"git:{delib_testbed_adapter.REPOSITORY_URL}@{self.revisions[name]}"

    def release(self, label: str, name: str) -> dict:
        """The release identity of the state ``name``."""
        version = delib_testbed_adapter.DelibTestbedAdapter(1).environment().engine_version
        return {"label": label, "references": [
            {"kind": "code_state", "value": self.reference(name)},
            {"kind": "parameter_set", "value": self.reference(name)}, {"kind": "engine_version", "value": version}]}

    def spec(self, name: str, **members) -> Spec:
        """The state ``name`` with ``members`` set otherwise: a state a subset of a revision gives."""
        return replace(SPECS[name], **members)

    def expected(self, stage: str, state: str | Spec) -> dict[str, list[tuple[int, list[float]]]]:
        """The months of every model point of the stage at a named state or a ``Spec``, counted from 0."""
        spec, later = SPECS.get(state, state), stage == LATER
        lapse, surcharge = float(spec.lapse) if later else 0.5, spec.surcharges[0 if later else 1]
        outcomes = {}
        for number, (_, _, premium, months, since, *_) in POINTS.items():
            first = 0 if not later else int(since) if spec.at_valuation else int(since) // 12 * 12
            in_force, rows = 1.0, []
            for month in range(int(months)):
                values = dict.fromkeys(STAGES[stage].names, 0.0)
                premiums = in_force * float(premium) * spec.factor
                expenses = in_force * float(spec.expense) + surcharge + first + month
                values |= {"pols_if": in_force, "premiums": premiums, "expenses": expenses, "net_cf": premiums - expenses}
                rows.append((month, list(values.values())))
                in_force *= 1 - lapse
            outcomes[str(number)] = rows
        return outcomes


def environment_of(folder: Path, points: dict[int, tuple[str, ...]] = POINTS) -> Path:
    """A folder with the descriptor of the interpreter of the tests and the model points ``points``."""
    import modelx
    import pandas
    files = {f"{product.folder}.csv": points_table(points) for product in STAGES.values()}
    (folder / "points").mkdir(parents=True)
    for name, content in files.items():
        (folder / "points" / name).write_bytes(content)
    (folder / "environment.json").write_text(json.dumps({
        "name": "tests", "interpreter": sys.executable, "python": platform.python_version(),
        "modules": {"modelx": modelx.__version__, "pandas": pandas.__version__},
        "lock_sha256": hashlib.sha256(b"the environment of the tests has no lock").hexdigest(),
        "points_sha256": delib_testbed_points.digest(files)}), "utf-8")
    return folder


def build(root: Path) -> Standin:
    clone = root / "repositories" / "delib-testbed"
    clone.mkdir(parents=True)
    git(clone, "init", "--quiet", "--initial-branch=main")
    revisions = {}
    for name, spec in SPECS.items():
        if name not in MAIN_LINE and name != "repaired":  # which follows on ``broken``
            git(clone, "checkout", "--quiet", "-b", name, revisions["r0"])
        write_state(clone, spec)
        git(clone, "add", "--all")
        git(clone, "commit", "--quiet", "--message", f"The state {name}")
        revisions[name] = git(clone, "rev-parse", "HEAD")
    git(clone, "checkout", "--quiet", "main")
    return Standin(clone.parent, environment_of(root / "environment"), revisions)


@pytest.fixture(scope="session")
def standin_history(tmp_path_factory) -> Standin:
    return build(tmp_path_factory.mktemp("delib-testbed-standin"))


@pytest.fixture(autouse=True)
def isolated(request, monkeypatch, tmp_path):
    """A default test reads the stand-in alone: the environment of the tests and no folder of this
    repository. A test marked ``real_core`` is left as the adapter is."""
    for variable in (ENGINE_VARIABLE, ENGINE_PATH_VARIABLE, delib_testbed_adapter.ENVIRONMENT_VARIABLE):
        monkeypatch.delenv(variable, raising=False)
    if request.node.get_closest_marker("real_core"):
        yield
        return
    standin = request.getfixturevalue("standin_history")
    monkeypatch.setenv(delib_testbed_adapter.ENVIRONMENT_VARIABLE, str(standin.environment))
    monkeypatch.setattr(delib_testbed_adapter, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setattr(delib_testbed_adapter, "DEFAULT_ENVIRONMENT", tmp_path / "no-environment")
    before = folder_hashes(standin.clone)
    yield
    assert folder_hashes(standin.clone) == before, "a test has changed the clone"


@pytest.fixture
def standin(standin_history) -> Standin:
    return standin_history


@pytest.fixture
def failing_environment(monkeypatch, tmp_path) -> Path:
    """An environment with model points that fail beside those that do not."""
    folder = environment_of(tmp_path / "failing-environment", POINTS | FAILING)
    monkeypatch.setenv(delib_testbed_adapter.ENVIRONMENT_VARIABLE, str(folder))
    return folder


@pytest.fixture
def failing_stock() -> bytes:
    """A stock of four model points, of which two fail at every state that can be read."""
    points = POINTS | FAILING
    return points_table({number: points[number] for number in (1, 2, 11, 13)})


@pytest.fixture
def scratch(monkeypatch, tmp_path) -> Path:
    """The temporary folder of the process, empty: a state that is restored shows there."""
    folder = tmp_path / "temporary"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture
def deltarecon(standin):
    """A command of DeltaRecon with the adapter and the stand-in history; returns its exit status."""
    def command(name: str, *arguments, repositories: Path | None = None) -> int:
        selected = [] if name == "compare" else [*ENGINE, "--repositories", str(repositories or standin.repositories)]
        return main([name, *(str(argument) for argument in arguments), *selected])
    return command
