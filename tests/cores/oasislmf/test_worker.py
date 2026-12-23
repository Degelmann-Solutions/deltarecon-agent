"""The worker of the OasisLMF adapter and the programs of a call, on the stand-in core of ``conftest.py``.

The tests hand input files and a package to ``oasislmf_adapter.Worker``, which starts
``oasislmf_worker.py`` as a run does, without Git and without DeltaRecon. The behaviours, each with
the tests that hold it:

- a call computes a whole test folder: ``test_a_call_computes_a_whole_folder``; the number of calls
  at a time changes nothing: ``test_the_number_of_calls_at_a_time_changes_no_result``
- why a call failed, in one text that names no folder of a run:
  ``test_a_failed_call_says_why``, ``test_a_text_is_cut``, ``test_a_text_says_nothing_of_the_run``;
  what is no failure: ``test_a_call_that_only_talks_has_not_failed``
- a table cut short is no loss of zero: the last entries of ``FAILURES``, and
  ``test_without_the_checks_a_lost_row_would_be_a_loss_of_zero``
- a program that waits for one that is gone: ``test_a_program_that_waits_for_ever_is_ended_soon``
- the time limit: ``test_a_call_that_hangs_passes_its_time_limit``,
  ``test_a_core_that_does_not_load_passes_the_time_limit``
- no process is left: ``test_nothing_of_a_call_is_left_when_it_has_ended``,
  ``test_nothing_of_a_call_is_left_when_the_run_is_interrupted``,
  ``test_the_worker_ends_when_the_adapter_is_gone``, ``test_no_call_begins_when_the_adapter_is_gone_before_it``
- a worker that dies or does not start: ``test_the_calls_that_have_ended_keep_their_results``,
  ``test_what_the_worker_said_last_is_told``, ``test_a_worker_that_cannot_be_started_fails_every_call``; a call
  that does not start: ``test_a_call_that_cannot_be_started_fails``
- the surroundings of a call: ``test_the_core_sees_a_fixed_list_of_variables``,
  ``test_the_entries_of_a_folder_are_named_in_order``, ``test_another_installed_core_is_refused``
- the first call: ``test_the_first_call_runs_alone_while_no_function_is_stored``; the others:
  ``test_the_calls_after_the_first_run_at_the_same_time``
- what the wrappers recorded: ``test_the_program_that_failed_by_itself_is_named``,
  ``test_a_record_that_is_cut_short_is_a_program_without_an_end``
- ``tee``: ``test_tee_copies_to_every_target``, ``test_tee_reports_a_full_disk``,
  ``test_tee_reports_a_disk_that_fills_up_in_the_middle_of_a_write``, ``test_tee_ends_with_the_program_behind_it``
- ``fmpy``: ``test_fmpy_runs_the_module_of_the_state``, ``test_one_process_at_a_time_stores_a_function``
- the Python of the worker: ``test_the_scripts_of_the_worker_are_written_for_python_3_8``
"""
from __future__ import annotations

import ast
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import oasislmf_adapter
import oasislmf_fmpy
import oasislmf_worker

SCRIPTS = Path(oasislmf_adapter.__file__).resolve().parent
TEE = SCRIPTS / "oasislmf_tee.py"
DIRECT_FOLDER, REINSURED_FOLDER = "issues/710", "issues/721"

# Why a call fails, by the instruction in its location table.
FAILURES = {
    # the core raises or its process ends
    "core: raises": "ValueError: no rule in <call>/run for <oasislmf.manager.OasisManager object at 0x...>",
    "core: exits": "the process of the call ended with the status 3 and gave no answer",
    "core: is killed": "the process of the call was ended by the signal SIGKILL and gave no answer",
    # a program ends with a status or by a signal, first, in the middle and last in the pipe
    "itemtobin: fails": "itemtobin ended with the status 1: cannot read the input",
    "gultobin: fails": "gultobin ended with the status 1: cannot read the input",
    "gultobin: crashes": "gultobin was ended by the signal SIGSEGV",
    "fmpy: raises": "fmpy ended with the status 1: ValueError: no profile in <call>/run",
    "core: blocks the stream": "tee ended with the status 1: IsADirectoryError: [Errno 21] Is a directory: 'ils.bin'",
    "fmtocsv: fails": "fmtocsv ended with the status 1: cannot read the input",
    "fmtocsv: crashes": "fmtocsv was ended by the signal SIGSEGV",
    # a program whose start or end is not recorded
    "core: removes the records": "CalledProcessError: Command 'itemtobin < <call>/run/items.csv > "
                                 "<call>/run/output/items.bin' returned non-zero exit status 125.",
    "fmpy: ends its shell": "fmpy has no recorded end",
    # every status is 0, and a file or a table is cut short
    "itemtobin: reports a line": "itemtobin ended with the status 0: Invalid data in line 2: 1,x",
    "itemtobin: loses a record": "output/items.bin holds 60 bytes, not 20 for each of the 4 rows of items.csv",
    "fmxreftobin: loses a record": "output/fm_xref.bin holds 36 bytes, not 12 for each of the 4 rows of fm_xref.csv",
    "fmtocsv: loses a row": "the loss table raw_ils.csv holds 3 of the 4 rows of its stream",
    "fmpy: loses an id in run": "the loss table raw_ils.csv has no row for 1 of the 4 output ids of its step, the "
                                "first is 4",
    "fmpy: loses an id in RI_1": "the loss table ri1.csv has no row for 1 of the 4 output ids of its step, the first "
                                 "is 4",
    "fmpy: loses an id in RI_2": "the loss table ri2.csv has no row for 1 of the 4 output ids of its step, the first "
                                 "is 4",
}
TALKS = ("core: talks", "fmpy: warns", "core: leaves a process")  # no failure


def told(standin, word: str) -> dict[str, bytes]:
    """The input files of a test folder with reinsurance whose first location holds the instruction ``word``."""
    spec = standin.spec("r0", words=((REINSURED_FOLDER, word),))
    return standin.inputs(spec, [REINSURED_FOLDER])[REINSURED_FOLDER]


def started(standin, scratch: Path, inputs: dict, processes: int = 4, package: Path | None = None):
    """A worker for the package of the first state, or the one in ``package``, on ``inputs``, with the
    environment the variable names, else that of the stand-in."""
    environment = oasislmf_adapter.CORE.environment(standin.environment)
    return oasislmf_adapter.Worker(environment, package or standin.package(scratch / "state"), inputs, scratch, processes)


def computed(standin, scratch: Path, words, processes: int = 4) -> dict[str, dict]:
    """The result of one call per instruction of ``words``, each on a folder of its own."""
    worker = started(standin, scratch, {word: told(standin, word) for word in words}, processes)
    return {word: result for (word, _), result in worker.compute([(word, "1.0") for word in words]).items()}


def adapter_apart(standin, scratch: Path, word: str, package: Path | None = None) -> int:
    """The number of a process that computes one call as the adapter does. It is the first of a group of its own,
    as the shell makes one for a command, and a signal of the terminal goes to every process of that group."""
    worker = started(standin, scratch, {word: told(standin, word)}, package=package)
    process = os.fork()
    if process:
        return process
    try:
        os.setpgid(0, 0)
        os.chdir(scratch)  # SIGQUIT can leave an image of the process there
        for number in (signal.SIGHUP, signal.SIGQUIT):
            signal.signal(number, signal.SIG_DFL)  # the tests may run where it is ignored, as under nohup
        worker.compute([(word, "1.0")])
    finally:
        os._exit(1)  # nothing of the tests runs in this process


def alive(process: int) -> bool:
    try:
        return Path(f"/proc/{process}/stat").read_text("utf-8").rpartition(") ")[2][0] != "Z"
    except FileNotFoundError:
        return False


def gone(processes: list[int], seconds: float = 20) -> bool:
    """Whether every process of ``processes`` ends within ``seconds``."""
    limit = time.monotonic() + seconds
    while any(alive(process) for process in processes) and time.monotonic() < limit:
        time.sleep(0.02)
    return not any(alive(process) for process in processes)


@pytest.fixture(scope="module")
def answers(standin_history, tmp_path_factory) -> SimpleNamespace:
    """The result of every instruction, all computed by one start of the worker. A call that has a failed
    program is ended after one second."""
    scratch = tmp_path_factory.mktemp("answers")
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, raising=False)
        patch.setattr(oasislmf_adapter, "GRACE", 1)
        results = computed(standin_history, scratch, [*FAILURES, *TALKS, "core: a long text", "", "core: listing"], 8)
    return SimpleNamespace(results=results, scratch=scratch)


# --- a call that succeeds --------------------------------------------------------------------


def test_a_call_computes_a_whole_folder(standin, scratch):
    """The rows are the output of the core as text, with the losses of the stand-in at each factor."""
    inputs = standin.inputs("r0", [DIRECT_FOLDER, REINSURED_FOLDER])
    results = started(standin, scratch, inputs).compute(
        [(DIRECT_FOLDER, "1.0"), (REINSURED_FOLDER, "0.1"), (DIRECT_FOLDER, "0.5")])
    assert list(results) == [(DIRECT_FOLDER, "1.0"), (REINSURED_FOLDER, "0.1"), (DIRECT_FOLDER, "0.5")]
    header, *rows = results[DIRECT_FOLDER, "1.0"]["rows"]
    assert header == ["portnumber", "accnumber", "locnumber", "loss_gul", "loss_il"]
    expected = standin.expected("oasislmf_issues_direct", "r0")
    assert {"/".join((DIRECT_FOLDER, *row[:3], "1.0")): [float(text) for text in row[3:]] for row in rows} == {
        point: values for point, values in expected.items() if point.endswith("/1.0")}
    header, *rows = results[REINSURED_FOLDER, "0.1"]["rows"]
    assert header[3:] == ["loss_gul", "loss_il", "loss_ri"]
    expected = standin.expected("oasislmf_issues", "r0")
    assert {"/".join((REINSURED_FOLDER, *row[:3], "0.1")): [float(text) for text in row[3:]] for row in rows} == {
        point: values for point, values in expected.items()
        if point.startswith(f"{REINSURED_FOLDER}/") and point.endswith("/0.1")}
    # Half the loss at half the factor. The policy of this location pays nothing: a loss of zero is a result.
    assert results[DIRECT_FOLDER, "0.5"]["rows"][3] == ["2", "A1", "10", "4000.0", "0.0"]


def test_the_number_of_calls_at_a_time_changes_no_result(standin, tmp_path):
    folders = [DIRECT_FOLDER, REINSURED_FOLDER, "issues/724"]
    calls = [(folder, factor) for folder in folders for factor in ("1.0", "0.1")]
    results = []
    for processes in (1, 6):
        scratch = tmp_path / str(processes)
        results.append(started(standin, scratch, standin.inputs("r0", folders), processes).compute(calls))
    assert results[0] == results[1] and all("rows" in result for result in results[0].values())


# --- a call that fails -----------------------------------------------------------------------


@pytest.mark.parametrize("word", FAILURES)
def test_a_failed_call_says_why(answers, word):
    """The first program that failed by itself, else what the core raised or which table is incomplete.
    The folders of the run and the addresses of objects are replaced."""
    assert answers.results[word] == {"failure": FAILURES[word]}


@pytest.mark.parametrize("word", TALKS)
def test_a_call_that_only_talks_has_not_failed(answers, word):
    """What the core prints, a warning of ``fmpy`` that ends with 0, and a process that is left are no
    failure; the losses are those of a call without an instruction."""
    assert answers.results[word] == answers.results[""] and "rows" in answers.results[""]


def test_a_text_is_cut(answers):
    failure = answers.results["core: a long text"]["failure"]
    assert len(failure) == oasislmf_worker.LONGEST == 500
    assert failure == ("ValueError: " + "long " * 200)[:497] + "..."


def test_a_text_says_nothing_of_the_run():
    """The longest folder is replaced first, and before the text is cut; a text that is no Unicode can be
    written."""
    names = sorted([("/tmp/a", "<scratch>"), ("/tmp/a/calls/1", "<call>")], key=lambda pair: -len(pair[0]))
    assert oasislmf_worker.plain("in /tmp/a/calls/1/run and /tmp/a/job at 0x7f3a5c0d1e80, not 0x1f", names) == \
        "in <call>/run and <scratch>/job at 0x..., not 0x1f"
    text = "x" * 480 + "/tmp/a/calls/1" * 3
    assert oasislmf_worker.plain(text, names) == ("x" * 480 + "<call>" * 3)[:500]
    assert oasislmf_worker.plain("a\udcffb", names) == "a?b"


def test_without_the_checks_a_lost_row_would_be_a_loss_of_zero(standin, scratch, tmp_path, monkeypatch):
    """Why the worker looks for lost rows: a copy of it without the check gives the last location a loss
    of zero, without a word, where a table or a stream lost its last row."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for script in SCRIPTS.glob("oasislmf_*.py"):
        shutil.copy(script, scripts)
    copy, check = scripts / oasislmf_adapter.WORKER.name, "reason = incomplete(folder, run)"
    text = copy.read_text("utf-8")
    assert text.count(check) == 1
    copy.write_text(text.replace(check, "reason = None"), "utf-8")
    monkeypatch.setattr(oasislmf_adapter, "WORKER", copy)
    results = computed(standin, scratch, ["", "fmtocsv: loses a row", "fmpy: loses an id in run"])
    whole, *cut = (result["rows"][-1] for result in results.values())
    assert whole[:3] == ["1", "A2", "10"] and float(whole[4]) > 0
    assert [(row[3], row[4]) for row in cut] == [(whole[3], "0.0")] * 2


# --- a call that does not end ----------------------------------------------------------------


def test_a_program_that_waits_for_ever_is_ended_soon(standin, scratch, monkeypatch):
    """``fmpy`` ends with an error before it reads, and ``gultobin`` waits for a reader that is gone. The call
    is ended after the seconds of grace, long before its time limit, and names the program that failed."""
    monkeypatch.setattr(oasislmf_adapter, "GRACE", 1)
    begun = time.monotonic()
    results = computed(standin, scratch, ["fmpy: raises"])
    assert results["fmpy: raises"] == {"failure": FAILURES["fmpy: raises"]}
    assert 1 <= time.monotonic() - begun < 60 < oasislmf_adapter.TIME_LIMIT


def test_a_call_that_hangs_passes_its_time_limit(standin, scratch, monkeypatch):
    monkeypatch.setattr(oasislmf_adapter, "TIME_LIMIT", 2)
    assert computed(standin, scratch, ["core: hangs"]) == {
        "core: hangs": {"failure": "the call passed its time limit of 2 seconds"}}


def test_a_core_that_does_not_load_passes_the_time_limit(standin, scratch, monkeypatch):
    package = standin.package(scratch / "state")
    (package / "oasislmf" / "__init__.py").write_text("import time\ntime.sleep(600)\n", "utf-8")
    monkeypatch.setattr(oasislmf_adapter, "TIME_LIMIT", 1)
    with pytest.raises(RuntimeError) as raised:
        started(standin, scratch, {}, package=package).load()
    assert str(raised.value) == "the worker passed its time limit of 1 seconds, before it had loaded the core"


# --- nothing is left -------------------------------------------------------------------------


def test_nothing_of_a_call_is_left_when_it_has_ended(answers):
    """The process a call left behind is gone, and so are the folders of the calls."""
    (left,) = answers.scratch.glob("start-*/left")
    assert gone([int(text) for text in left.read_text("utf-8").split()])
    assert [path.name for path in answers.scratch.glob("start-*/calls/*")] == []


def test_nothing_of_a_call_is_left_when_the_run_is_interrupted(standin, scratch):
    """An interrupt of the run, here by a signal while a call computes, ends the worker, the call and what the
    call has started, and passes on."""
    def interrupt(*_):
        if list(scratch.glob("start-*/left")):  # the call computes
            signal.setitimer(signal.ITIMER_REAL, 0)
            raise KeyboardInterrupt

    worker = started(standin, scratch, {"hangs": told(standin, "core: hangs")})
    former = signal.signal(signal.SIGALRM, interrupt)
    signal.setitimer(signal.ITIMER_REAL, 0.05, 0.05)
    try:
        with pytest.raises(KeyboardInterrupt):
            worker.compute([("hangs", "1.0")])
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, former)
    (left,) = scratch.glob("start-*/left")
    assert gone([int(text) for text in left.read_text("utf-8").split()], seconds=1)


@pytest.mark.parametrize("number", [signal.SIGKILL, signal.SIGHUP, signal.SIGQUIT], ids=lambda number: number.name)
def test_the_worker_ends_when_the_adapter_is_gone(standin, scratch, number):
    """The process of the adapter is killed, or the terminal ends it with its whole group, and can tell nobody. The
    signal does not reach the worker, which notices, and ends the calls and itself."""
    adapter, left = adapter_apart(standin, scratch, "core: hangs"), scratch / "start-1" / "left"
    while not left.exists():
        assert alive(adapter)
        time.sleep(0.02)
    call, child = (int(text) for text in left.read_text("utf-8").split())
    worker = int(Path(f"/proc/{call}/stat").read_text("utf-8").rpartition(") ")[2].split()[1])  # the parent of the call
    assert all(alive(process) for process in (worker, call, child))
    os.killpg(adapter, number)
    assert os.waitstatus_to_exitcode(os.waitpid(adapter, 0)[1]) == -number
    assert gone([worker, call, child])


def test_no_call_begins_when_the_adapter_is_gone_before_it(standin, scratch):
    """The process of the adapter is killed while the worker still imports the core, here one whose import lasts
    until then. The worker notices before the first call."""
    package = standin.package(scratch / "state")
    manager = package / "oasislmf" / "manager.py"  # the worker imports it, and no program of a call does
    manager.write_text("import os, time\n"
                       "adapter = os.getppid()\n"
                       "os.mkdir(os.path.join(os.environ['HOME'], 'worker-%d' % os.getpid()))\n"
                       "while os.getppid() == adapter:\n"
                       "    time.sleep(0.02)\n" + manager.read_text("utf-8"), "utf-8")
    adapter = adapter_apart(standin, scratch, "", package)
    while not (importing := list(scratch.glob("start-1/worker-*"))):
        assert alive(adapter)
        time.sleep(0.02)
    os.kill(adapter, signal.SIGKILL)
    os.waitpid(adapter, 0)
    assert gone([int(importing[0].name.rpartition("-")[2])])
    assert (scratch / "start-1" / "said").read_text("utf-8") == "the adapter has ended the worker or is gone\n"
    assert not (scratch / "start-1" / "calls").exists()


def test_the_calls_that_have_ended_keep_their_results(standin, scratch):
    """A result is written when its call has ended. Of a worker that is killed, the other calls say so."""
    results = computed(standin, scratch, ["", "core: ends the worker", "core: talks"], processes=1)
    assert "rows" in results[""]
    assert results["core: ends the worker"] == results["core: talks"] == {
        "failure": "the worker ended with status -9, without a result of this call"}


def test_what_the_worker_said_last_is_told(standin, scratch, tmp_path, monkeypatch):
    """Of a worker that ends before it has answered: its status and its last line, without the folders of the
    run. While the state is opened this ends the run, and later it fails every call."""
    script = tmp_path / "worker.py"
    script.write_text("import sys\nprint('a first line')\nsys.exit('no job in %s' % sys.argv[1])\n", "utf-8")
    monkeypatch.setattr(oasislmf_adapter, "WORKER", script)
    worker = started(standin, scratch, {"a": told(standin, "")})
    said = "the worker ended with status 1: no job in <scratch>/start-{}/job, "
    with pytest.raises(RuntimeError) as raised:
        worker.load()
    assert str(raised.value) == said.format(1) + "before it had loaded the core"
    assert worker.compute([("a", "1.0")]) == {
        ("a", "1.0"): {"failure": said.format(2) + "without a result of this call"}}


def test_a_worker_that_cannot_be_started_fails_every_call(standin, scratch, monkeypatch):
    worker = started(standin, scratch, {"a": told(standin, "")})
    monkeypatch.setattr(oasislmf_adapter.subprocess, "Popen", lambda *_, **__: (_ for _ in ()).throw(
        OSError(12, "Cannot allocate memory")))
    assert worker.compute([("a", "1.0"), ("a", "0.1")]) == dict.fromkeys([("a", "1.0"), ("a", "0.1")], {
        "failure": "the worker cannot be started: [Errno 12] Cannot allocate memory"})


def test_a_call_that_cannot_be_started_fails(tmp_path, monkeypatch):
    """No process for one call: the worker goes on with the others."""
    begun = []

    def begin(manager, call, folder):
        begun.append(call["factor"])
        raise OSError(11, "Resource temporarily unavailable")

    monkeypatch.setattr(oasislmf_worker, "begin", begin)
    monkeypatch.setattr(oasislmf_worker.signal, "signal", lambda *_: None)
    calls = [{"input": "", "factor": factor, "result": str(tmp_path / factor)} for factor in ("1.0", "0.1")]
    oasislmf_worker.supervise(None, {"calls": calls, "scratch": str(tmp_path / "calls"), "processes": 1, "alone": True,
                                     "time_limit": 1, "grace": 1, "adapter": os.getppid()}, [])
    assert begun == ["1.0", "0.1"]
    for factor in begun:
        assert json.loads((tmp_path / factor).read_text("utf-8")) == {
            "failure": "the call cannot be started: BlockingIOError: [Errno 11] Resource temporarily unavailable"}


# --- the surroundings of a call --------------------------------------------------------------


def test_the_core_sees_a_fixed_list_of_variables(standin, scratch, monkeypatch):
    """Whatever stands in the environment of the caller. ``PATH`` holds the wrappers alone, one per program,
    and the temporary files of a call lie in its folder."""
    for name in ("AREAPERIL_TYPE", "PYTHONPATH", "NUMBA_DISABLE_JIT", "LD_LIBRARY_PATH"):
        monkeypatch.setenv(name, "of the caller")
    failure = computed(standin, scratch, ["core: environment"])["core: environment"]["failure"]
    assert failure == (
        "ValueError: HOME LC_ALL MKL_NUM_THREADS NUMBA_BOUNDSCHECK NUMBA_CPU_NAME NUMBA_NUM_THREADS "
        "NUMEXPR_NUM_THREADS OASISLMF_ADAPTER_RECORDS OMP_NUM_THREADS OPENBLAS_NUM_THREADS PATH PYTHONHASHSEED "
        "PYTHONIOENCODING STANDIN TMPDIR PATH=<scratch>/start-1/wrappers TMPDIR=<call>/tmp in use: <call>/tmp")
    assert sorted(path.name for path in (scratch / "start-1" / "wrappers").iterdir()) == sorted(
        [*(path.name for path in (standin.environment / "programs").iterdir()), "fmpy", "tee"])


def test_the_entries_of_a_folder_are_named_in_order(answers):
    """``os.listdir`` and ``glob.glob`` give what the file system gives, sorted."""
    assert answers.results["core: listing"] == {"failure": "ValueError: a b c k m x y z a b c k m x y z"}
    assert oasislmf_worker.in_order(lambda *names, last: [*names, last])("b", "a", last="0") == ["0", "a", "b"]


def test_another_installed_core_is_refused(standin, scratch, tmp_path, monkeypatch):
    """The state holds no package, and the interpreter finds one in its environment: that is not the state
    under test."""
    installed, interpreter = standin.package(tmp_path / "installed"), tmp_path / "python"
    interpreter.write_text(f"#!/bin/sh\nPYTHONPATH='{installed}'\nexport PYTHONPATH\nexec '{sys.executable}' "
                           "\"$@\"\n", "utf-8")
    interpreter.chmod(0o755)
    descriptor = json.loads((standin.environment / "environment.json").read_text("utf-8"))
    (tmp_path / "environment.json").write_text(json.dumps(descriptor | {"interpreter": str(interpreter)}), "utf-8")
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(tmp_path))
    (scratch / "state").mkdir()
    with pytest.raises(RuntimeError) as raised:
        started(standin, scratch, {}, package=scratch / "state").load()
    assert str(raised.value) == ("the core cannot be loaded: ImportError: oasislmf is imported from "
                                 "<environment>/installed/oasislmf/manager.py, not from the state")


def test_the_first_call_runs_alone_while_no_function_is_stored(standin, scratch):
    """numba stores what the first call compiles, so the calls after it need not compile the same again. With
    functions stored, every call starts at once."""
    alone = []
    for stored in (False, True):
        folder = scratch / str(stored)
        package = standin.package(folder / "state")
        if stored:
            cache = package / "oasislmf" / "pytools" / "__pycache__"
            cache.mkdir()
            (cache / "fm.compute-1.py38.nbi").write_bytes(b"")
        started(standin, folder, {"a": told(standin, "")}, package=package).compute([("a", "1.0")])
        alone.append(json.loads((folder / "start-1" / "job").read_text("utf-8"))["alone"])
    assert alone == [True, False]


def test_the_calls_after_the_first_run_at_the_same_time(standin, scratch):
    """The first call waits a second for another one, and none begins. Then two wait for each other: they meet
    at once, and would not if one ran after the other."""
    results = computed(standin, scratch, ["core: waits 1 2", "core: waits 20 3", "core: waits 21 3"], processes=2)
    assert [result["failure"] for result in results.values()] == [
        "ValueError: 1 begun", "ValueError: 3 begun", "ValueError: 3 begun"]


# --- what the wrappers recorded --------------------------------------------------------------


def recorded(folder: Path, lines: str, said: dict[int, str] | None = None) -> Path:
    """The folder of a call whose wrappers wrote ``lines``, and to the error stream of a process ``said``."""
    records = folder / "records"
    records.mkdir(parents=True)
    (records / "programs").write_text(lines, "utf-8")
    for process, text in (said or {}).items():
        (records / str(process)).write_text(text, "utf-8")
    return folder


@pytest.mark.parametrize("lines, said, names, failure", [
    # One shell starts the programs of a pipe from left to right; they record their starts in any order.
    ("start 50 53 tee\nstart 50 51 gultobin\nstart 50 52 fmpy\nend 52 1\nend 53 141\nend 51 141\n",
     {52: "a warning\nIndexError: out of bounds\n"}, ["gultobin", "fmpy", "tee"],
     "fmpy ended with the status 1: IndexError: out of bounds"),
    # The system begins again with small numbers in the middle of a pipe.
    ("start 32767 301 fmpy\nstart 32767 32768 gultobin\nend 32768 3\nend 301 1\n", {301: "x\n"},
     ["gultobin", "fmpy"], "gultobin ended with the status 3"),
    # A single program in the place of its shell is a child of the call, number 7, and stands for itself.
    ("start 7 60 itemtobin\nend 60 0\nstart 7 59 coveragetobin\nend 59 0\n", {60: "", 59: " \n"},
     ["itemtobin", "coveragetobin"], None),
    ("start 7 60 itemtobin\nend 60 0\n", {60: "bad\n  line\n"}, ["itemtobin"],
     "itemtobin ended with the status 0: bad line"),
    # A broken pipe is named only when no program failed by itself.
    ("start 50 51 gultobin\nstart 50 52 fmpy\nend 51 141\nend 52 0\n", {51: "", 52: "a warning\n"},
     ["gultobin", "fmpy"], "gultobin was ended by the signal SIGPIPE"),
    # The text of a program on Python says nothing when a signal ended it; without a text there is none to add.
    ("start 50 51 fmpy\nend 51 137\n", {51: "a warning\n"}, ["fmpy"], "fmpy was ended by the signal SIGKILL"),
    ("start 50 51 fmpy\nend 51 2\n", {51: ""}, ["fmpy"], "fmpy ended with the status 2"),
    ("start 50 51 fmpy\nend 51 254\n", {}, ["fmpy"], "fmpy ended with the status 254"),
    ("start 50 51 fmpy\n", {51: "a warning\n"}, ["fmpy"], None),  # still running
    ("", {}, [], None),
])
def test_the_program_that_failed_by_itself_is_named(tmp_path, lines, said, names, failure):
    """In pipe order, whatever the order of the records."""
    started = oasislmf_worker.programs(str(recorded(tmp_path / "call", lines, said)), 7)
    assert [program["name"] for program in started] == names
    assert oasislmf_worker.failure(started) == failure


def test_a_record_that_is_cut_short_is_a_program_without_an_end(tmp_path):
    """As a full disk leaves one. An answer beside it is not taken."""
    folder = recorded(tmp_path / "call", "start 7 60 itemtobin\nend 60 0\nstart 7 6end 61 0\n", {60: ""})
    (folder / "answer.json").write_text('{"rows": []}', "utf-8")
    ended = SimpleNamespace(si_code=os.CLD_EXITED, si_status=0)
    assert oasislmf_worker.judged(str(folder), 7, ended, 900) == {"failure": "a program has no recorded end"}
    assert oasislmf_worker.programs(str(tmp_path / "nothing"), 7) == []


# --- the programs of the adapter -------------------------------------------------------------


def tee(*targets, **options) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-S", str(TEE), *(str(target) for target in targets)],
                          capture_output=True, timeout=60, **options)


def test_tee_copies_to_every_target(tmp_path):
    data = os.urandom(300_000)  # more than one read, more than a pipe holds
    (tmp_path / "one").write_bytes(bytes(400_000))  # a longer file of that name leaves nothing behind
    done = tee(tmp_path / "one", tmp_path / "two", input=data)
    assert (done.returncode, done.stdout, done.stderr) == (0, data, b"")
    assert (tmp_path / "one").read_bytes() == (tmp_path / "two").read_bytes() == data
    assert tee(input=b"").stdout == b""


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="the system has no device that is always full")
def test_tee_reports_a_full_disk(tmp_path):
    done = tee("/dev/full", tmp_path / "copy", input=b"losses")
    assert done.returncode == 1 and b"No space left on device" in done.stderr.splitlines()[-1]


def test_tee_reports_a_disk_that_fills_up_in_the_middle_of_a_write(tmp_path):
    """The system then writes a part and says no more than how much; the next write fails. The limit of the
    shell on the size of a file does the same."""
    (tmp_path / "losses").write_bytes(bytes(5000))  # one read; the limit is one block, of 512 or 1024 bytes
    with (tmp_path / "losses").open("rb") as losses:
        done = subprocess.run(["/bin/sh", "-c", 'ulimit -f 1 && exec "$@"', "sh", sys.executable, "-I", "-S", str(TEE),
                               str(tmp_path / "copy")], stdin=losses, capture_output=True, timeout=60)
    assert done.returncode == 1 and b"File too large" in done.stderr.splitlines()[-1]
    assert 0 < (tmp_path / "copy").stat().st_size < 5000


def test_tee_ends_with_the_program_behind_it(tmp_path):
    """By the signal of a broken pipe, as a compiled program ends, and without a word."""
    reading, writing = os.pipe()
    os.close(reading)
    with os.fdopen(writing, "wb") as output:
        done = subprocess.run([sys.executable, "-I", "-S", str(TEE), str(tmp_path / "copy")], input=b"losses",
                              stdout=output, stderr=subprocess.PIPE, timeout=60)
    assert (done.returncode, done.stderr) == (-signal.SIGPIPE, b"")


def test_fmpy_runs_the_module_of_the_state(tmp_path):
    """With the arguments of the core, under the name of the program, and with the package of the state
    first on the path. It ends as the module does, and by a signal when the program behind it is gone."""
    module = tmp_path / "state" / "oasislmf" / "pytools" / "fmpy.py"
    module.parent.mkdir(parents=True)
    module.write_text("import sys\n\ndef main():\n    print(sys.argv, sys.path[0])\n    return len(sys.argv)\n",
                      "utf-8")
    command = [sys.executable, "-s", str(SCRIPTS / "oasislmf_fmpy.py"), str(tmp_path / "state"), "-p", "folder"]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stderr) == (3, "")
    assert done.stdout == f"['fmpy', '-p', 'folder'] {tmp_path / 'state'}\n"
    reading, writing = os.pipe()
    os.close(reading)
    with os.fdopen(writing, "wb") as output:
        done = subprocess.run(command, stdout=output, stderr=subprocess.PIPE, timeout=60)
    assert (done.returncode, done.stderr) == (-signal.SIGPIPE, b"")


def test_one_process_at_a_time_stores_a_function(tmp_path, monkeypatch):
    """While another process holds the lock of the folder, storing waits; then it does what numba does."""
    stored = []

    class IndexDataCacheFile:
        _cache_path = str(tmp_path)

        def save(self, key, data):
            stored.append((key, data))

    caching = ModuleType("numba.core.caching")
    caching.IndexDataCacheFile = IndexDataCacheFile
    for name in ("numba", "numba.core"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "numba.core.caching", caching)
    oasislmf_fmpy.lock_store()
    IndexDataCacheFile().save("key", "data")  # nobody holds the lock
    assert stored == [("key", "data")]
    with (tmp_path / oasislmf_fmpy.STORE_LOCK).open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        storing = threading.Thread(target=IndexDataCacheFile().save, args=("other key", "data"))
        storing.start()
        storing.join(0.3)
        assert storing.is_alive() and len(stored) == 1
    storing.join(20)
    assert stored == [("key", "data"), ("other key", "data")]


def test_the_scripts_of_the_worker_are_written_for_python_3_8():
    for name in ("oasislmf_worker.py", "oasislmf_fmpy.py", "oasislmf_tee.py"):
        ast.parse((SCRIPTS / name).read_text("utf-8"), feature_version=(3, 8))
