"""Build the pinned environment of a core: the body of ``cores/<core>/build_environment.py``.

An adapter runs on the Python of this repository; its core needs the Python and the libraries of
its time. The build script of the core says in a :class:`Pinned` what its environment is built
from, and :func:`main` creates ``environments/<name>`` (``environments/`` is ignored) with
``uv``: that Python and exactly the distributions of the lock, each checked against its hash.

:func:`build` then asks the new interpreter for the versions it imports, lets the script add and
check what its core needs beside the lock, and writes the descriptor ``environment.json`` into
the environment, last of all, so that a build that stops half-way leaves none:

- ``name``: the name of the environment;
- ``interpreter``: the interpreter, relative to the environment folder;
- ``python``: its version;
- ``modules``: the version of each module that takes part in a calculation, by import name;
- ``lock_sha256``: the hash of the lock the environment was built from;
- further members, where the script names some.

The adapter names ``python``, ``modules`` and the first 12 digits of each hash in the
``engine_version`` reference of a release identity, and a run ends with an error when its worker
imports other versions. An environment that exists is left alone when its descriptor names the
present lock and the further members; ``--rebuild`` replaces it. This module uses the standard
library and the ``uv`` command, and names no core.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

DESCRIPTOR = "environment.json"
# What the new interpreter is asked: its version and the version of each module.
QUESTION = """
import importlib, json, platform, sys
modules = {name: importlib.import_module(name).__version__ for name in sys.argv[1:]}
print(json.dumps({"python": platform.python_version(), "modules": modules}))
"""


@dataclass(frozen=True)
class Pinned:
    """What one pinned environment is built from."""

    name: str                           # the folder below the folder of the environments
    python: str
    modules: tuple[str, ...]            # those a release identity names: they take part in a calculation
    lock: Path                          # compiled with ``uv pip compile --generate-hashes``
    cut_off: str                        # no distribution published later, nor a tool one is built with
    exceptions: tuple[str, ...] = ()    # ``<distribution>=<time>``: the later time of one distribution
    further: Mapping[str, str] = field(default_factory=dict)  # further members of the descriptor
    # Called before anything is created or replaced: stops the script when the machine lacks what the
    # build needs. An environment that is accepted as it is needs nothing.
    require: Callable[[], None] = lambda: None
    # Called with the environment folder and its interpreter when the lock is installed: adds what the
    # core needs beside it, and stops the script when something is missing.
    finish: Callable[[Path, Path], None] = lambda folder, interpreter: None


def fail(message: str) -> NoReturn:
    raise SystemExit(f"error: {message}")


def run(*command: str) -> str:
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        fail(f"{' '.join(command)} failed:\n{(done.stderr or done.stdout).strip()}")
    return done.stdout


def differing(descriptor: Path, expected: Mapping[str, str]) -> list[str]:
    """The members of ``expected`` the descriptor does not name with their values; all of them when it
    cannot be read."""
    try:
        document = json.loads(descriptor.read_text("utf-8"))
        return [member for member, value in expected.items() if document.get(member) != value]
    except (OSError, ValueError, AttributeError):
        return list(expected)


def build(pinned: Pinned, environments: Path, rebuild: bool) -> Path:
    """Build the environment below ``environments``, or accept the one that is there; its folder."""
    folder = environments / pinned.name
    built_from = {"lock_sha256": hashlib.sha256(pinned.lock.read_bytes()).hexdigest(), **pinned.further}
    descriptor = folder / DESCRIPTOR
    if folder.exists() and not rebuild:
        other = differing(descriptor, built_from)
        if not other:
            print(f"up to date: {folder}")
            return folder
        source = "lock" if "lock_sha256" in other else other[0]
        fail(f"{folder} exists and was not built from the present {source}; replace it with --rebuild")
    pinned.require()
    if folder.exists():
        shutil.rmtree(folder)
    environments.mkdir(parents=True, exist_ok=True)
    print(f"creating {folder} with Python {pinned.python}")
    run("uv", "venv", "--no-project", "--python", pinned.python, str(folder))
    interpreter = folder / "bin" / "python"
    # The times also date the tools a distribution without a built file is built with.
    run("uv", "pip", "sync", "--python", str(interpreter), "--require-hashes", "--exclude-newer", pinned.cut_off,
        *(part for exception in pinned.exceptions for part in ("--exclude-newer-package", exception)),
        str(pinned.lock))
    answer = json.loads(run(str(interpreter), "-s", "-c", QUESTION, *pinned.modules))
    if answer["python"] != pinned.python:
        fail(f"the environment runs Python {answer['python']}, not {pinned.python}")
    pinned.finish(folder, interpreter)
    document = {"name": pinned.name, "interpreter": "bin/python", "python": answer["python"],
                "modules": answer["modules"], **built_from}
    descriptor.write_text(json.dumps(document, indent=2) + "\n", "utf-8")
    versions = ", ".join(f"{name} {version}" for name, version in answer["modules"].items())
    print(f"built: Python {answer['python']}, {versions}")
    print(f"descriptor: {descriptor}")
    return folder


def main(argv: list[str] | None, *, core: str, pinned: Pinned, environments: Path) -> int:
    """The command line of a build script: ``core`` is the name of the core in its help, ``environments``
    the folder that receives the environment without ``--environments``."""
    parser = argparse.ArgumentParser(description=f"Build the pinned environment of the {core} adapter.")
    parser.add_argument("--environments", type=Path, default=environments,
                        help="the folder that receives the environment (default: environments/ of this repository)")
    parser.add_argument("--rebuild", action="store_true", help="replace an environment that exists")
    arguments = parser.parse_args(argv)
    build(pinned, arguments.environments, arguments.rebuild)
    return 0
