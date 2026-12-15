"""Build the pinned environment the worker of the GETTSIM adapter computes in.

    uv run python cores/gettsim/build_environment.py

The adapter runs on the Python of this repository; the core at the states of the development
stretch needs Python 3.8 and the libraries of its time. This script creates the environment
``environments/gettsim-development`` (``environments/`` is ignored) with ``uv``: Python 3.8.20
and exactly the distributions of ``environment/development.lock``, each checked against its
hash. ``environment/development.in`` says where the lock comes from: a cut-off date and one
exception.

It then asks the new interpreter for the versions it imports and writes the descriptor
``environment.json`` into the environment:

- ``name``: the name of the environment;
- ``interpreter``: the interpreter, relative to the environment folder;
- ``python``: its version;
- ``modules``: the version of each module that takes part in a calculation, by import name;
- ``lock_sha256``: the hash of the lock the environment was built from.

The adapter names ``python``, ``modules`` and the first 12 digits of ``lock_sha256`` in the
``engine_version`` reference of a release identity, and a run ends with an error when its worker
imports other versions. An environment
that exists is left alone when its descriptor names the present lock; ``--rebuild`` replaces it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "gettsim-development"
PYTHON = "3.8.20"
# The end of the cut-off date and of the day the one exception was published, as in development.in.
CUT_OFF = "2020-11-13T00:00:00Z"
EXCEPTION = "pyyaml=2021-01-21T00:00:00Z"
# The modules whose versions a release identity names: those that take part in a calculation.
MODULES = ("pandas", "numpy", "networkx", "yaml")
DESCRIPTOR = "environment.json"
LOCK = Path(__file__).resolve().parent / "environment" / "development.lock"
ENVIRONMENTS = Path(__file__).resolve().parents[2] / "environments"

# What the new interpreter is asked: its version, the version of each module, and whether the
# YAML loader the core uses is there.
QUESTION = """
import importlib, json, platform, sys
modules = {name: importlib.import_module(name).__version__ for name in sys.argv[1:]}
import yaml
print(json.dumps({"python": platform.python_version(), "modules": modules, "c_loader": hasattr(yaml, "CLoader")}))
"""


def run(*command: str) -> str:
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"error: {' '.join(command)} failed:\n{(done.stderr or done.stdout).strip()}")
    return done.stdout


def build(environments: Path, rebuild: bool) -> Path:
    folder = environments / NAME
    lock_hash = hashlib.sha256(LOCK.read_bytes()).hexdigest()
    descriptor = folder / DESCRIPTOR
    if folder.exists() and not rebuild:
        try:
            built_from = json.loads(descriptor.read_text("utf-8"))["lock_sha256"]
        except (OSError, ValueError, KeyError):
            built_from = None
        if built_from == lock_hash:
            print(f"up to date: {folder}")
            return folder
        raise SystemExit(f"error: {folder} exists and was not built from the present lock; "
                         "replace it with --rebuild")
    if folder.exists():
        shutil.rmtree(folder)
    environments.mkdir(parents=True, exist_ok=True)
    print(f"creating {folder} with Python {PYTHON}")
    run("uv", "venv", "--no-project", "--python", PYTHON, str(folder))
    interpreter = folder / "bin" / "python"
    # The two times also date the tools a distribution without a built file is built with.
    run("uv", "pip", "sync", "--python", str(interpreter), "--require-hashes", "--exclude-newer", CUT_OFF,
        "--exclude-newer-package", EXCEPTION, str(LOCK))
    answer = json.loads(run(str(interpreter), "-s", "-c", QUESTION, *MODULES))
    if answer["python"] != PYTHON:
        raise SystemExit(f"error: the environment runs Python {answer['python']}, not {PYTHON}")
    if not answer["c_loader"]:
        raise SystemExit("error: the YAML library of the environment has no CLoader, which the core reads "
                         "its parameter files with")
    document = {"name": NAME, "interpreter": "bin/python", "python": answer["python"],
                "modules": answer["modules"], "lock_sha256": lock_hash}
    descriptor.write_text(json.dumps(document, indent=2) + "\n", "utf-8")
    versions = ", ".join(f"{name} {version}" for name, version in answer["modules"].items())
    print(f"built: Python {answer['python']}, {versions}")
    print(f"descriptor: {descriptor}")
    return folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the pinned environment of the GETTSIM adapter.")
    parser.add_argument("--environments", type=Path, default=ENVIRONMENTS,
                        help="the folder that receives the environment (default: environments/ of this repository)")
    parser.add_argument("--rebuild", action="store_true", help="replace an environment that exists")
    arguments = parser.parse_args(argv)
    build(arguments.environments, arguments.rebuild)
    return 0


if __name__ == "__main__":
    sys.exit(main())
