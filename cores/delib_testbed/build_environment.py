"""Build the pinned environment the worker of the delib-testbed adapter computes in.

    uv run python cores/delib_testbed/build_environment.py

The adapter runs on the Python of this repository; the core needs Python 3.12 and the libraries its own
lock names. This script creates the environment ``environments/delib-testbed-development``
(``environments/`` is ignored) with ``uv``: Python 3.12.13 and exactly the distributions of
``environment/development.lock``, each checked against its hash. ``environment/development.in`` says where
the lock comes from. ``environment_build`` in ``cores/shared/`` does the work, for every core alike, and
says what the descriptor ``environment.json`` holds, which the adapter reads.

This script adds the model points of the development stretch, in the folder ``points/`` of the
environment, one table per product: the stock without the points the stretch leaves out, see
``delib_testbed_points``. The descriptor names their digest, and the adapter names it in every release
identity. An environment that exists is left alone when its descriptor names the present lock and the
present points; ``--rebuild`` replaces it.
"""
from __future__ import annotations

import sys
from pathlib import Path

SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import delib_testbed_points
import environment_build

LOCK = Path(__file__).resolve().parent / "environment" / "development.lock"
ENVIRONMENTS = Path(__file__).resolve().parents[2] / "environments"
STRETCH = "development"


def pinned() -> environment_build.Pinned:
    points = delib_testbed_points.of_stretch(STRETCH)

    def add_points(folder: Path, interpreter: Path) -> None:
        (folder / "points").mkdir()
        for name, content in points.items():
            (folder / "points" / name).write_bytes(content)

    return environment_build.Pinned(
        name=f"delib-testbed-{STRETCH}", python="3.12.13", modules=("modelx", "numpy", "pandas"), lock=LOCK,
        cut_off="2026-11-28T00:00:00Z",  # the end of the day of the last state, as in development.in
        further={"points_sha256": delib_testbed_points.digest(points)}, finish=add_points)


def main(argv: list[str] | None = None) -> int:
    return environment_build.main(argv, core="delib-testbed", pinned=pinned(), environments=ENVIRONMENTS)


if __name__ == "__main__":
    sys.exit(main())
