"""Fixtures of the OasisLMF adapter tests: a small Git history with a stand-in core and stand-in programs.

The default tests read no file of the OasisLMF core and use no network. They run the adapter on a
history written here: a package ``oasislmf`` with the call surface of the core
(``manager.OasisManager.run_exposure`` and ``pytools.fmpy.main``), and generated input files for the
test folders of three small stages. The worker runs with the interpreter of the tests, through a
descriptor the fixture writes and ``OASISLMF_ADAPTER_ENVIRONMENT`` names. The programs of the
stand-in are scripts in the folder ``programs/`` of that environment, and the stand-in core starts
them as the core does: by name through ``/bin/sh``, converters one by one and the losses in the pipe
``gultobin | fmpy | tee | fmtocsv``, with the files and the streams laid out as the worker checks
them. ``gultobin`` writes more than a pipe holds and keeps its own output open for reading, so it
never learns that the program behind it is gone. Like the core, the stand-in drops losses of zero
from the loss tables and joins the rest to the locations, so a row that is lost shows as zero.

The stand-in computes, per location of a test folder, at the loss factor of the call,

    loss_gul = factor * BuildingTIV
    loss_il  = FACTOR * loss_gul + total / share + terms + surcharge + OFFSET,  or 0
    loss_ri  = loss_il * (1 - ceded) * (1 - ceded) ...

- ``total``: the sum of ``loss_gul`` over the whole folder, so a value shows whether the whole
  folder was in the call;
- ``terms``: the sum of ``PolDed6All`` over the rows of the account of the location; ``loss_il`` is 0
  when a row has the limit 0;
- ``FACTOR`` and ``OFFSET`` from the module ``formula``, in two places far enough apart that a change
  of each is a hunk of its own; ``fmpy`` reads ``FACTOR``, the core ``OFFSET``;
- ``share`` from ``_data/settings.json`` and ``surcharge`` from ``_data/rules.csv`` of the package;
- ``ceded``: of each contract that covers the location, one step per contract in inuring order; an
  empty portfolio or account in the scope stands for all.

It refuses a file it does not know in the folder of the call. So a value shows which files, which
factor and which code the adapter passed, and :meth:`Standin.expected` computes the same value in
plain Python. The name of the first location of a folder (``LocName``) can hold an instruction to
fail, ``<who>: <what>``; the instructions stand in ``MANAGER``, ``FMPY`` and ``PROGRAMS``.

The main line, oldest first: ``r0`` the first state; ``r1`` doubles the factor (code); ``r2`` raises
an insured value in two folders (data); ``r3`` deletes three test folders (data); ``r4`` raises the
surcharge in the rule table of the package (code); ``r5`` writes documentation, an expected result
and the output of a run (no class). Beside it, each a branch from ``r0``: ``parts`` doubles the factor
and sets the offset (two hunks of code), raises the surcharge, raises an insured value of
``issues/710`` and one of a folder of another stage and of a folder in no stage, and writes an
expected result (no class); ``renamed`` raises the surcharge and renames ``FACTOR`` in the module that
sets it and in the two that import it, so a part of the new name leaves a package that cannot be
imported; ``deleted`` deletes the account table of ``issues/710``; ``failing`` lets ``fmpy`` raise in one
folder; ``unloadable`` holds a package that raises when it is imported, and ``repaired``, the revision after
it, one that can be imported again and has the higher surcharge.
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
CORE = ROOT / "cores" / "oasislmf"
if str(CORE) not in sys.path:
    sys.path.append(str(CORE))  # never first: the scripts of another core have the same names

import oasislmf_adapter
import oasislmf_stages
from degelmann.deltarecon.__main__ import ENGINE_PATH_VARIABLE, ENGINE_VARIABLE, main

ENGINE = ["--engine", "oasislmf_adapter:OasislmfAdapter", "--engine-path", str(CORE)]
CONDITIONS, ISSUES, DIRECT = "oasislmf_insurance_conditions", "oasislmf_issues", "oasislmf_issues_direct"
NO_STAGE = "insurance_conditions/sc2"  # a folder that belongs to no stage
FOLDERS = (*oasislmf_stages.STAGES[CONDITIONS].folders, *oasislmf_stages.STAGES[ISSUES].folders,
           *oasislmf_stages.STAGES[DIRECT].folders, NO_STAGE)
FACTORS_OF_ITS_OWN = "insurance_conditions/sc4"  # the folder with a table of loss factors

MANAGER = '''\
"""A stand-in for the core, written for the tests of the adapter."""
import csv
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from oasislmf.formula import FACTOR, OFFSET

tempfile.gettempdir()  # a library may ask while it is imported, and Python keeps the answer
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_data")
KNOWN = {"location.csv", "account.csv", "ri_info.csv", "ri_scope.csv", "loss_factors.csv"}


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        header, *rows = csv.reader(stream)
    position = {name: header.index(name) for name in header}
    return [{name: row[place] for name, place in position.items()} for row in rows if any(row)]


def write(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows([header, *rows])


def shell(command):
    subprocess.check_call(command, shell=True)  # no path is quoted


def instructed(what, manager, run_dir):
    if what == "raises":
        raise ValueError("no rule in %s\\nfor %r" % (run_dir, manager))
    if what == "a long text":
        raise ValueError("long " * 200)
    if what == "exits":
        os._exit(3)
    if what == "is killed":
        os.kill(os.getpid(), signal.SIGKILL)
    if what in ("hangs", "leaves a process"):
        left = subprocess.Popen([sys.executable, "-I", "-S", "-c", "import time; time.sleep(600)"])
        path = os.path.join(os.environ["HOME"], "left")  # the folder of this start of the worker
        with open(path + ".part", "w") as stream:
            stream.write("%d %d" % (os.getpid(), left.pid))
        os.replace(path + ".part", path)
    if what == "hangs":
        time.sleep(600)
    if what == "ends the worker":
        os.kill(os.getppid(), signal.SIGKILL)
        os._exit(0)
    if what == "talks":
        print("standard output")
        print("standard error", file=sys.stderr)
        assert sys.stdin.read() == ""
    if what == "environment":
        raise ValueError(" ".join(sorted(os.environ)) + " PATH=" + os.environ["PATH"]
                         + " TMPDIR=" + os.environ["TMPDIR"] + " in use: " + tempfile.gettempdir())
    if what == "listing":
        for name in ("m", "c", "x", "a", "k", "z", "b", "y"):
            open(name + ".listed", "w").close()
        raise ValueError(" ".join(name[0] for name in os.listdir(".") if name.endswith(".listed")) + " "
                         + " ".join(name[0] for name in glob.glob("*.listed")))
    if what.startswith("waits"):  # "waits SECONDS CALLS": until so many calls of this start have begun, itself included
        _, seconds, calls = what.split()
        begun, limit = os.path.join(os.environ["HOME"], "begun"), time.monotonic() + float(seconds)
        os.makedirs(os.path.join(begun, str(os.getpid())))
        while len(os.listdir(begun)) < int(calls) and time.monotonic() < limit:
            time.sleep(0.02)
        raise ValueError("%d begun" % len(os.listdir(begun)))
    if what == "removes the records":
        shutil.rmtree(os.environ["OASISLMF_ADAPTER_RECORDS"])
    if what == "blocks the stream":
        os.mkdir("ils.bin")


class OasisManager:
    def run_exposure(self, src_dir, run_dir, output_file, output_level, loss_factor, fmpy_sort_output, print_summary):
        if (output_level, fmpy_sort_output, print_summary, len(loss_factor)) != ("loc", True, False, 1):
            raise ValueError("the stand-in core knows no such call")
        for name in os.listdir(src_dir):
            if name not in KNOWN:
                raise ValueError("the stand-in core sees the file %s" % name)
        locations = {}
        for row in read(os.path.join(src_dir, "location.csv")):
            locations.setdefault((row["PortNumber"], row["AccNumber"], row["LocNumber"]), row)
        os.environ["STANDIN"] = next(iter(locations.values()))["LocName"]
        output = os.path.join(run_dir, "output")
        os.makedirs(output)
        who, _, what = os.environ["STANDIN"].partition(": ")
        if who == "core":
            instructed(what, self, run_dir)
        gross = {key: round(loss_factor[0] * float(row["BuildingTIV"]), 2) for key, row in locations.items()}
        added = dict.fromkeys(locations, 0)
        for row in read(os.path.join(src_dir, "account.csv")):
            for key in locations:
                if key[:2] == (row["PortNumber"], row["AccNumber"]) and added[key] is not None:
                    added[key] = None if row["PolLimit6All"] == "0" else added[key] + float(row["PolDed6All"])
        with open(os.path.join(DATA, "settings.json"), encoding="utf-8") as stream:
            share = json.load(stream)["share"]
        surcharge = sum(float(row["amount"]) for row in read(os.path.join(DATA, "rules.csv")))
        common = sum(gross.values()) / share + surcharge + OFFSET

        write(os.path.join(run_dir, "items.csv"), ("item_id", "coverage_id"), [(n, n) for n, _ in enumerate(gross, 1)])
        write(os.path.join(run_dir, "guls.csv"), ("item_id", "loss"), enumerate(gross.values(), 1))
        shell("itemtobin < %s/items.csv > %s/items.bin" % (run_dir, output))
        self.step(run_dir, output, [(0, 0) if term is None else (1, term + common) for term in added.values()])
        shell("gultobin -S1 < %s/guls.csv | fmpy -p %s -S | tee ils.bin | fmtocsv > %s/raw_ils.csv" % (
            run_dir, run_dir, output))
        losses, header, last = [self.losses(output, "raw_ils.csv")], ["loss_gul", "loss_il"], "ils.bin"

        if os.path.exists(os.path.join(src_dir, "ri_info.csv")):
            scope = {row["ReinsNumber"]: row for row in read(os.path.join(src_dir, "ri_scope.csv"))}
            contracts = sorted(read(os.path.join(src_dir, "ri_info.csv")), key=lambda row: int(row["InuringPriority"]))
            for number, contract in enumerate(contracts, 1):
                covered = scope[contract["ReinsNumber"]]
                folder = os.path.join(run_dir, "RI_%d" % number)
                os.makedirs(os.path.join(output, "RI_%d" % number))
                os.makedirs(folder)
                self.step(folder, os.path.join(output, "RI_%d" % number), [
                    (1 - float(contract["CededPercent"]), 0) if covered["PortNumber"] in ("", key[0])
                    and covered["AccNumber"] in ("", key[1]) else (1, 0) for key in locations])
                shell("fmpy -p %s -n < %s | tee ri%d.bin | fmtocsv > %s/ri%d.csv" % (folder, last, number, output, number))
                last = "ri%d.bin" % number
            losses.append(self.losses(output, last.replace(".bin", ".csv")))
            header.append("loss_ri")
        write(output_file, ["portnumber", "accnumber", "locnumber", *header], [
            (*key, loss, *(table.get(n, 0.0) for table in losses)) for n, (key, loss) in enumerate(gross.items(), 1)])

    def step(self, folder, output, terms):
        """The files of one step: which output ids it has, and what becomes of a loss."""
        write(os.path.join(folder, "fm_xref.csv"), ("output", "agg_id", "layer_id"),
              [(n, n, 1) for n, _ in enumerate(terms, 1)])
        write(os.path.join(folder, "fm_profile.csv"), ("output", "factor", "added"),
              [(n, *term) for n, term in enumerate(terms, 1)])
        shell("fmxreftobin < %s/fm_xref.csv > %s/fm_xref.bin" % (folder, output))

    def losses(self, output, name):
        """The losses of a loss table without those of zero, by output id."""
        return {int(row["output_id"]): float(row["loss"]) for row in read(os.path.join(output, name))
                if float(row["loss"])}
'''

FMPY = '''\
import array
import csv
import os
import signal
import sys

from oasislmf.formula import FACTOR


def main():
    folder = sys.argv[sys.argv.index("-p") + 1]
    word = os.environ["STANDIN"]
    if word == "fmpy: raises":
        raise ValueError("no profile in %s" % os.path.realpath(folder))
    if word == "fmpy: warns":
        print("a library warns", file=sys.stderr)
    if word == "fmpy: ends its shell":
        os.kill(os.getppid(), signal.SIGKILL)
    with open(os.path.join(folder, "fm_profile.csv"), encoding="utf-8", newline="") as stream:
        terms = {int(row["output"]): (float(row["factor"]), float(row["added"])) for row in csv.DictReader(stream)}
    numbers = array.array("i", sys.stdin.buffer.read())
    losses, output = [], None
    for first, second in zip(numbers[2::2], numbers[3::2]):
        if not first:
            output = None
        elif output is None:
            output = second  # an event and an output id begin the losses of this id
        else:
            factor, added = terms[output]
            own = 1 if "-n" in sys.argv else FACTOR
            losses.append((output, round((own * second * factor + added * 100) if factor else 0)))
    if word == "fmpy: loses an id in " + os.path.basename(folder):
        losses.pop()
    stream = array.array("i", [1, 1])
    for output, cents in losses:
        stream.extend((1, output, 1, cents, 0, 0))
    sys.stdout.buffer.write(stream.tobytes())
'''

PROGRAMS = '''\
"""The compiled programs of the stand-in core. The first argument is the name of the program."""
import array
import csv
import os
import signal
import sys

NAME, WORD = sys.argv[1], os.environ["STANDIN"]
SIZES = {"itemtobin": 20, "fmxreftobin": 12}

if WORD == NAME + ": ends early":
    sys.exit(0)
if WORD == NAME + ": fails":
    sys.exit("cannot read\\n  the input")
if WORD == NAME + ": crashes":
    os.kill(os.getpid(), signal.SIGSEGV)

if NAME == "gultobin":
    output = os.open("/dev/fd/1", os.O_RDWR)  # so a write never fails because the program behind is gone
    stream = array.array("i", [1, 1])
    for row in csv.DictReader(sys.stdin):
        stream.extend((1, int(row["item_id"]), 1, round(float(row["loss"]) * 100), 0, 0))
    data = stream.tobytes() + bytes(1 << 18)  # more than a pipe holds
    while data:
        data = data[os.write(output, data):]
elif NAME == "fmtocsv":
    numbers = array.array("i", sys.stdin.buffer.read())
    rows = ["event_id,output_id,loss\\n"]
    for place in range(2, len(numbers), 6):
        rows.append("%d,%d,%.2f\\n" % (numbers[place], numbers[place + 1], numbers[place + 3] / 100))
    sys.stdout.write("".join(rows[:-1] if WORD == NAME + ": loses a row" else rows))
else:
    data = bytes(SIZES[NAME]) * (len(list(csv.reader(sys.stdin))) - 1)
    sys.stdout.buffer.write(data[:-SIZES[NAME]] if WORD == NAME + ": loses a record" else data)
    if WORD == NAME + ": reports a line":
        sys.stderr.write("Invalid data in line 2:\\n1,x\\n")
'''
PROGRAM_NAMES = ("itemtobin", "fmxreftobin", "gultobin", "fmtocsv")
# Lines between two constants of a module, more than two hunks share as context.
FILLER = "".join(f"# Line {number} between two constants.\n" for number in range(1, 9))


@dataclass(frozen=True)
class Spec:
    """One state of the stand-in core and its test folders."""

    factor: int = 1
    offset: int = 0
    surcharge: int = 0
    factor_name: str = "FACTOR"             # the name of the constant FACTOR in the code
    raised: tuple[str, ...] = ()            # test folders whose first location has a higher insured value
    gone: tuple[str, ...] = ()              # test folders the state lacks
    without_accounts: tuple[str, ...] = ()  # test folders without their account table
    words: tuple[tuple[str, str], ...] = ()  # the instruction in the location table of a test folder
    documented: bool = False
    loads: bool = True


SPECS = {
    "r0": Spec(),
    "r1": Spec(factor=2),
    "r2": Spec(factor=2, raised=("insurance_conditions/sc5", "issues/710")),
    "r3": Spec(factor=2, raised=("insurance_conditions/sc5",),
               gone=("insurance_conditions/sc6", "insurance_conditions/sc7", "issues/710")),
    "r4": Spec(factor=2, surcharge=8, raised=("insurance_conditions/sc5",),
               gone=("insurance_conditions/sc6", "insurance_conditions/sc7", "issues/710")),
    "r5": Spec(factor=2, surcharge=8, raised=("insurance_conditions/sc5",), documented=True,
               gone=("insurance_conditions/sc6", "insurance_conditions/sc7", "issues/710")),
    "parts": Spec(factor=2, offset=30, surcharge=8, documented=True,
                  raised=("insurance_conditions/sc4", NO_STAGE, "issues/710")),
    "renamed": Spec(surcharge=8, factor_name="MULTIPLIER"),
    "deleted": Spec(without_accounts=("issues/710",)),
    "failing": Spec(words=(("insurance_conditions/sc5", "fmpy: raises"),)),
    "unloadable": Spec(loads=False),
    "repaired": Spec(surcharge=8),
}
MAIN_LINE = ("r0", "r1", "r2", "r3", "r4", "r5")
MESSAGES = {
    "r0": "The first state", "r1": "Double the factor", "r2": "Raise two insured values",
    "r3": "Delete three test folders", "r4": "Raise the surcharge", "r5": "Write documentation",
    "parts": "Double the factor, set the offset, raise the surcharge and three insured values",
    "renamed": "Raise the surcharge and rename the factor", "deleted": "Delete an account table",
    "failing": "Let a folder fail", "unloadable": "Break the package",
    "repaired": "Repair the package and raise the surcharge",
}


def location_rows(folder: str, spec: Spec) -> list[tuple[str, ...]]:
    """The rows of the location table of a test folder, with the columns of ``LOCATION``. The second
    location has two rows, one per condition, and the last line has no value."""
    insured = 1000 * (1 + FOLDERS.index(folder)) + (500 if folder in spec.raised else 0)
    word = dict(spec.words).get(folder, "")
    return [("1", "A1", "10", word, "1", str(insured), ".50", "case one", "9", ""),
            ("1", "A1", "20", "", "1", "2000", "0 ", "case one", "9", ""),
            ("1", "A1", "20", "", "2", "2000", "0 ", "case one", "9", ""),
            ("2", "A1", "10", "", "1", "8000", " 7", "case two", "9", ""),
            ("1", "A2", "10", "", "1", "4000.0", "", "case two", "9", ""),
            ("",) * 10]


# PortNumber stands twice in the header, and the last column has no name.
LOCATION = ("PortNumber", "AccNumber", "LocNumber", "LocName", "CondNumber", "BuildingTIV", "ContentsTIV",
            "FlexiLocTestCase", "PortNumber", "")
ACCOUNT = ("PortNumber", "AccNumber", "PolNumber", "PolDed6All", "PolLimit6All", "FlexiAccTestCase")
# The account 1/A1 has two policies; the policy of 2/A1 pays nothing.
ACCOUNT_ROWS = (("1", "A1", "P1", "100", "", "case one"), ("1", "A1", "P2", "200", "", "case one"),
                ("1", "A2", "P1", "300", "", "case two"), ("2", "A1", "P1", "0", "0", "case two"))
# The contract that comes first in the file is the second in inuring order, and covers the account 1/A1 alone.
RI_INFO = ("ReinsNumber", "ReinsName", "InuringPriority", "CededPercent")
RI_INFO_ROWS = (("1", "second", "2", ".5"), ("2", "first", "1", "0.25"))
RI_SCOPE = ("ReinsNumber", "PortNumber", "AccNumber", "PolNumber", "LocNumber", "RiskLevel")
RI_SCOPE_ROWS = (("1", "1", "A1", "", "", "ACC"), ("2", "", "", "", "", "SEL"))


def text_of(header, rows) -> str:
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows([header, *rows])
    return stream.getvalue()


def input_files(folder: str, spec: Spec) -> dict[str, str]:
    """The input files of a test folder of the state ``spec``, by name; the location table begins with
    a byte order mark."""
    files = {"location.csv": "\ufeff" + text_of(LOCATION, location_rows(folder, spec)),
             "account.csv": text_of(ACCOUNT, ACCOUNT_ROWS)}
    if folder in oasislmf_stages.STAGES[ISSUES].folders:
        files |= {"ri_info.csv": text_of(RI_INFO, RI_INFO_ROWS), "ri_scope.csv": text_of(RI_SCOPE, RI_SCOPE_ROWS)}
    if folder == FACTORS_OF_ITS_OWN:
        files["loss_factors.csv"] = "event_id,loss_factor\n1,0.5\n2,1\n"
    return {name: text for name, text in files.items() if name != "account.csv" or folder not in spec.without_accounts}


def package_files(spec: Spec) -> dict[str, str]:
    """The files of the package of the state ``spec``, by their path in the repository."""
    return {f"oasislmf/{name}": text for name, text in {
        "__init__.py": "" if spec.loads else "raise RuntimeError('the package of this state is broken')\n",
        "manager.py": MANAGER.replace("FACTOR", spec.factor_name),
        "formula.py": f"{spec.factor_name} = {spec.factor}\n{FILLER}OFFSET = {spec.offset}\n",
        "pytools/__init__.py": "", "pytools/fmpy.py": FMPY.replace("FACTOR", spec.factor_name),
        "_data/rules.csv": f"rule,amount\nsurcharge,{spec.surcharge}\n", "_data/settings.json": '{"share": 10}\n',
        "LICENSE": "None.\n"}.items()}


def write_files(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8", newline="")


def write_state(folder: Path, spec: Spec) -> None:
    """Replace the working tree of ``folder`` by the state ``spec``."""
    for entry in folder.iterdir():
        if entry.name != ".git":
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    write_files(folder, package_files(spec))
    for name in FOLDERS:
        if name not in spec.gone:
            write_files(folder / "validation" / name, input_files(name, spec) | {
                # Neither is an input of the core: a run that hands one over fails.
                "ri_scope_old.csv": "not,read\n", "expected/loc.csv": f"999{999 * spec.documented}\n"})
    if spec.documented:
        write_files(folder, {"docs/guide.txt": "How to read the stand-in.\n",
                             "validation/insurance_conditions/sc4/runs/location.csv": "written by a run\n"})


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
    environment: Path            # the folder of the descriptor, the programs and the restored packages
    revisions: dict[str, str]    # the commit of each named state

    @property
    def clone(self) -> Path:
        return self.repositories / "oasislmf"

    @property
    def engine_version(self) -> str:
        return oasislmf_adapter.OasislmfAdapter(1).environment().engine_version

    def reference(self, name: str) -> str:
        return f"git:{oasislmf_adapter.REPOSITORY_URL}@{self.revisions[name]}"

    def release(self, label: str, code: str, data: str | None = None) -> dict:
        """The release identity of the state ``code`` on the input files of ``data``."""
        return {"label": label, "references": [
            {"kind": "code_state", "value": self.reference(code)},
            {"kind": "input_data", "value": self.reference(data or code)},
            {"kind": "engine_version", "value": self.engine_version}]}

    def spec(self, name: str, **members) -> Spec:
        """The state ``name`` with ``members`` set otherwise: a state a subset of a revision gives."""
        return replace(SPECS[name], **members)

    def inputs(self, name: str | Spec, folders) -> dict[str, dict[str, bytes]]:
        """The input files of each of ``folders`` at the state ``name``, as the adapter hands them over."""
        return {folder: {file: text.encode("utf-8") for file, text in
                         input_files(folder, SPECS.get(name, name)).items()} for folder in folders}

    def package(self, folder: Path, name: str | Spec = "r0") -> Path:
        """Write the package of the state ``name`` below ``folder``; the folder."""
        write_files(folder, package_files(SPECS.get(name, name)))
        return folder

    def expected(self, stage_id: str, code: str | Spec, data: str | Spec | None = None) -> dict[str, list[float]]:
        """The values of every model point of the stage: the package of the state ``code`` on the input
        files of ``data``, each a named state or a ``Spec``."""
        stage, spec = oasislmf_stages.STAGES[stage_id], SPECS.get(code, code)
        held = SPECS.get(data or code, data or code)
        values = {}
        for folder in stage.folders:
            insured = {row[:3]: float(row[5]) for row in location_rows(folder, held) if any(row)}
            for factor in ("1.0", "0.1", *(["0.5"] if folder == FACTORS_OF_ITS_OWN else [])):
                gross = {key: round(float(factor) * value, 2) for key, value in insured.items()}
                for (portfolio, account, location), loss in gross.items():
                    terms = sum(float(row[3]) for row in ACCOUNT_ROWS if row[:2] == (portfolio, account))
                    paid = 0.0 if portfolio == "2" else round(
                        spec.factor * loss + sum(gross.values()) / 10 + terms + spec.surcharge + spec.offset, 2)
                    kept = round(paid * 0.75 * (0.5 if (portfolio, account) == ("1", "A1") else 1), 2)
                    values["/".join((folder, portfolio, account, location, factor))] = [
                        loss, paid, *([kept] if stage.reinsurance else [])]
        return values


def build(root: Path) -> Standin:
    repositories = root / "repositories"
    clone = repositories / "oasislmf"
    clone.mkdir(parents=True)
    git(clone, "init", "--quiet", "--initial-branch=main")
    revisions = {}

    def commit(name: str) -> None:
        write_state(clone, SPECS[name])
        git(clone, "add", "--all")
        git(clone, "commit", "--quiet", "--message", MESSAGES[name])
        revisions[name] = git(clone, "rev-parse", "HEAD")

    for name in MAIN_LINE:
        commit(name)
    for name in SPECS:
        if name not in MAIN_LINE:
            if name != "repaired":  # which follows on ``unloadable``
                git(clone, "checkout", "--quiet", "-b", name, revisions["r0"])
            commit(name)
    git(clone, "checkout", "--quiet", "main")
    return Standin(repositories, environment_of(root / "environment"), revisions)


def environment_of(folder: Path) -> Path:
    """A folder with the descriptor of the interpreter of the tests and the programs of the stand-in."""
    import yaml
    script = folder / "standin_programs.py"
    write_files(folder, {
        script.name: PROGRAMS,
        **{f"programs/{name}": f"#!/bin/sh\nexec '{sys.executable}' -I -S '{script}' {name} \"$@\"\n"
           for name in PROGRAM_NAMES},
        "environment.json": json.dumps({
            "name": "tests", "interpreter": sys.executable, "python": platform.python_version(),
            "modules": {"yaml": yaml.__version__},
            "lock_sha256": hashlib.sha256(b"the environment of the tests has no lock").hexdigest(),
            "wheel_sha256": hashlib.sha256(b"nor a wheel").hexdigest()})})
    for name in PROGRAM_NAMES:
        (folder / "programs" / name).chmod(0o755)
    return folder


@pytest.fixture(scope="session")
def standin_history(tmp_path_factory) -> Standin:
    return build(tmp_path_factory.mktemp("oasislmf-standin"))


@pytest.fixture(autouse=True)
def isolated(request, monkeypatch, tmp_path):
    """A default test reads the stand-in alone: the environment of the tests and no folder of this
    repository. A test marked ``real_core`` is left as the adapter is."""
    for variable in (ENGINE_VARIABLE, ENGINE_PATH_VARIABLE, oasislmf_adapter.ENVIRONMENT_VARIABLE):
        monkeypatch.delenv(variable, raising=False)
    if request.node.get_closest_marker("real_core"):
        yield
        return
    standin = request.getfixturevalue("standin_history")
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(standin.environment))
    monkeypatch.setattr(oasislmf_adapter, "REPOSITORIES", tmp_path / "no-repositories")
    monkeypatch.setattr(oasislmf_adapter, "DEFAULT_ENVIRONMENT", tmp_path / "no-environment")
    before = folder_hashes(standin.clone)
    yield
    assert folder_hashes(standin.clone) == before, "a test has changed the clone"


@pytest.fixture
def standin(standin_history) -> Standin:
    return standin_history


@pytest.fixture
def own_environment(monkeypatch, tmp_path) -> Path:
    """An environment of the stand-in for one test, without any restored package."""
    folder = environment_of(tmp_path / "own-environment")
    monkeypatch.setenv(oasislmf_adapter.ENVIRONMENT_VARIABLE, str(folder))
    return folder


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
