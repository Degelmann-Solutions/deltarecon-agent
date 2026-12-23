"""Fixtures of the GETTSIM adapter tests: a small Git history with a stand-in core.

The default tests read no file of the GETTSIM core and use no network. They run the adapter on
a history written here: a package ``gettsim`` with the call surface of the core
(``set_up_policy_environment``, ``compute_taxes_and_transfers``), one YAML parameter file, and
one generated table per stage with the input columns the stage lists name. The worker runs
with the interpreter of the tests, through a descriptor the fixture writes and
``GETTSIM_ADAPTER_ENVIRONMENT`` names; the stand-in needs pandas and PyYAML only.

The stand-in computes, per row and target,

    rate * FACTOR * (own + household) + extra + overriding / 2
        + 100 * month + day + 1000 * position + 10000 * calls + OFFSET + supplements

- ``own``: the sum of every column of the row it is given, ``household``: the sum of ``own``
  over the rows of the household in the call;
- ``extra``: the sum of what the functions it is given return for the row's group;
- ``overriding``: the sum of the row over the overriding columns it is given;
- ``month`` and ``day``: of the policy date; ``position``: of the target in its list of
  targets; ``calls``: the number of targets of the call;
- ``rate`` from the YAML file, ``FACTOR`` and ``OFFSET`` from a module, in two places far
  enough apart that a change of each is a hunk of its own;
- ``supplements``: the sum of ``AMOUNT`` over the modules ``extra_*.py`` of the package.

It refuses a column or a target it does not know, an overriding column that is not in the
data, and a repeated ``p_id``. So a value shows which columns, functions, date and targets
the adapter passed, and :meth:`Standin.expected` computes the same value in plain Python from
the generated table. The module ``names`` lists the columns at its top and the targets at its
end, so that a rename of a column that is also a target is two hunks. The preparation it
expects per stage is written out in ``PREPARATION`` and ``OVERRIDING``, not read from the stage
lists. The tax unit 11 stands in both years of a
table, so a sum over the tax unit shows whether it was formed within the group of a year.

The main line, oldest first: ``r0`` the first state; ``r1`` raises the rate (parameter);
``r2`` doubles the factor (code); ``r3`` changes and extends the child benefit table (data);
``r4`` renames the rent column in the code and the tables; ``r5`` renames the child benefit
basis; ``r6`` renames the housing benefit table; ``r7`` writes documentation and a test (no
class); ``r8`` merges the branch ``side``, whose one commit adds a comment to the parameters.
Beside it: ``broken_year``, whose core raises for 2011; ``broken_policy``, whose policy
environment cannot be set up for 2011 and says so in a message of several lines; and
``broken_value``, whose core returns a value that is not a number for person 3. Three more
branches from ``r0`` hold revisions to split: on the branch ``parts``, ``ready`` adds the
supplement ``extra_old.py``, and ``parts`` raises the rate (parameter), doubles the factor and
sets the offset (two hunks of code), adds the supplement ``extra_new.py`` and deletes the old one
(two modules), changes and extends the child benefit table (data), makes ``standin.py``
executable (its mode alone) and writes documentation and a test (no class); each element moves a
value of its own. ``moved`` renames the housing benefit table and raises a rent in it. ``renamed``
raises the rate (parameter), sets the offset, and renames ``FACTOR`` in the module that sets it and
in the two lines of ``standin.py`` that read it (three hunks of code): a part of the new name fails
in the core, and all of it moves no value. The branch ``repeated`` holds person 1 of 2010 twice in
the child benefit table, so the stand-in fails the model points of 2010 there.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "cores" / "gettsim"
sys.path.insert(0, str(CORE))

import gettsim_adapter
import gettsim_stages
from degelmann.deltarecon.__main__ import ENGINE_PATH_VARIABLE, ENGINE_VARIABLE, main

ENGINE = ["--engine", "gettsim_adapter:GettsimAdapter", "--engine-path", str(CORE)]
# The renames of the core as the stage lists hold them; a default test runs with those of the stand-in.
REAL_RENAMES = gettsim_stages.COLUMN_RENAMES + gettsim_stages.TABLE_RENAMES

# Person, household, tax unit, year, month of each row of a generated table. The key 11 names a
# tax unit of 2010 and another one of 2011: a sum over the whole table would mix the two.
ROWS = ((1, 1, 11, 2010, 1), (2, 1, 11, 2010, 1), (3, 1, 12, 2010, 1), (4, 2, 21, 2010, 1),
        (5, 3, 11, 2011, 1), (6, 3, 31, 2011, 8))
EXTENSION = (7, 4, 41, 2011, 1)  # the row r3 adds to the child benefit table
TARGET_ORDER = sorted(gettsim_stages.UNITS)
RENT = ("kaltmiete_m_hh", "bruttokaltmiete_m_hh")
BASIS = ("kindergeld_m_tu_basis", "kindergeld_m_basis_tu")
HOUSING_TABLE = ("test_dfs_wg.csv", "test_dfs_wohngeld.csv")
# What the revision ``parts`` sets, each in a decimal place of its own: the offset, and the AMOUNT
# of the supplement it adds and of the one it deletes.
OFFSET, NEW_AMOUNT, OLD_AMOUNT = 1_000_000, 300_000_000, 20_000_000

# What the test module of a stage does before the call, beyond passing the input columns:
# derived columns (name, summed column, factor) over the tax unit, the column whose sum over
# the tax unit replaces a function, month and day of the policy date, and whether all targets
# are computed in one call. Stages that are not named pass the year and compute one target per call.
PREPARATION = {
    "eltg": {"derived": (("soli_st_tu", "soli_st_m", 12), ("eink_st_tu", "eink_st_m", 12))},
    "tax_sched": {"derived": (("zu_verst_eink_kein_kinderfreib_tu", "zu_verst_eink_kein_kinderfreib", 1),
                              ("zu_verst_eink_kinderfreib_tu", "zu_verst_eink_kinderfreib", 1))},
    "wg": {"replaced": "eink_st_m"},
    "pensions": {"date": (7, 1)},
    "uhv": {"month": "monat"},
    "tax_transfer": {"one_call": True},
}

# The input and derived columns a stage passes as overriding columns, by their names at the
# first state. Stages that are not named pass none.
OVERRIDING = {
    "alg2": ("arbeitsl_geld_m", "soli_st_tu", "kindergeld_m_hh", "unterhaltsvors_m", "elterngeld_m", "eink_st_tu",
             "sozialv_beitr_m"),
    "eltg": ("soli_st_tu", "sozialv_beitr_m", "eink_st_tu"),
    "favorability_check": ("st_kein_kind_freib_tu", "st_kind_freib_tu", "abgelt_st_tu", "kindergeld_m_basis",
                           "kindergeld_m_tu_basis"),
    "kiz": ("alleinerziehenden_mehrbedarf_hh", "arbeitsl_geld_2_eink_hh", "kindergeld_m_hh", "unterhaltsvors_m",
            "arbeitsl_geld_2_brutto_eink_hh", "kindergeld_anspruch"),
    "prio": ("kinderzuschlag_m_vorläufig", "wohngeld_basis_hh", "regelbedarf_m_hh", "kindergeld_m_hh",
             "unterhaltsvors_m_hh", "arbeitsl_geld_2_eink_hh"),
    "soli": ("st_kind_freib_tu", "abgelt_st_tu"),
    "tax_sched": ("zu_verst_eink_kein_kinderfreib_tu", "zu_verst_eink_kinderfreib_tu", "brutto_eink_5"),
    "uhv": ("arbeitsl_geld_m",),
    "vorsorge": ("ges_krankenv_beitr_m", "arbeitsl_v_beitr_m", "pflegev_beitr_m", "rentenv_beitr_m"),
    "wg": ("elterngeld_m", "arbeitsl_geld_m", "unterhaltsvors_m", "ertragsanteil", "brutto_eink_1", "brutto_eink_4",
           "brutto_eink_5", "brutto_eink_6", "ges_krankenv_beitr_m", "rentenv_beitr_m", "kindergeld_anspruch"),
    "zve": ("ges_krankenv_beitr_m", "arbeitsl_v_beitr_m", "pflegev_beitr_m", "rentenv_beitr_m"),
}

INIT = """\
from gettsim.standin import compute_taxes_and_transfers, set_up_policy_environment
"""
# Lines between two constants of a module, more than two hunks share as context.
FILLER = "".join(f"# Line {number} between two constants.\n" for number in range(1, 9))

STANDIN = """\
import datetime
import inspect
import os

import pandas as pd
import yaml

import importlib

from gettsim.formula import FACTOR, OFFSET
from gettsim.names import COLUMNS, TARGETS


def no_tax(eink_st_m, tu_id):
    return eink_st_m.groupby(tu_id).sum() * 0


def supplements():  # the sum of AMOUNT over the modules extra_*.py of the package
    total = 0
    for name in sorted(os.listdir(os.path.dirname(__file__))):
        if name.startswith("extra_") and name.endswith(".py"):
            total += importlib.import_module("gettsim." + name[:-3]).AMOUNT
    return total


def set_up_policy_environment(date) -> tuple:
    if isinstance(date, int):
        date = datetime.date(date, 1, 1)
    elif isinstance(date, str):  # year-month or year-month-day, a month also without a leading zero
        year, month, *day = (int(part) for part in date.split("-"))
        date = datetime.date(year, month, day[0] if day else 1)
    folder = os.path.join(os.path.dirname(__file__), "parameters")
    params = {"date": date}
    for name in sorted(os.listdir(folder)):
        if name.endswith(".yaml"):
            with open(os.path.join(folder, name), encoding="utf-8") as stream:
                params[name[:-5]] = yaml.safe_load(stream)
    if params["standin"].get("fail_policy_year") == date.year:
        raise ValueError("there is no policy environment for the years\\n[\\n    %d,\\n]" % date.year)
    return params, {"eink_st_tu": no_tax}


def compute_taxes_and_transfers(data, params, functions, targets=None,
                                columns_overriding_functions=None) -> pd.DataFrame:
    names = [targets] if isinstance(targets, str) else list(targets)
    for name in data.columns:
        if name not in COLUMNS:
            raise ValueError("the stand-in core knows no column %s" % name)
    for name in names:
        if name not in TARGETS:
            raise ValueError("the stand-in core knows no target %s" % name)
    overriding = list(columns_overriding_functions or [])
    for name in overriding:
        if name not in data.columns:
            raise ValueError("the overriding column %s is not in the data" % name)
    if data["p_id"].duplicated().any():
        raise ValueError("p_id is not unique")
    settings, date = params["standin"], params["date"]
    if settings.get("fail_year") == date.year:
        raise ValueError("no policy for %d" % date.year)
    own = data.sum(axis=1)
    household = own.groupby(data["hh_id"]).transform("sum")
    extra = own * 0
    for name in sorted(functions):
        arguments = list(inspect.signature(functions[name]).parameters)
        if all(argument in data.columns for argument in arguments):
            per_group = functions[name](**{argument: data[argument] for argument in arguments})
            extra = extra + data["tu_id" if name.endswith("_tu") else "hh_id"].map(per_group)
    rate = settings["rate"][datetime.date(2000, 1, 1)]["scalar"]
    added = OFFSET + supplements()
    result = pd.DataFrame(index=data.index)
    for name in names:
        value = (rate * FACTOR * (own + household) + extra + data[overriding].sum(axis=1) / 2
                 + 100 * date.month + date.day + 1000 * TARGETS.index(name) + 10000 * len(names) + added)
        if settings.get("nan_person") is not None:
            value = value.where(data["p_id"] != settings["nan_person"], float("nan"))
        result[name] = value
    return result
"""


@dataclass(frozen=True)
class Spec:
    """One state of the stand-in core."""

    rate: int = 2
    factor: int = 1
    variant: int = 0                              # 1: the child benefit table is changed and extended
    renames: tuple[tuple[str, str], ...] = ()     # column names of the code and the table headers
    files: tuple[tuple[str, str], ...] = ()       # table file names
    settings: tuple[tuple[str, object], ...] = ()  # further members of the parameter file
    documented: bool = False
    offset: int = 0                               # OFFSET of the module formula
    extras: tuple[tuple[str, int], ...] = ()      # the modules extra_<name>.py and their AMOUNT
    housing: int = 0                              # 1: a rent of the housing benefit table is raised
    executable: bool = False                      # the module standin.py is executable
    repeated: bool = False                        # the child benefit table holds its first row twice
    factor_name: str = "FACTOR"                   # the name of the constant FACTOR in the code

    def name(self, name: str) -> str:
        for old, new in self.renames:
            if name == old:
                name = new
        return name


SPECS = {
    "r0": Spec(),
    "r1": Spec(rate=3),
    "r2": Spec(rate=3, factor=2),
    "r3": Spec(rate=3, factor=2, variant=1),
    "r4": Spec(rate=3, factor=2, variant=1, renames=(RENT,)),
    "r5": Spec(rate=3, factor=2, variant=1, renames=(RENT, BASIS)),
    "r6": Spec(rate=3, factor=2, variant=1, renames=(RENT, BASIS), files=(HOUSING_TABLE,)),
    "r7": Spec(rate=3, factor=2, variant=1, renames=(RENT, BASIS), files=(HOUSING_TABLE,), documented=True),
    "side": Spec(rate=3, factor=2, variant=1, renames=(RENT, BASIS), files=(HOUSING_TABLE,),
                 settings=(("comment", "The rate follows the law."),)),
    "r8": Spec(rate=3, factor=2, variant=1, renames=(RENT, BASIS), files=(HOUSING_TABLE,), documented=True,
               settings=(("comment", "The rate follows the law."),)),
    "broken_year": Spec(settings=(("fail_year", 2011),)),
    "broken_policy": Spec(settings=(("fail_policy_year", 2011),)),
    "broken_value": Spec(settings=(("nan_person", 3),)),
    "ready": Spec(extras=(("old", OLD_AMOUNT),)),
    "parts": Spec(rate=3, factor=2, offset=OFFSET, variant=1, extras=(("new", NEW_AMOUNT),), documented=True,
                  executable=True),
    "moved": Spec(files=(HOUSING_TABLE,), housing=1),
    "repeated": Spec(repeated=True),
    "renamed": Spec(rate=3, offset=OFFSET, factor_name="MULTIPLIER"),
}
MAIN_LINE = ("r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8")
MESSAGES = {
    "r0": "The first state", "r1": "Raise the rate", "r2": "Double the factor",
    "r3": "Extend the child benefit table\n\nOne person more, and the first person is older.",
    "r4": "Rename the rent column", "r5": "Rename the child benefit basis",
    "r6": "Rename the housing benefit table", "r7": "Write documentation", "side": "Note the source of the rate",
    "r8": "Merge the note", "broken_year": "Break 2011", "broken_policy": "Break the policy environment of 2011",
    "broken_value": "Break person 3", "ready": "Add the old supplement",
    "parts": "Raise the rate and the factor, set the offset, replace the supplement, extend the child benefit table",
    "moved": "Rename the housing benefit table and raise a rent",
    "repeated": "Repeat the first person of 2010 in the child benefit table",
    "renamed": "Raise the rate, set the offset and rename the factor",
}


def table_rows(stage: gettsim_stages.Stage, spec: Spec) -> list[dict]:
    """The rows of the generated table of ``stage`` at the state ``spec``, by names of the first state."""
    variant = spec.variant
    layout = list(ROWS) + ([EXTENSION] if variant and stage.table == "kindergeld" else [])
    layout += [ROWS[0]] if spec.repeated and stage.table == "kindergeld" else []
    rows = []
    for index, (person, household, unit, year, month) in enumerate(layout):
        row = {"p_id": person, "hh_id": household, "tu_id": unit, "jahr": year}
        if stage.month is not None:
            row[stage.month] = month
        for position, name in enumerate(stage.inputs):
            row.setdefault(name, 1 + (3 * index + 5 * position) % 7)
        if variant and stage.table == "kindergeld" and index == 0:
            row["alter"] += 10
        if spec.housing and stage.table == "wg" and index == 0:
            row["kaltmiete_m_hh"] += 10
        rows.append(row)
    return rows


def table_text(stage: gettsim_stages.Stage, spec: Spec) -> str:
    """The table as CSV: the input columns, the year, columns of expected values, two columns
    without a name, and the first column once more. Only the first group is ever to be read."""
    inputs = list(stage.inputs) + ([] if "jahr" in stage.inputs else ["jahr"])
    expected = [name for name in stage.targets if name not in inputs]
    header = [spec.name(name) for name in inputs + expected] + ["", "", spec.name(inputs[0])]
    lines = [",".join(header)]
    for row in table_rows(stage, spec):
        lines.append(",".join([str(row[name]) for name in inputs] + ["999"] * len(expected) + ["", "", "999"]))
    return "\n".join(lines) + "\n"


def parameter_text(spec: Spec) -> str:
    lines = ["rate:", "  2000-01-01:", f"    scalar: {spec.rate}", "    note: null",
             "factor_note: The factor stands in the code.", "limits: [1, .inf]", "empty: {}"]
    lines += [f"{key}: {json.dumps(value)}" for key, value in spec.settings]
    return "\n".join(lines) + "\n"


def write_state(folder: Path, spec: Spec) -> None:
    """Replace the working tree of ``folder`` by the state ``spec``."""
    for entry in folder.iterdir():
        if entry.name != ".git":
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    package = folder / "gettsim"
    (package / "parameters").mkdir(parents=True)
    (package / "tests" / "test_data").mkdir(parents=True)
    columns = {"monat"}
    for stage in gettsim_stages.STAGES.values():
        columns.update(stage.inputs)
        columns.update(name for name, _, _ in PREPARATION.get(stage.table, {}).get("derived", ()))
        file = stage.file
        for old, new in spec.files:
            file = new if file == old else file
        (package / "tests" / "test_data" / file).write_text(table_text(stage, spec), "utf-8")
    (package / "__init__.py").write_text(INIT, "utf-8")
    (package / "standin.py").write_text(STANDIN.replace("FACTOR", spec.factor_name), "utf-8")
    (package / "formula.py").write_text(
        f"{spec.factor_name} = {spec.factor}\n{FILLER}OFFSET = {spec.offset}\n", "utf-8")
    (package / "names.py").write_text(
        f"COLUMNS = {sorted(spec.name(name) for name in columns)!r}\n{FILLER}"
        f"TARGETS = {[spec.name(name) for name in TARGET_ORDER]!r}\n", "utf-8")
    for name, amount in spec.extras:
        (package / f"extra_{name}.py").write_text(f"AMOUNT = {amount}\n", "utf-8")
    if spec.executable:
        (package / "standin.py").chmod(0o755)
    (package / "parameters" / "__init__.py").write_text("", "utf-8")
    (package / "parameters" / "standin.yaml").write_text(parameter_text(spec), "utf-8")
    (package / "tests" / "__init__.py").write_text("", "utf-8")
    if spec.documented:
        (package / "tests" / "test_standin.py").write_text("def test_nothing():\n    pass\n", "utf-8")
        (folder / "docs").mkdir()
        (folder / "docs" / "guide.txt").write_text("How to read the stand-in.\n", "utf-8")


def git(folder: Path, *arguments: str) -> str:
    """The output of a Git command in ``folder``, with a fixed author and no configuration of the user."""
    environment = {"PATH": os.environ.get("PATH", os.defpath), "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
                   "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}
    done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, env=environment)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")
    return done.stdout.decode("utf-8").strip()


def folder_hashes(folder: Path) -> dict[str, str]:
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


@dataclass
class Standin:
    """The history of the stand-in core and what its states compute."""

    repositories: Path           # the folder that holds the clone
    environment: Path            # the folder of the descriptor of the test interpreter
    revisions: dict[str, str]    # the commit of each named state

    @property
    def clone(self) -> Path:
        return self.repositories / "gettsim"

    @property
    def engine_version(self) -> str:
        return gettsim_adapter._environment().engine_version

    def reference(self, name: str) -> str:
        return f"git:{gettsim_adapter.REPOSITORY_URL}@{self.revisions[name]}"

    def release(self, label: str, code: str, data: str | None = None) -> dict:
        """The release identity of the state ``code`` on the table of ``data``."""
        return {"label": label, "references": [
            {"kind": "code_state", "value": self.reference(code)},
            {"kind": "parameter_set", "value": self.reference(code)},
            {"kind": "input_data", "value": self.reference(data or code)},
            {"kind": "engine_version", "value": self.engine_version}]}

    def spec(self, name: str, **members) -> Spec:
        """The state ``name`` with ``members`` set otherwise: a state a subset of a revision gives."""
        return replace(SPECS[name], **members)

    def table(self, stage_id: str, name: str) -> str:
        """The table of the stage at the state ``name``, as its CSV text."""
        return table_text(gettsim_stages.STAGES[stage_id], SPECS[name])

    def rows(self, stage_id: str, name: str, columns) -> list[tuple[str, ...]]:
        """The values of ``columns``, names of the first state, in each row of the table of the stage
        at the state ``name``, as the text the table writes."""
        return [tuple(str(row[column]) for column in columns)
                for row in table_rows(gettsim_stages.STAGES[stage_id], SPECS[name])]

    def expected(self, stage_id: str, code: str | Spec, data: str | Spec | None = None) -> dict[str, list[float]]:
        """The values of every model point of the stage: the state ``code`` on the table of ``data``,
        each a named state or a ``Spec``."""
        stage, spec = gettsim_stages.STAGES[stage_id], SPECS.get(code, code)
        preparation = PREPARATION.get(stage.table, {})
        month_column = preparation.get("month")
        groups: dict[tuple, list[dict]] = {}
        for row in table_rows(stage, SPECS.get(data or code, data or code)):
            groups.setdefault((row["jahr"], row[month_column] if month_column else None), []).append(row)
        values = {}
        for (year, month), rows in groups.items():
            frames = [{name: row[name] for name in stage.inputs} for row in rows]
            for name, summed, factor in preparation.get("derived", ()):
                for frame, row in zip(frames, rows):
                    frame[name] = factor * sum(other[summed] for other in rows if other["tu_id"] == row["tu_id"])
            own = [sum(frame.values()) for frame in frames]
            policy_month, day = (month, 1) if month_column else preparation.get("date", (1, 1))
            calls = len(stage.targets) if preparation.get("one_call") else 1
            for index, row in enumerate(rows):
                household = sum(own[i] for i, other in enumerate(rows) if other["hh_id"] == row["hh_id"])
                extra = (sum(other[preparation["replaced"]] for other in rows if other["tu_id"] == row["tu_id"])
                         if "replaced" in preparation else 0)
                overriding = sum(frames[index][name] for name in OVERRIDING.get(stage.table, ()))
                added = spec.offset + sum(amount for _, amount in spec.extras)
                values[f"{stage.table}/{row['p_id']}/{year}"] = [
                    float(spec.rate * spec.factor * (own[index] + household) + extra + overriding / 2
                          + 100 * policy_month + day + 1000 * TARGET_ORDER.index(target) + 10000 * calls + added)
                    for target in stage.targets]
        return values


def build(root: Path) -> Standin:
    repositories = root / "repositories"
    clone = repositories / "gettsim"
    clone.mkdir(parents=True)
    git(clone, "init", "--quiet", "--initial-branch=main")
    revisions = {}

    def commit(name: str) -> None:
        write_state(clone, SPECS[name])
        git(clone, "add", "--all")
        git(clone, "commit", "--quiet", "--allow-empty", "--message", MESSAGES[name])
        revisions[name] = git(clone, "rev-parse", "HEAD")

    for name in MAIN_LINE[:7]:
        commit(name)
    git(clone, "checkout", "--quiet", "-b", "side")
    commit("side")
    git(clone, "checkout", "--quiet", "main")
    commit("r7")
    git(clone, "merge", "--quiet", "--no-ff", "--message", MESSAGES["r8"], "side")
    revisions["r8"] = git(clone, "rev-parse", "HEAD")
    for name in ("broken_year", "broken_policy", "broken_value"):
        git(clone, "checkout", "--quiet", "-b", name, revisions["r0"])
        commit(name)
    for branch, names in (("parts", ("ready", "parts")), ("moved", ("moved",)), ("repeated", ("repeated",)),
                          ("renamed", ("renamed",))):
        git(clone, "checkout", "--quiet", "-b", branch, revisions["r0"])
        for name in names:
            commit(name)
    git(clone, "checkout", "--quiet", "main")

    import pandas
    import yaml
    environment = root / "environment"
    environment.mkdir()
    (environment / gettsim_adapter.DESCRIPTOR).write_text(json.dumps({
        "name": "tests", "interpreter": sys.executable, "python": platform.python_version(),
        "modules": {"pandas": pandas.__version__, "yaml": yaml.__version__},
        "lock_sha256": hashlib.sha256(b"the environment of the tests has no lock").hexdigest()}), "utf-8")
    return Standin(repositories, environment, revisions)


@pytest.fixture(scope="session")
def standin_history(tmp_path_factory) -> Standin:
    return build(tmp_path_factory.mktemp("gettsim-standin"))


@pytest.fixture(autouse=True)
def isolated(request, monkeypatch, tmp_path):
    """A default test reads the stand-in alone: the environment of the tests, the renames at the
    revisions of the stand-in history, and no folder of this repository. A test marked
    ``real_core`` is left as the adapter is."""
    for variable in (ENGINE_VARIABLE, ENGINE_PATH_VARIABLE):
        monkeypatch.delenv(variable, raising=False)
    if request.node.get_closest_marker("real_core"):
        monkeypatch.delenv(gettsim_adapter.ENVIRONMENT_VARIABLE, raising=False)
        yield
        return
    standin = request.getfixturevalue("standin_history")
    monkeypatch.setenv(gettsim_adapter.ENVIRONMENT_VARIABLE, str(standin.environment))
    monkeypatch.setattr(gettsim_adapter, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setattr(gettsim_adapter, "DEFAULT_ENVIRONMENT", tmp_path / "no-environment")
    renames = gettsim_stages.Rename
    monkeypatch.setattr(gettsim_stages, "COLUMN_RENAMES", (renames(standin.revisions["r5"], *BASIS),
                                                           renames(standin.revisions["r4"], *RENT)))
    monkeypatch.setattr(gettsim_stages, "TABLE_RENAMES", (renames(standin.revisions["r6"], *HOUSING_TABLE),))
    before = folder_hashes(standin.clone)
    yield
    assert folder_hashes(standin.clone) == before, "a test has changed the clone"


@pytest.fixture
def standin(standin_history) -> Standin:
    return standin_history


@pytest.fixture
def real_renames() -> tuple:
    return REAL_RENAMES


@pytest.fixture
def deltarecon(standin):
    """A command of DeltaRecon with the adapter and the stand-in history; returns its exit status."""
    def command(name: str, *arguments, repositories: Path | None = None) -> int:
        selected = [] if name == "compare" else [*ENGINE, "--repositories", str(repositories or standin.repositories)]
        return main([name, *(str(argument) for argument in arguments), *selected])
    return command
