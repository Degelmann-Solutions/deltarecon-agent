"""Make the clipped clone of the OasisLMF core that the adapter reads.

    uv run python cores/oasislmf/fetch.py [--repositories FOLDER]

The core is not part of this repository. This script makes ``repositories/oasislmf``
(``repositories/`` is ignored) as a clipped clone: it ends at ``LAST_STATE``, the last state of
the development stretch, and holds that state and its ancestors with every file, nothing later
and no remote. The development stretch is the first-parent chain from ``FIRST_STATE`` to
``LAST_STATE``, both included: 101 states, 100 revisions. A run of any of these states needs no
network: the adapter reads the clone with lazy fetching switched off.

``clone_fetch`` in ``cores/shared/`` does the work, for every core alike, and says how: how the
clone is fetched, when it is right (``problem``), and that any other folder named ``oasislmf`` is
never deleted, replaced or fetched into. This is the clone that
``uv run python cases/clip_clones.py oasislmf`` makes from the cut rule, and each script accepts
the result of the other. This script uses the standard library and that module, and imports
nothing from ``cases/``; the tests of the adapter compare its constants with the cut rule.
"""
from __future__ import annotations

import sys
from pathlib import Path

SHARED = str(Path(__file__).resolve().parents[1] / "shared")
if SHARED not in sys.path:
    sys.path.append(SHARED)

import clone_fetch

REPOSITORY_URL = "https://github.com/OasisLMF/OasisLMF"
CLONE_NAME = "oasislmf"
FIRST_STATE = "75b1b6bc260c21056d6d03cd0f0b5a0bd34b711b"
LAST_STATE = "1153de88863b2356a900e1249681a5feb086fc61"
REPOSITORIES = Path(__file__).resolve().parents[2] / "repositories"
problem = clone_fetch.problem  # when the clone is right; the tests hold it against the clip script's


def main(argv: list[str] | None = None) -> int:
    return clone_fetch.main(argv, core="OasisLMF", repositories=REPOSITORIES, name=CLONE_NAME,
                            repository=REPOSITORY_URL, last=LAST_STATE)


if __name__ == "__main__":
    sys.exit(main())
