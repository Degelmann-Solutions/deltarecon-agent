"""Build the pinned environment the worker of the OasisLMF adapter computes in.

    uv run python cores/oasislmf/build_environment.py

The adapter runs on the Python of this repository; the core at the states of the development
stretch needs Python 3.8, the libraries of its time and compiled programs, which it starts
through the shell. This script creates the environment ``environments/oasislmf-development``
(``environments/`` is ignored) with ``uv``: Python 3.8.20 and exactly the distributions of
``environment/development.lock``, each checked against its hash. ``environment/development.in``
says where the lock comes from. ``environment_build`` in ``cores/shared/`` does the work, for every
core alike, and says what the descriptor ``environment.json`` holds, which the adapter reads.

This script adds what the core needs beside the lock:

- the compiled programs, in the folder ``programs/`` of the environment. They come from the
  published wheel of release 1.15.0 of the core, which is the first state of the stretch. The
  wheel is fetched from the package index, checked by size and SHA-256, and deleted again. Nothing
  else of it is kept: every state of the stretch runs with these programs, and no state with the
  Python code of the wheel. The descriptor names the release and the hash of the wheel, and the
  adapter names the hash in every release identity;
- a check that the environment holds no installed ``oasislmf``: the state under test is the only
  one a worker can import.

The programs are built for Linux on x86-64, and some distributions of the lock have no built file,
so the script stops on another system and without a C compiler, before it creates anything. An
environment that exists is left alone when its descriptor names the present lock, release and
wheel; ``--rebuild`` replaces it.
"""
from __future__ import annotations

import hashlib
import http.client
import os
import platform
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import environment_build

LOCK = Path(__file__).resolve().parent / "environment" / "development.lock"
ENVIRONMENTS = Path(__file__).resolve().parents[2] / "environments"
PROGRAMS = "programs"  # the folder of the environment that holds the compiled programs
RELEASE = "1.15.0"
WHEEL_URL = ("https://files.pythonhosted.org/packages/9d/43/5f045523296dcb9420b8251065ad4251c0718740e1f2f84910c903ea27b5"
             "/oasislmf-1.15.0-py3-none-manylinux1_x86_64.whl")
WHEEL_BYTES = 48_915_420
WHEEL_SHA256 = "139e2110a2214ef14c6a2708e4519c73d8174e764923e91d3bca05cd1d9723f3"
COMPILED = b"\x7fELF"  # how a compiled program begins; the other files beside them are scripts


def require_machine() -> None:
    """The programs run on Linux on x86-64 alone; building the lock takes a C compiler."""
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        environment_build.fail("the compiled programs of the core run on Linux on x86-64 only, not on "
                               f"{platform.system()} on {platform.machine()}")
    compiler = os.environ.get("CC", "cc").split()[:1]
    if not compiler or shutil.which(compiler[0]) is None:
        environment_build.fail("there is no C compiler (cc), and some distributions of the lock are built from "
                               "source; install one, or name yours in the variable CC")


def fetch_wheel(path: Path) -> None:
    """Write the wheel of the release to ``path``. Stops the script unless it is the pinned one."""
    digest, size = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(WHEEL_URL, timeout=60) as answer, path.open("wb") as stream:
            while size <= WHEEL_BYTES and (part := answer.read(1 << 20)):
                stream.write(part)
                digest.update(part)
                size += len(part)
    except (OSError, http.client.HTTPException) as error:
        environment_build.fail(f"{WHEEL_URL} cannot be fetched: {error}")
    if (size, digest.hexdigest()) != (WHEEL_BYTES, WHEEL_SHA256):
        environment_build.fail(f"{WHEEL_URL} is not the wheel this script names: it has {size} bytes and the SHA-256 "
                               f"{digest.hexdigest()}, not {WHEEL_BYTES} bytes and {WHEEL_SHA256}")


def add_programs(folder: Path, interpreter: Path) -> None:
    """Put the compiled programs of the release into the environment ``folder``, and hold that no
    ``oasislmf`` is installed there."""
    # Isolated: the folder the script is called in is on no path, so a folder of that name in it is not found.
    found = environment_build.run(str(interpreter), "-I", "-c",
                                  "import importlib.util; print(importlib.util.find_spec('oasislmf'))")
    if found.strip() != "None":
        environment_build.fail(f"the environment holds an installed oasislmf ({found.strip()}); a worker would find "
                               "it beside the state under test")
    programs = folder / PROGRAMS
    programs.mkdir()
    print(f"fetching the programs of release {RELEASE}")
    with tempfile.TemporaryDirectory(prefix="oasislmf-wheel-") as scratch:
        wheel = Path(scratch) / "release.whl"
        fetch_wheel(wheel)
        with zipfile.ZipFile(wheel) as archive:
            for member in archive.namelist():
                parent, _, name = member.rpartition("/")
                if parent.endswith(".data/scripts") and (content := archive.read(member)).startswith(COMPILED):
                    (programs / name).write_bytes(content)
                    (programs / name).chmod(0o755)
    if not any(programs.iterdir()):
        environment_build.fail(f"{WHEEL_URL} holds no compiled program")


PINNED = environment_build.Pinned(
    name="oasislmf-development", python="3.8.20",
    modules=("numpy", "pandas", "numba", "llvmlite", "numexpr"), lock=LOCK,
    cut_off="2021-02-28T00:00:00Z",  # the end of the cut-off date, as in development.in
    further={"release": RELEASE, "wheel_sha256": WHEEL_SHA256}, require=require_machine, finish=add_programs)


def main(argv: list[str] | None = None) -> int:
    return environment_build.main(argv, core="OasisLMF", pinned=PINNED, environments=ENVIRONMENTS)


if __name__ == "__main__":
    sys.exit(main())
