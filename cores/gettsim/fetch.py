"""Make the clipped clone of the GETTSIM core that the adapter reads.

    uv run python cores/gettsim/fetch.py [--repositories FOLDER]

The core is not part of this repository. This script makes ``repositories/gettsim``
(``repositories/`` is ignored) as a clipped clone: it ends at ``LAST_STATE``, the last state of
the development stretch, and holds that state and its ancestors with every file, nothing later
and no remote. The development stretch is the first-parent chain from ``FIRST_STATE`` to
``LAST_STATE``, both included: 36 states, 35 revisions. A run of any of these states needs no
network: the adapter reads the clone with lazy fetching switched off.

``clone_fetch`` in ``cores/shared/`` does the work, for every core alike, and says how: how the
clone is fetched, when it is right (``problem``), and that any other folder named ``gettsim`` is
never deleted, replaced or fetched into. This is the clone that
``uv run python cases/clip_clones.py gettsim`` makes from the cut rule, and each script accepts
the result of the other. This script uses the standard library and that module, and imports
nothing from ``cases/``; the tests of the cut rule compare its constants with the rule.
"""
from __future__ import annotations

import sys
from pathlib import Path

SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import clone_fetch

REPOSITORY_URL = "https://github.com/ttsim-dev/gettsim"
CLONE_NAME = "gettsim"
FIRST_STATE = "1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3"
LAST_STATE = "a915aaed9539b6090d61d357af70584210e50d57"
REPOSITORIES = Path(__file__).resolve().parents[2] / "repositories"
problem = clone_fetch.problem  # when the clone is right; the tests hold it against the clip script's


def main(argv: list[str] | None = None) -> int:
    return clone_fetch.main(argv, core="GETTSIM", repositories=REPOSITORIES, name=CLONE_NAME,
                            repository=REPOSITORY_URL, last=LAST_STATE)


if __name__ == "__main__":
    sys.exit(main())
