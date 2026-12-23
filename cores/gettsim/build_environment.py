"""Build the pinned environment the worker of the GETTSIM adapter computes in.

    uv run python cores/gettsim/build_environment.py

The adapter runs on the Python of this repository; the core at the states of the development
stretch needs Python 3.8 and the libraries of its time. This script creates the environment
``environments/gettsim-development`` (``environments/`` is ignored) with ``uv``: Python 3.8.20
and exactly the distributions of ``environment/development.lock``, each checked against its
hash. ``environment/development.in`` says where the lock comes from: a cut-off date and one
exception.

``environment_build`` in ``cores/shared/`` does the work, for every core alike, and says what the
descriptor ``environment.json`` holds, which the adapter reads. This script adds one check: the
YAML library has the loader the core reads its parameter files with. An environment that exists
is left alone when its descriptor names the present lock; ``--rebuild`` replaces it.
"""
from __future__ import annotations

import sys
from pathlib import Path

SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import environment_build

LOCK = Path(__file__).resolve().parent / "environment" / "development.lock"
ENVIRONMENTS = Path(__file__).resolve().parents[2] / "environments"


def require_c_loader(folder: Path, interpreter: Path) -> None:
    """The core reads its parameter files with ``yaml.CLoader``, which a build without libyaml lacks."""
    answer = environment_build.run(str(interpreter), "-s", "-c", "import yaml; print(hasattr(yaml, 'CLoader'))")
    if answer.strip() != "True":
        environment_build.fail("the YAML library of the environment has no CLoader, which the core reads its "
                               "parameter files with")


PINNED = environment_build.Pinned(
    name="gettsim-development", python="3.8.20",
    modules=("pandas", "numpy", "networkx", "yaml"), lock=LOCK,
    # The end of the cut-off date and of the day the one exception was published, as in development.in.
    cut_off="2020-11-13T00:00:00Z", exceptions=("pyyaml=2021-01-21T00:00:00Z",), finish=require_c_loader)


def main(argv: list[str] | None = None) -> int:
    return environment_build.main(argv, core="GETTSIM", pinned=PINNED, environments=ENVIRONMENTS)


if __name__ == "__main__":
    sys.exit(main())
