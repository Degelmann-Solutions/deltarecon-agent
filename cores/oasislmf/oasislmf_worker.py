"""The worker of the OasisLMF adapter: the script that computes test folders with one state of the core.

    <interpreter of the pinned environment> -s oasislmf_worker.py JOB

``oasislmf_adapter`` starts it with a fixed list of variables, twice per run: once without a call,
to see that the state can be loaded, and once with the calls a selection needs. It runs on Python
3.8 and imports the standard library, the core, and the modules whose versions it reports.

``JOB`` is a JSON file. ``state`` is the folder that holds the package of the state, ``modules`` the
modules to report, ``loaded`` the file for the answer to this: the version of Python and of each
module, and ``error`` when the core cannot be imported. ``calls`` lists the calls, each with
``input`` (a folder with the input files of one test folder), ``factor`` (the loss factor) and
``result`` (the file for its result). ``programs`` is the folder of the compiled programs,
``wrappers`` the empty folder ``PATH`` names, ``scratch`` a folder for the work of the calls. ``processes`` is
the number of calls at a time, ``alone`` says that the first call runs alone, ``time_limit`` and
``grace`` are seconds, and ``names`` lists folders with the text that stands for each in a message.
``adapter`` is the process id of the adapter: a worker with another parent has lost it, and ends.

A call
------
The worker imports the core once and then forks a process per call, which computes one whole test
folder at one loss factor with ``OasisManager().run_exposure``. Each call has a session of its own
(``setsid``) and a folder of its own, its current folder, with a copy of the input files alone and a
folder for temporary files. The core writes some files under fixed names into its current folder,
so two calls never share one. The folder is deleted when the call has ended.

A result holds ``rows``, the output table of the core as text, or ``failure``, one line that says why
there is none. It is written as soon as the call has ended, so the calls that have ended keep their
results whatever happens to the worker.

The programs
------------
The core starts its programs through ``/bin/sh``, in pipes and one by one, and learns the status of
the last program of a pipe alone. So ``PATH`` holds wrappers and nothing else: one for each compiled
program, one for ``fmpy``, which starts the financial module of the state (``oasislmf_fmpy``), and one
for ``tee`` (``oasislmf_tee``). A wrapper is a shell script that uses only what the shell has built in.
It records the start of its program and the status it ends with, and keeps its error stream in a
file. A start that cannot be recorded is refused with the status 125.

When a call has failed
----------------------
1. A program ended with a status other than 0, or a compiled program wrote to its error stream: the
   converters and ``gultobin`` report a line they cannot read there and end with 0. What ``fmpy`` and
   ``tee`` write counts only with a status, because a warning of a library is no failure. The first
   such program in pipe order is named. One that ended by SIGPIPE only followed another program and
   is named when no other failed.
2. The call passed its time limit, or was ended for a failure of the first kind: the compiled
   programs hold their own output open, so ``gultobin`` waits for ever when ``fmpy`` is gone. A call is
   ended ``grace`` seconds after such a failure is recorded.
3. The process of the call ended without an answer, or a program has no recorded end.
4. The core raised, or a table is incomplete although every status is 0, as on a full disk: a file a
   converter wrote does not hold one record per row; a loss table does not hold every row of the
   stream ``tee`` copied on its way there; an output id of ``fm_xref.csv`` has no row in the loss table
   of its step. The core drops losses of zero and joins from the left, so each of these would show as
   a loss of zero.

The text is the same in every run: folders are replaced by the names of the job, addresses of
objects by ``0x...``, and only then is the text cut.
"""
import array
import csv
import glob
import importlib
import json
import os
import platform
import re
import shlex
import shutil
import signal
import sys
import tempfile
import time

RECORDS = "OASISLMF_ADAPTER_RECORDS"  # the variable that names the folder the wrappers of a call write to
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
OWN = ("fmpy", "tee")                 # the programs that run on Python: their text counts only with a status
STOPS = (signal.SIGINT, signal.SIGTERM)  # what tells the worker to end
FOLLOWED = 128 + signal.SIGPIPE       # the status the shell gives a program ended by a broken pipe
PAUSE = 0.02                          # seconds between two looks at the running calls
LONGEST = 500                         # characters of a failure
WRAPPER = """\
#!/bin/sh
# One program of a call of the core: record its start, run it, record the status it ends with.
# It runs in a subshell: what some shells say of a program that a signal ended is no text of the program.
records="${variable}"
printf 'start %s %s %s\\n' "$PPID" "$$" {name} >> "$records/programs" || exit 125
(exec {command} "$@" 2> "$records/$$")
status=$?
printf 'end %s %s\\n' "$$" "$status" >> "$records/programs"
exit "$status"
"""
# The bytes of one record of each file the converters write, by its name, and the table it is made from.
CONVERTED = {"items": (20, "items"), "coverages": (4, "coverages"), "fm_policytc": (16, "fm_policytc"),
             "fm_profile": (40, "fm_profile"), "fm_profile_step": (72, "fm_profile"),
             "fm_programme": (12, "fm_programme"), "fm_xref": (12, "fm_xref")}


def main(path):
    with open(path, encoding="utf-8") as stream:
        job = json.load(stream)
    names = sorted(job["names"], key=lambda pair: len(pair[0]), reverse=True)
    loaded, manager = {"python": platform.python_version(), "modules": {}}, None
    try:
        for name in job["modules"]:
            loaded["modules"][name] = version(name)
        manager = load(job["state"])
    except (Exception, SystemExit) as error:
        loaded["error"] = plain(described(error), names)
    write(job["loaded"], loaded)
    if manager is not None and job["calls"]:
        write_wrappers(job)
        supervise(manager, job, names)


# --- loading the core --------------------------------------------------------------------------


def version(name):
    try:
        return importlib.import_module(name).__version__
    except ImportError:
        return None


def in_order(listing):
    """``listing`` with its answer sorted."""
    return lambda *arguments, **options: sorted(listing(*arguments, **options))


def load(state):
    """The class of the core that runs a call, imported from the package in the folder ``state``."""
    # In which order a file system names the entries of a folder is no input of the core.
    os.listdir, glob.glob = in_order(os.listdir), in_order(glob.glob)
    sys.path[0] = state  # in place of the folder of this script
    module = importlib.import_module("oasislmf.manager")
    folder = os.path.realpath(state)
    if not os.path.realpath(module.__file__).startswith(folder + os.sep):
        raise ImportError("oasislmf is imported from %s, not from the state" % module.__file__)
    return module.OasisManager


# --- the wrappers ------------------------------------------------------------------------------


def write_wrappers(job):
    """One wrapper per program, under its name, in the folder ``PATH`` names."""
    python = shlex.quote(sys.executable)
    commands = {name: shlex.quote(os.path.join(job["programs"], name)) for name in os.listdir(job["programs"])}
    commands["fmpy"] = "%s -s %s %s" % (python, shlex.quote(os.path.join(SCRIPTS, "oasislmf_fmpy.py")),
                                        shlex.quote(job["state"]))
    commands["tee"] = "%s -I -S %s" % (python, shlex.quote(os.path.join(SCRIPTS, "oasislmf_tee.py")))
    for name, command in commands.items():
        path = os.path.join(job["wrappers"], name)
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(WRAPPER.format(variable=RECORDS, name=shlex.quote(name), command=command))
        os.chmod(path, 0o755)


# --- the process of a call ---------------------------------------------------------------------


def compute(manager, call, folder):
    """Compute one call, in its process and its folder, and write its answer there."""
    null = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1, 2):
        os.dup2(null, stream)
    os.environ[RECORDS] = os.path.join(folder, "records")
    os.environ["TMPDIR"] = os.path.join(folder, "tmp")
    tempfile.tempdir = None  # read the variable again
    os.chdir(folder)
    inputs, run, output = (os.path.join(folder, name) for name in ("input", "run", "loc.csv"))
    try:
        shutil.copytree(call["input"], inputs)
        manager().run_exposure(src_dir=inputs, run_dir=run, output_file=output, output_level="loc",
                               loss_factor=[float(call["factor"])], fmpy_sort_output=True, print_summary=False)
        reason = incomplete(folder, run)
        if reason is None:
            with open(output, encoding="utf-8", newline="") as stream:
                answer = {"rows": list(csv.reader(stream))}
        else:
            answer = {"failure": reason}
    except BaseException as error:
        answer = {"failure": described(error)}
    write(os.path.join(folder, "answer.json"), answer)


def incomplete(folder, run):
    """What shows that a file or a table of a finished call lost a part, or None."""
    output = os.path.join(run, "output")
    for parent, _, files in sorted(os.walk(output)):
        for file in sorted(files):
            name, kind = os.path.splitext(file)
            if kind == ".bin" and name in CONVERTED:
                size, source = CONVERTED[name]
                table = os.path.join(run, os.path.relpath(parent, output), source + ".csv")
                held, wanted = os.path.getsize(os.path.join(parent, file)), rows(table)
                if held != size * wanted:
                    return "%s holds %d bytes, not %d for each of the %d rows of %s.csv" % (
                        os.path.relpath(os.path.join(parent, file), run), held, size, wanted, source)
    steps = [("", "raw_ils.csv", "ils.bin")]  # then one per reinsurance step
    numbers = sorted(int(name[3:]) for name in os.listdir(run) if re.fullmatch(r"RI_[0-9]+", name))
    steps.extend(("RI_%d" % number, "ri%d.csv" % number, "ri%d.bin" % number) for number in numbers)
    for step, table, stream in steps:
        path = os.path.join(output, table)
        held, sent = rows(path), losses(os.path.join(folder, stream))
        if held != sent:
            return "the loss table %s holds %d of the %d rows of its stream" % (table, held, sent)
        wanted = column(os.path.join(run, step, "fm_xref.csv"), "output")
        lost = sorted(wanted - column(path, "output_id"))
        if lost:
            return "the loss table %s has no row for %d of the %d output ids of its step, the first is %d" % (
                table, len(lost), len(wanted), lost[0])
    return None


def rows(path):
    """The number of whole lines of a table below its header."""
    with open(path, "rb") as stream:
        return max(stream.read().count(b"\n") - 1, 0)


def losses(path):
    """The number of losses in a stream of the financial module, one row of the loss table each. A
    stream is a header of two numbers and then pairs of numbers: event and output id, a sample and
    its loss for every loss, and two zeros to end the output id."""
    with open(path, "rb") as stream:
        numbers = array.array("i", stream.read())
    first = numbers[2::2]
    return len(first) - 2 * first.count(0)


def column(path, name):
    """The different numbers in the column ``name`` of a table of the core."""
    with open(path, encoding="utf-8", newline="") as stream:
        return {int(float(row[name])) for row in csv.DictReader(stream)}


# --- the calls ---------------------------------------------------------------------------------


def supervise(manager, job, names):
    """Run the calls of the job, ``processes`` at a time, and write the result of each when it has
    ended. The worker ends early on a signal of ``STOPS``, and when the adapter is gone, whatever ended
    it. However this function ends, no process of a call is left. A worker that another signal ends
    cannot see to that: its calls then run on, and nobody reads what they give."""
    waiting, running, stopped = list(enumerate(job["calls"])), {}, []
    alone = job["alone"]
    for number in STOPS:  # the loop looks at it, so a process that is started is always in ``running``
        signal.signal(number, lambda *_: stopped.append(True))
    try:
        while waiting or running:
            # Before the first call as well: the adapter may have gone while the core was imported.
            if stopped or os.getppid() != job["adapter"]:
                sys.exit("the adapter has ended the worker or is gone")
            while waiting and len(running) < (1 if alone else job["processes"]):
                number, call = waiting.pop(0)
                folder = os.path.join(job["scratch"], str(number))
                try:
                    process = begin(manager, call, folder)
                except OSError as error:
                    finish(call, folder, {"failure": "the call cannot be started: " + described(error)}, names)
                else:
                    running[process] = {"call": call, "folder": folder, "limit": time.monotonic() + job["time_limit"],
                                        "failed": False, "recorded": 0}
            time.sleep(PAUSE)
            now = time.monotonic()
            for process, state in list(running.items()):
                # The process is not reaped here, so its number stays taken until its session has ended.
                ended = os.waitid(os.P_PID, process, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                if ended is None and not state["failed"] and new_records(state):
                    if failure(programs(state["folder"], process)) is not None:
                        state["failed"], state["limit"] = True, min(state["limit"], now + job["grace"])
                if ended is None and now < state["limit"]:
                    continue
                end(process)
                del running[process]
                result = judged(state["folder"], process, ended, job["time_limit"])
                finish(state["call"], state["folder"], result, names)
                alone = False
    finally:
        for process in running:
            end(process)


def begin(manager, call, folder):
    """Start the process of a call and give its number."""
    for name in ("records", "tmp"):
        os.makedirs(os.path.join(folder, name))
    process = os.fork()
    if process:
        return process
    status = 1
    try:
        os.setsid()
        for number in STOPS:
            signal.signal(number, signal.SIG_DFL)
        compute(manager, call, folder)
        status = 0
    finally:
        os._exit(status)  # nothing of the worker runs in this process


def end(process):
    """End every process of a call and reap the first. A call that has not yet made its session is
    a process of this one's session, without any of its own."""
    for kill in (os.killpg, os.kill):
        try:
            kill(process, signal.SIGKILL)
        except ProcessLookupError:
            pass
    os.waitpid(process, 0)


def finish(call, folder, result, names):
    """Write the result of a call and delete its folder."""
    names = sorted([(folder, "<call>"), *names], key=lambda pair: len(pair[0]), reverse=True)
    if "failure" in result:
        result = {"failure": plain(result["failure"], names)}
    try:
        write(call["result"], result)
    except OSError as error:  # the adapter finds no result, and this says why
        print("the result of a call cannot be written: %s" % error, file=sys.stderr)
    shutil.rmtree(folder, ignore_errors=True)


def judged(folder, process, ended, time_limit):
    """The result of a call whose session has ended. ``ended`` is how its process ended by itself,
    None when it was stopped. See "When a call has failed"."""
    started = programs(folder, process)
    failed = failure(started)
    if failed is not None:
        return {"failure": failed}
    if ended is None:
        return {"failure": "the call passed its time limit of %d seconds" % time_limit}
    try:
        with open(os.path.join(folder, "answer.json"), encoding="utf-8") as stream:
            answer = json.load(stream)
    except (OSError, ValueError):
        status = ended.si_status if ended.si_code == os.CLD_EXITED else 128 + ended.si_status
        return {"failure": "the process of the call %s and gave no answer" % ending(status)}
    for program in started:
        if program["status"] is None:
            return {"failure": "%s has no recorded end" % program["name"]}
    return answer


# --- what the wrappers recorded ----------------------------------------------------------------


def new_records(state):
    """Whether the programs of a call have recorded something since the last look."""
    try:
        size = os.path.getsize(os.path.join(state["folder"], "records", "programs"))
    except FileNotFoundError:
        size = 0
    before, state["recorded"] = state["recorded"], size
    return size != before


def programs(folder, process):
    """The programs a call has started, in pipe order. ``process`` is the process of the call.

    The programs of one pipe are the children of one shell, which starts them from left to right.
    Some shells start a single program in their own place; it is then a child of the call itself.
    The commands of a call run one after the other, so they stand in the order of their first
    record. A record that is no whole line, as a full disk leaves one, stands for a program without
    a recorded end."""
    records = os.path.join(folder, "records")
    try:
        with open(os.path.join(records, "programs"), encoding="utf-8", errors="replace") as stream:
            entries = stream.read().split("\n")[:-1]
    except FileNotFoundError:
        return []
    commands, last = {}, {}
    for position, entry in enumerate(entries):
        start = re.fullmatch(r"start ([0-9]+) ([0-9]+) (\S+)", entry)
        stop = re.fullmatch(r"end ([0-9]+) ([0-9]+)", entry)
        if stop and stop.group(1) in last:
            last[stop.group(1)]["status"] = int(stop.group(2))
            continue
        program, command = {"name": "a program", "status": None, "order": (False, 0)}, ("alone", position)
        if start:
            shell, own = int(start.group(1)), int(start.group(2))
            # A number below that of the shell is a later one: the system has begun again with small numbers.
            program.update(name=start.group(3), order=(own < shell, own), text=os.path.join(records, start.group(2)))
            command = command if shell == process else shell
            last[start.group(2)] = program
        commands.setdefault(command, []).append(program)
    return [program for command in commands.values() for program in sorted(command, key=lambda p: p["order"])]


def failure(started):
    """What the first program that failed by itself says, in pipe order, or None."""
    followed = None
    for program in started:
        name, status = program["name"], program["status"]
        if status is None:
            continue
        if status == FOLLOWED:
            followed = followed or "%s %s" % (name, ending(status))
            continue
        text = said(program["text"])
        if name in OWN:  # the last line of a traceback names the exception; without one the text is a warning
            text = text[-1:] if 0 < status < 128 else []
        if status or text:
            return ": ".join(["%s %s" % (name, ending(status)), *([" ".join(text)] if text else [])])
    return followed


def said(path):
    """The lines of an error stream. There is no file when it could not be made; the program did not
    run then, and its status says so."""
    try:
        with open(path, encoding="utf-8", errors="replace") as stream:
            return [" ".join(line.split()) for line in stream if line.strip()]
    except FileNotFoundError:
        return []


def ending(status):
    """How a process ended, from the status the shell gives for it."""
    try:
        return "was ended by the signal %s" % signal.Signals(status - 128).name
    except ValueError:
        return "ended with the status %d" % status


# --- texts and files ---------------------------------------------------------------------------


def described(error):
    text = " ".join(str(error).split())
    return "%s: %s" % (type(error).__name__, text) if text else type(error).__name__


def plain(text, names):
    """``text`` without what differs from run to run, cut to the length of a failure."""
    for folder, name in names:
        text = text.replace(folder, name)
    text = re.sub(r"\b0x[0-9a-fA-F]{6,}", "0x...", text).encode("utf-8", "replace").decode("utf-8")
    return text if len(text) <= LONGEST else text[:LONGEST - 3] + "..."


def write(path, content):
    """Write a JSON file that is there as a whole or not at all."""
    with open(path + ".part", "w", encoding="utf-8") as stream:
        json.dump(content, stream)
    os.replace(path + ".part", path)


if __name__ == "__main__":
    main(sys.argv[1])
