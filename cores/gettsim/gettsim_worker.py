"""The worker of the GETTSIM adapter: computes one table of one state of the core.

    <interpreter of the pinned environment> gettsim_worker.py <job file>

The adapter runs on another Python than the core, so it starts this script in the pinned
environment of the stretch and exchanges two JSON files with it. The script must run on
Python 3.8. It imports the standard library, pandas and PyYAML of its environment, every module
of ``modules`` to report its version, and the core from the restored state; it imports nothing
of the adapter. Everything it needs to know about the stage stands in the job.

The job:

- ``state``: the folder that holds the package ``gettsim`` of the state;
- ``table``: the table of the stage, a CSV file;
- ``result``: the file to write;
- ``modules``: the modules whose versions are reported, by import name;
- ``parameters``: the folder of the YAML parameter files, relative to ``state``;
- ``stage``: the table name and the names of the person, year and month columns in the table;
  ``inputs`` and ``targets`` as pairs of the name in the table or in the export and the name
  the core of this state uses; ``overriding``, ``derived`` and ``replaced`` in names of the
  core; ``date`` and ``calls`` as ``gettsim_stages`` describes them.

What it does:

1. It reports the version of Python and of each module of ``modules``.
2. It lists every leaf of every YAML file that lies directly in the folder ``parameters``, as a
   scalar named ``<file>/<key>/<key>/...``. A date is written in ISO form; a leaf without a
   value as the text ``null``; a number that is not finite as ``inf``, ``-inf`` or ``nan``; an
   empty mapping or list as ``{}`` or ``[]``.
3. It reads the input columns of the table, with the defaults of ``pandas.read_csv``, and
   groups the rows by year, and by month where the stage names a month column. A group is what
   the core computes together: its rows share one policy date.
4. For each group it does what the test module of the stage does before the call: it takes the
   input columns in their order, adds the derived columns, and, per call, sets up the policy
   environment of the date anew, replaces the replaced functions, and calls the core on a copy
   of the frame, for one quantity or for all of them.
5. It writes one entry per row of the table, in the order of the table: the id
   ``<table>/<person>/<year>``, the year as the period, and the values in the order of
   ``targets``, or the message of a failure. When the core raises for a group, every row of the
   group fails with ``The year <year>: <what> raised <kind>: <message>``; where the stage names
   a month column the message begins ``The year <year>, month <month>:``. ``<what>`` is the
   quantity of the call, by its name in the export, or ``the <n> quantities`` for a call that
   computes several, or ``the policy environment of <date>`` when setting up the policy
   environment raises. ``<message>`` is the whole message of the exception on one line: every
   run of blanks and line breaks is one blank, and of a message longer than 500 characters the
   first 500 stand, followed by `` ...``. An exception without a message gives ``<kind>`` alone.
   A row with a value that is no finite number fails alone, with ``The value of <quantity> is
   not a finite number: <value>`` or ``The value of <quantity> is no number: <value>``.

The result:

- ``python``: the version of the interpreter;
- ``modules``: the version of each module of the job's ``modules``, ``null`` for a module that
  cannot be imported;
- ``parameters``: the leaves of step 2, each with ``name``, ``type`` and ``value``;
- ``model_points``: the entries of step 5, each with ``id``, ``period``, and ``values`` or
  ``failure``;
- ``error``: only after an error outside a group, such as a table without an input column or a
  core that cannot be imported: ``<kind>: <message>``, formed as in step 5. The script then
  ends with status 1, and the result lacks the members it had not yet reached.
"""
import csv
import importlib
import json
import math
import os
import platform
import sys
import traceback


class GroupFailure(Exception):
    """The core raised while it computed a group; the message says what raised."""


def module_versions(names):
    """The version of each module, ``None`` for one that cannot be imported."""
    versions = {}
    for name in names:
        try:
            versions[name] = str(importlib.import_module(name).__version__)
        except Exception:  # an import may fail in any way; the adapter reports it
            versions[name] = None
    return versions


MESSAGE_LIMIT = 500  # how many characters of the message of an exception a failure keeps


def one_line(error):
    """The kind of ``error`` and its whole message on one line, cut at ``MESSAGE_LIMIT``.

    The core ends a message that lists names with a line that holds a bracket alone, so no
    single line of a message says what failed.
    """
    message = " ".join(str(error).split())
    if len(message) > MESSAGE_LIMIT:
        message = message[:MESSAGE_LIMIT] + " ..."
    return type(error).__name__ + (": " + message if message else "")


# --- the parameters ----------------------------------------------------------------------


def key_text(key):
    return key.isoformat() if hasattr(key, "isoformat") else str(key)


def leaf_value(leaf):
    if leaf is None:
        return "null"
    if isinstance(leaf, (int, str)):  # a truth value is an int as well
        return leaf
    if isinstance(leaf, float):
        return leaf if math.isfinite(leaf) else str(leaf)
    if hasattr(leaf, "isoformat"):
        return leaf.isoformat()
    return str(leaf)


def leaves(node, path, found):
    if isinstance(node, dict) and node:
        for key, value in node.items():
            leaves(value, path + [key_text(key)], found)
    elif isinstance(node, (list, tuple)) and node:
        for position, value in enumerate(node):
            leaves(value, path + [str(position)], found)
    else:
        value = "{}" if isinstance(node, dict) else "[]" if isinstance(node, (list, tuple)) else leaf_value(node)
        found.append({"name": "/".join(path), "type": "scalar", "value": value})


def parameters(folder):
    """Every leaf of every YAML file directly in ``folder``, files in name order."""
    import yaml

    # Both loaders build the same values; the one of the C library is the faster one.
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    found = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith(".yaml"):
            with open(os.path.join(folder, name), encoding="utf-8") as stream:
                leaves(yaml.load(stream, Loader=loader), [name], found)
    return found


# --- the table ---------------------------------------------------------------------------


def whole(value, what):
    """``value`` as an integer; a table holds whole numbers for a person, a year and a month."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float) and math.isfinite(value) and value == int(value):
        return int(value)
    raise ValueError("the table holds the %s %r, which is no whole number" % (what, value))


def read_table(path, stage):
    """The input columns of the table and its rows by group, groups in the order of their dates.

    Only the input columns and the columns that name a row are read, by their position in the
    header. A name the header holds more than once names its first column, as it does when
    pandas reads the whole table.
    """
    import pandas

    with open(path, newline="", encoding="utf-8-sig") as stream:
        header = next(csv.reader(stream), [])
    wanted = [name for name, _ in stage["inputs"]]
    for name in (stage["person"], stage["year"], stage["month"]):
        if name is not None and name not in wanted:
            wanted.append(name)
    absent = [name for name in wanted if name not in header]
    if absent:
        raise ValueError("the table %s lacks the column %s" % (os.path.basename(path), absent[0]))
    table = pandas.read_csv(path, usecols=sorted(header.index(name) for name in wanted))
    keys = [stage["year"]] + ([stage["month"]] if stage["month"] is not None else [])
    labels = list(zip(*([whole(value, name) for value in table[name].tolist()] for name in keys)))
    groups = {}
    for position, label in enumerate(labels):
        groups.setdefault(label, []).append(position)
    return table, [(label, groups[label]) for label in sorted(groups)]


# --- one group ---------------------------------------------------------------------------


def group_sum(of, by):
    """A function of the core's kind: the sum of the column ``of`` per value of the column ``by``.

    The core finds the columns a function needs by the names of its arguments, so the function
    is defined with these two names.
    """
    if not (of.isidentifier() and by.isidentifier()):
        raise ValueError("a replaced function names the columns %r and %r" % (of, by))
    namespace = {}
    exec("def function({0}, {1}):\n    return {0}.groupby({1}).sum()".format(of, by), namespace)
    return namespace["function"]


def number(value):
    """``value`` as a finite float, or ``None`` and why it is none."""
    if isinstance(value, (str, bytes)):
        return None, "is no number: %r" % (value,)
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None, "is no number: %r" % (value,)
    if not math.isfinite(converted):
        return None, "is not a finite number: %s" % converted
    return converted, None


def compute_group(core, stage, frame, year, month):
    """One value per target and row of ``frame``, by export name. ``core`` holds the two functions
    of the core. Raises :class:`GroupFailure` when the core raises."""
    set_up_policy_environment, compute_taxes_and_transfers = core
    date = year if stage["date"] is None else stage["date"].format(year=year, month=month)
    for derived in stage["derived"]:
        frame[derived["name"]] = frame[derived["of"]].groupby(frame[derived["by"]]).transform("sum")
        if derived["times"] is not None:
            frame[derived["name"]] = frame[derived["name"]] * derived["times"]
    targets = stage["targets"]
    calls = [targets] if stage["calls"] == "all_targets" else [[target] for target in targets]
    values = {}
    for call in calls:
        what = call[0][0] if len(call) == 1 else "the %d quantities" % len(call)
        try:
            params, functions = set_up_policy_environment(date=date)
        except Exception as error:
            raise GroupFailure("the policy environment of %s raised %s" % (date, one_line(error))) from error
        try:
            for replaced in stage["replaced"]:
                functions[replaced["name"]] = group_sum(replaced["of"], replaced["by"])
            names = [name for _, name in call]
            arguments = {"data": frame.copy(), "params": params, "functions": functions,
                         "targets": names if stage["calls"] == "all_targets" else names[0]}
            if stage["overriding"]:
                arguments["columns_overriding_functions"] = list(stage["overriding"])
            result = compute_taxes_and_transfers(**arguments)
            for export, name in call:
                series = result[name]
                if not series.index.equals(frame.index):
                    if not series.index.is_unique or set(series.index) != set(frame.index):
                        raise ValueError("the core returns other rows for %s than it was given" % name)
                    series = series.reindex(frame.index)
                values[export] = series.tolist()
        except Exception as error:
            raise GroupFailure("%s raised %s" % (what, one_line(error))) from error
    return values


def compute(job):
    """One entry per row of the table, in its order."""
    stage = job["stage"]
    sys.path.insert(0, job["state"])
    from gettsim import compute_taxes_and_transfers, set_up_policy_environment

    core = (set_up_policy_environment, compute_taxes_and_transfers)
    table, groups = read_table(job["table"], stage)
    entries = [None] * len(table)
    for label, positions in groups:
        year, month = label[0], (label[1] if len(label) > 1 else None)
        rows = table.iloc[positions]
        frame = rows[[column for column, _ in stage["inputs"]]].copy()
        frame.columns = [name for _, name in stage["inputs"]]
        where = "The year %d" % year + (", month %d" % month if month is not None else "")
        try:
            values, failure = compute_group(core, stage, frame, year, month), None
        except GroupFailure as error:
            values, failure = None, "%s: %s" % (where, error)
        persons = [whole(value, "person") for value in rows[stage["person"]].tolist()]
        for offset, position in enumerate(positions):
            entry = {"id": "%s/%d/%d" % (stage["table"], persons[offset], year), "period": year}
            if failure is not None:
                entry["failure"] = failure
            else:
                converted = []
                for export, _ in stage["targets"]:
                    value, why = number(values[export][offset])
                    if why is not None:
                        entry["failure"] = "The value of %s %s" % (export, why)
                        break
                    converted.append(value)
                else:
                    entry["values"] = converted
            entries[position] = entry
    return entries


def main(arguments):
    with open(arguments[0], encoding="utf-8") as stream:
        job = json.load(stream)
    # The folder of this script is no place to import from; the state is, see compute.
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [entry for entry in sys.path if os.path.abspath(entry or os.curdir) != here]
    result, status = {"python": platform.python_version()}, 0
    try:
        result["modules"] = module_versions(job["modules"])
        result["parameters"] = parameters(os.path.join(job["state"], job["parameters"]))
        result["model_points"] = compute(job)
    except Exception as error:
        traceback.print_exc()
        result["error"], status = one_line(error), 1
    with open(job["result"], "w", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
