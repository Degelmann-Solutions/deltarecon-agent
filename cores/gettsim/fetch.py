"""Fetch the clone of the GETTSIM core that the adapter reads.

    uv run python cores/gettsim/fetch.py

The core is not part of this repository. This script clones it into ``repositories/gettsim``
(``repositories/`` is ignored) without a working tree and without file contents, and then
fetches the content of every file of every state of the development stretch in one request.
Afterwards a run of any of these states needs no network: the adapter reads the clone with
lazy fetching switched off.

The development stretch is the first-parent line from ``FIRST_STATE`` to ``LAST_STATE``,
both included: 36 states, 35 revisions. A clone that exists already is completed, not
replaced. A folder that exists and has no Git folder of its own is refused before anything is
fetched, and so is a clone whose history is cut off (a shallow clone). The script uses the
standard library and the ``git`` command.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPOSITORY_URL = "https://github.com/ttsim-dev/gettsim"
CLONE_NAME = "gettsim"
FIRST_STATE = "1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3"
LAST_STATE = "a915aaed9539b6090d61d357af70584210e50d57"
REPOSITORIES = Path(__file__).resolve().parents[2] / "repositories"


def git(clone: Path | None, *arguments: str, stdin: bytes | None = None, lazy: bool = False,
        check: bool = True) -> subprocess.CompletedProcess:
    """Run ``git``, inside ``clone`` when one is given. Missing file contents are fetched on
    demand only with ``lazy``."""
    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    if not lazy:
        environment["GIT_NO_LAZY_FETCH"] = "1"
    command = ["git", *(["-C", str(clone)] if clone is not None else []), *arguments]
    done = subprocess.run(command, input=stdin, capture_output=True, env=environment)
    if check and done.returncode:
        raise SystemExit(f"error: {' '.join(command)} failed:\n{done.stderr.decode('utf-8', 'replace').strip()}")
    return done


def require_own_git_folder(clone: Path) -> None:
    """Refuse a folder that is no repository of its own. Inside such a folder Git acts on the
    repository of a folder above, which here is this repository; so the check comes before any
    command that fetches or writes."""
    if (clone / ".git").exists():
        own = clone / ".git"
    elif (clone / "HEAD").is_file() and (clone / "objects").is_dir():
        own = clone
    else:
        raise SystemExit(f"error: {clone} exists and has no Git folder of its own; it is no clone")
    found = git(clone, "rev-parse", "--absolute-git-dir", check=False)
    if found.returncode or Path(found.stdout.decode("utf-8", "replace").strip()).resolve() != own.resolve():
        raise SystemExit(f"error: the Git folder of {clone} cannot be read; it is no clone")


def has_commit(clone: Path, revision: str) -> bool:
    return git(clone, "cat-file", "-e", f"{revision}^{{commit}}", check=False).returncode == 0


def states(clone: Path, first: str, last: str) -> list[str]:
    """The states of the stretch, oldest first: the first-parent line of ``last`` back to ``first``."""
    line = git(clone, "rev-list", "--first-parent", last).stdout.decode("ascii").split()
    if first not in line:
        raise SystemExit(f"error: {first} does not lie on the first-parent line of {last}")
    return line[:line.index(first) + 1][::-1]


def blobs(clone: Path, revisions: list[str]) -> list[str]:
    """The object id of every file of every tree of ``revisions``, each once."""
    found: dict[str, None] = {}
    for revision in revisions:
        listing = git(clone, "ls-tree", "-r", "-z", revision).stdout
        for entry in listing.split(b"\0"):
            if entry:
                _mode, kind, object_id = entry.split(b"\t", 1)[0].decode("ascii").split(" ")
                if kind == "blob":
                    found[object_id] = None
    return list(found)


def missing(clone: Path, object_ids: list[str]) -> list[str]:
    """The object ids the clone does not hold."""
    answer = git(clone, "cat-file", "--batch-check", stdin="\n".join(object_ids).encode("ascii") + b"\n").stdout
    return [line.split()[0] for line in answer.decode("ascii").splitlines() if line.endswith(" missing")]


def fetch(repositories: Path) -> None:
    first, last = FIRST_STATE, LAST_STATE
    clone = repositories / CLONE_NAME
    if not clone.exists():
        repositories.mkdir(parents=True, exist_ok=True)
        print(f"cloning {REPOSITORY_URL} into {clone} (history and trees, no file contents)")
        git(None, "clone", "--filter=blob:none", "--no-checkout", REPOSITORY_URL, str(clone), lazy=True)
    else:
        require_own_git_folder(clone)
    if git(clone, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true":
        raise SystemExit(f"error: the history of {clone} is cut off (a shallow clone); complete it with: "
                         f"git -C {clone} fetch --unshallow")
    if not (has_commit(clone, first) and has_commit(clone, last)):
        print("fetching the history")
        git(clone, "fetch", "--filter=blob:none", "origin", lazy=True)
    for revision in (first, last):
        if not has_commit(clone, revision):
            raise SystemExit(f"error: {clone} holds no commit {revision}")
    stretch = states(clone, first, last)
    wanted = blobs(clone, stretch)
    absent = missing(clone, wanted)
    print(f"{len(stretch)} states, {len(wanted)} files, {len(absent)} of them not in the clone")
    if absent:
        # The request Git itself sends for a file a partial clone lacks, for all of them at once.
        git(clone, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin", "--no-tags",
            "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin",
            stdin="\n".join(absent).encode("ascii") + b"\n", lazy=True)
        absent = missing(clone, wanted)
        if absent:
            raise SystemExit(f"error: {len(absent)} files are still not in the clone, for example {absent[0]}")
    print(f"complete: {clone} holds every file of the {len(stretch)} states from {first[:7]} to {last[:7]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch the clone of the GETTSIM core with every file of the development stretch.")
    parser.add_argument("--repositories", type=Path, default=REPOSITORIES,
                        help="the folder that receives the clone (default: repositories/ of this repository)")
    arguments = parser.parse_args(argv)
    fetch(arguments.repositories)
    return 0


if __name__ == "__main__":
    sys.exit(main())
