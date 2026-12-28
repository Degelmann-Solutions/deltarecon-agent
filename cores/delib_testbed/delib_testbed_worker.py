"""The worker of the delib-testbed adapter: computes model points of one product at one state.

    <interpreter of the pinned environment> delib_testbed_worker.py <job file>

The core is a set of modelx models. The adapter runs on another Python than the core, so it starts
this script in the pinned environment of the stretch and exchanges files with it. The script imports
the standard library, modelx, numpy, and every module of ``modules`` to report its version; it
imports nothing of the adapter and no tool of the state, so every state is run in the same way.

The job, a JSON file:

- ``model``: the folder of the model of the state. The tables it reads lie beside it, the model point
  table among them;
- ``points``: the ids of the model points to compute, whole numbers;
- ``quantities``: the columns of the statement to give, in this order;
- ``values``: whether the values are wanted, or only which points fail;
- ``results``: a folder that exists, for everything this script writes;
- ``processes``: how many processes compute;
- ``modules``: the modules whose versions are reported, by import name;
- ``adapter``: the process id of the caller. The script ends when that process is gone.

What it does:

1. It reads the model with modelx, exports it as plain Python with ``export_model``, and imports the
   export. The export computes the same formulas without the bookkeeping of modelx. Its ``path`` is set
   to the folder of the model, from which it reads its tables.
2. It deals the model points out to the processes in turn, before it starts them, so what a process
   computes follows from the job alone.
3. Per model point it reads ``Projection[<id>].result_cf()``, the monthly statement: one row per month of
   the clock of the core. Then it drops everything the model kept for the point. The recursion limit is
   ``RECURSION_LIMIT`` and the stack is large enough for it.
4. A model point fails when the core raises, when the statement lacks a quantity or has no month, when
   its months do not follow each other, and when a value is no finite number. The message of an
   exception stands on one line, ``<kind>: <message>``, cut after ``MESSAGE_LIMIT`` characters.

Checks the model holds about its own results are not evaluated: a value is what the core computes.

What it writes:

- ``answer.json``: ``python`` and ``modules``, the versions; and ``error``, when the model cannot be read,
  exported or imported, or a process ended before its share was done. The status is then 1;
- ``<k>.json``, for the process ``k``: a pair per model point of its share, the id and the number of its
  months, or the id and the message of its failure;
- ``<k>.values``: the values of these points one after the other, by month and quantity, as 64-bit
  floating point numbers of the machine.
"""
import importlib
import json
import multiprocessing
import os
import platform
import sys
import threading
import time
import traceback
from pathlib import Path

MESSAGE_LIMIT = 500       # how many characters of the message of an exception a failure keeps
RECURSION_LIMIT = 10_000  # the cells call each other month by month; a circle ends here
STACK = 256 << 20         # bytes of stack for that many calls
PACKAGE = "exported_state"


def module_versions(names):
    """The version of each module, ``None`` for one that cannot be imported."""
    versions = {}
    for name in names:
        try:
            versions[name] = str(importlib.import_module(name).__version__)
        except Exception:  # an import may fail in any way; the adapter reports it
            versions[name] = None
    return versions


def one_line(error):
    """The kind of ``error`` and its message on one line, cut at ``MESSAGE_LIMIT``."""
    message = " ".join(str(error).split())
    if len(message) > MESSAGE_LIMIT:
        message = message[:MESSAGE_LIMIT] + " ..."
    return type(error).__name__ + (": " + message if message else "")


def end_without(parent):
    """End this process at once when ``parent`` is no longer the one that started it."""
    def watch():
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()


def load(folder, results):
    """The model in ``folder``, exported and imported."""
    import modelx

    model = modelx.read_model(folder)
    modelx.export_model(model, results / PACKAGE)
    model.close()
    sys.path.insert(0, str(results))
    exported = importlib.import_module(PACKAGE).mx_model
    exported.path = folder
    return exported


def statement(projection, quantities):
    """The values of the statement of one model point by month and quantity. Raises ``ValueError`` when it
    is not one the adapter can give."""
    import numpy

    frame = projection.result_cf()
    for name in quantities:
        if list(frame.columns).count(name) != 1:
            raise ValueError("the statement of the core has %s column %s"
                             % ("no" if name not in frame.columns else "more than one", name))
    months = frame.index.tolist()
    if not months:
        raise ValueError("the statement of the core has no month")
    if months != list(range(months[0], months[0] + len(months))):
        raise ValueError("the months of the statement of the core do not follow each other")
    values = numpy.ascontiguousarray(frame[quantities].to_numpy(dtype="float64"))
    broken = numpy.argwhere(~numpy.isfinite(values))
    if len(broken):
        month, position = broken[0].tolist()
        raise ValueError("the value of %s in month %d is not a finite number: %s"
                         % (quantities[position], month, values[month, position]))
    return values


def release(projection):
    """Empty what an exported point keeps. It refers to itself, so its values would otherwise stay in memory
    until Python looks for circles."""
    for kind in type(projection).__mro__:
        for name in getattr(kind, "__slots__", ()):
            if name.startswith("_v_"):
                setattr(projection, name, None)


def compute(model, job, number, points):
    """The share ``points`` of the process ``number``."""
    results, entries = Path(job["results"]), []
    with open(results / ("%d.values" % number), "wb") as stream:
        for point in points:
            projection = None
            try:
                projection = model.Projection[point]
                values = statement(projection, job["quantities"])
            except MemoryError:
                raise  # says nothing about the point
            except Exception as error:
                entries.append((point, one_line(error)))
            else:
                entries.append((point, len(values)))
                if job["values"]:
                    stream.write(values.tobytes())
            if projection is not None:
                release(projection)
                del model.Projection[point]
    # Written last: a share without this file is not done.
    (results / ("%d.json" % number)).write_text(json.dumps(entries), "utf-8")


def process(parent, *arguments):
    """The body of a process: :func:`compute` in a thread, because only a new thread can have a larger stack."""
    end_without(parent)
    sys.setrecursionlimit(RECURSION_LIMIT)
    threading.stack_size(STACK)
    thread = threading.Thread(target=compute, args=arguments)
    thread.start()
    thread.join()


def run(job):
    """Compute the points of the job. Raises when the state cannot be computed at all."""
    model = load(Path(job["model"]), Path(job["results"]))
    shares = [job["points"][k::job["processes"]] for k in range(job["processes"])]
    context = multiprocessing.get_context("fork")  # the processes take over the model that is loaded
    running = [context.Process(target=process, args=(os.getpid(), model, job, number, share))
               for number, share in enumerate(shares) if share]
    for each in running:
        each.start()
    end_without(job["adapter"])  # a thread; started after the processes, which would not take it over
    for each in running:
        each.join()
    lost = [number for number in range(len(running)) if not (Path(job["results"]) / ("%d.json" % number)).is_file()]
    if lost:
        raise RuntimeError("%d of %d processes ended before their share of the model points was done, the first with "
                           "the status %s" % (len(lost), len(running), running[lost[0]].exitcode))


def main(arguments):
    job = json.loads(Path(arguments[0]).read_text("utf-8"))
    # The folder of this script is no place to import from.
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [entry for entry in sys.path if os.path.abspath(entry or os.curdir) != here]
    answer, status = {"python": platform.python_version(), "modules": module_versions(job["modules"])}, 0
    try:
        run(job)
    except Exception as error:
        traceback.print_exc()
        answer["error"], status = one_line(error), 1
    (Path(job["results"]) / "answer.json").write_text(json.dumps(answer), "utf-8")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
