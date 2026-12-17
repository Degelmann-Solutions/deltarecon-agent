"""Make the clipped clone of the GETTSIM core that the adapter reads.

    uv run python cores/gettsim/fetch.py [--repositories FOLDER]

The core is not part of this repository. This script makes ``repositories/gettsim``
(``repositories/`` is ignored) as a clipped clone: it ends at ``LAST_STATE``, the last state of
the development stretch, and holds that state and its ancestors with every file, nothing later
and no remote. The development stretch is the first-parent chain from ``FIRST_STATE`` to
``LAST_STATE``, both included: 36 states, 35 revisions. A run of any of these states needs no
network: the adapter reads the clone with lazy fetching switched off.

The script fetches ``LAST_STATE`` from ``REPOSITORY_URL`` into a new empty repository in a
temporary folder beside the clone, without tags, as the one branch ``development``, puts
``HEAD`` on that branch, checks the result and only then renames the folder. A fetch that fails
leaves nothing under the name ``gettsim``. ``problem`` says when a clipped clone is right.

This is the clone that ``uv run python cases/clip_clones.py gettsim`` makes from the cut rule,
and each script accepts the result of the other. A right clone that exists is accepted without
network. Any other folder named ``gettsim`` is never deleted, replaced or fetched into: the
script names what is wrong with it and stops. The script uses the standard library and the
``git`` command and imports nothing from ``cases/``; the tests of the cut rule compare its
constants with the rule.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NoReturn

REPOSITORY_URL = "https://github.com/ttsim-dev/gettsim"
CLONE_NAME = "gettsim"
FIRST_STATE = "1f11c71fc0f63f6160fbae065bb7bd73c6a6aaa3"
LAST_STATE = "a915aaed9539b6090d61d357af70584210e50d57"
REPOSITORIES = Path(__file__).resolve().parents[2] / "repositories"
BRANCH = "refs/heads/development"
# Variables that point Git to a repository other than the one it finds in the clone.
LOCATING = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_DISCOVERY_ACROSS_FILESYSTEM")


def fail(message: str) -> NoReturn:
    raise SystemExit(f"error: {message}")


def git(clone: Path, *arguments: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run ``git`` in ``clone``: no lazy fetch of missing objects, no prompt, no search for a
    repository above ``clone``, and no repository named by the environment."""
    environment = {key: value for key, value in os.environ.items() if key not in LOCATING}
    environment.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
                       GIT_CEILING_DIRECTORIES=str(clone.resolve().parent))
    command = ["git", "-C", str(clone), *arguments]
    done = subprocess.run(command, capture_output=True, env=environment)
    if check and done.returncode:
        fail(f"{' '.join(command)} failed:\n{done.stderr.decode('utf-8', 'replace').strip()}")
    return done


def text(done: subprocess.CompletedProcess) -> str:
    return done.stdout.decode("utf-8", "replace")


def said(done: subprocess.CompletedProcess) -> str:
    return done.stderr.decode("utf-8", "replace").strip()


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def own_git_folder_problem(clone: Path) -> str | None:
    """What keeps ``clone`` from being a repository of its own, or None. Inside such a folder Git
    would act on the repository of a folder above, so the check comes before any other command."""
    if (clone / ".git").exists():
        own = clone / ".git"
    elif (clone / "HEAD").is_file() and (clone / "objects").is_dir():
        own = clone
    else:
        return f"{clone} exists and has no Git folder of its own; it is no clone"
    found = git(clone, "rev-parse", "--absolute-git-dir", check=False)
    if found.returncode:
        return f"the Git folder of {clone} cannot be read; Git says:\n{said(found)}"
    if Path(text(found).strip()).resolve() != own.resolve():
        return f"{clone} exists and has no Git folder of its own; it is no clone"
    return None


def later_commits(clone: Path, last: str) -> int:
    """The number of commits in the object store of ``clone`` that are neither ``last`` nor one
    of its ancestors: reachable or not, those of its alternates included, replace references not
    followed."""
    listed = text(git(clone, "--no-replace-objects", "cat-file", "--batch-all-objects", "--unordered",
                      "--batch-check=%(objecttype) %(objectname)")).splitlines()
    commits = {line.partition(" ")[2] for line in listed if line.startswith("commit ")}
    return len(commits.difference(text(git(clone, "--no-replace-objects", "rev-list", last)).split()))


def promisor_remotes(clone: Path) -> list[str]:
    """The remotes the clone fetches missing objects from: it is a partial clone when there is one."""
    found = []
    listed = git(clone, "config", "--local", "--get-regexp", r"^(extensions\.partialclone|remote\..+\.promisor)$",
                 check=False)
    for line in text(listed).splitlines():
        key, _, value = line.partition(" ")
        if key == "extensions.partialclone":
            found.append(value)
        elif value.lower() not in ("false", "no", "off", "0"):
            found.append(key.removeprefix("remote.").removesuffix(".promisor"))
    return list(dict.fromkeys(found))


def alternate_entries(clone: Path) -> list[str]:
    """The entries of the alternates file of the clone, read as written: ``git count-objects``
    drops an entry whose folder is missing."""
    git_dir = Path(text(git(clone, "rev-parse", "--absolute-git-dir")).strip())
    try:
        written = (git_dir / "objects" / "info" / "alternates").read_text("utf-8", "replace")
    except FileNotFoundError:
        return []
    return [line.strip() for line in written.splitlines() if line.strip() and not line.startswith("#")]


def problem(clone: Path, last: str) -> str | None:
    """What keeps the folder ``clone`` from being a right clipped clone that ends at ``last``, or
    None. Right is a clone of its own, not shallow and not partial, with no alternates and no
    remote, with the one ref ``refs/heads/development`` at ``last`` and ``HEAD`` on it, with every
    object of its history, and with no commit that is neither ``last`` nor one of its ancestors.
    Reads the clone only, without network."""
    reason = own_git_folder_problem(clone)
    if reason is not None:
        return reason
    if git(clone, "rev-parse", "--is-shallow-repository").stdout.strip() != b"false":
        return "its history is cut off (a shallow clone)"
    promisors = promisor_remotes(clone)
    if promisors:
        return f"it is a partial clone, which fetches missing objects from its remote {', '.join(promisors)}"
    alternates = alternate_entries(clone)
    if alternates:
        return f"it borrows objects from {', '.join(alternates)} (alternates)"
    keys = text(git(clone, "config", "--local", "--name-only", "--get-regexp", r"^remote\..+\.", check=False))
    remotes = list(dict.fromkeys(key.removeprefix("remote.").rpartition(".")[0] for key in keys.splitlines()))
    if remotes:
        return f"it has the {'remote' if len(remotes) == 1 else 'remotes'} {', '.join(remotes)}"
    refs = [line.partition(" ") for line in text(git(clone, "for-each-ref", "--format=%(refname) %(objectname)"))
            .splitlines()]
    others = [name for name, _, _ in refs if name != BRANCH]
    if others:
        named = ", ".join(others[:3]) + (f" and {len(others) - 3} more" if len(others) > 3 else "")
        return f"it has the {'ref' if len(others) == 1 else 'refs'} {named} besides {BRANCH}"
    if not refs:
        return f"it has no ref {BRANCH}"
    if refs[0][2] != last:
        return f"its ref {BRANCH} is not at the last development state {last}"
    head = git(clone, "symbolic-ref", "--quiet", "HEAD", check=False)
    if head.returncode or text(head).strip() != BRANCH:
        return f"its HEAD is not on {BRANCH}"
    complete = git(clone, "--no-replace-objects", "rev-list", "--objects", "--quiet", last, check=False)
    if complete.returncode:
        return f"it lacks objects of its history; Git says:\n{said(complete)}"
    later = later_commits(clone, last)
    if later:
        return (f"it holds history after the last development state: {plural(later, 'commit')} that "
                f"{'is' if later == 1 else 'are'} neither that state nor one of its ancestors")
    return None


def fetch(repositories: Path) -> str:
    """Make the clipped clone, or accept the one that is there; the line that reports it."""
    clone, last, repository, name = repositories / CLONE_NAME, LAST_STATE, REPOSITORY_URL, CLONE_NAME
    if os.path.lexists(clone):
        reason = problem(clone, last)
        if reason is not None:
            fail(f"{clone} is no clipped clone of {name} and stays as it is; move it away and run the script "
                 f"again. What is wrong: {reason}")
        return f"{name}: {clone} is a clipped clone that ends at {last}; it stays as it is"
    try:
        repositories.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix=f".{name}-", suffix=".clipping", dir=repositories))
    except OSError as error:
        fail(f"no folder can be made in {repositories}: {error.strerror or error}")
    try:
        building = scratch / name  # made with the permissions a new folder gets, unlike the scratch folder
        building.mkdir()
        # The branch is set as HEAD after the fetch: Git refuses to fetch into the branch HEAD is on.
        git(building, "init", "--quiet", "--initial-branch=main")
        print(f"{name}: fetching {last} and its history from {repository}", flush=True)
        fetched = git(building, "fetch", "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no",
                      "--no-auto-maintenance", repository, f"{last}:{BRANCH}", check=False)
        if fetched.returncode:
            fail(f"{last} cannot be fetched from {repository}; nothing is left at {clone}. Git says:\n{said(fetched)}")
        git(building, "symbolic-ref", "HEAD", BRANCH)
        reason = problem(building, last)
        if reason is not None:
            fail(f"the clone fetched for {name} is no clipped clone; nothing is left at {clone}. What is wrong: {reason}")
        if os.path.lexists(clone):  # a rename would replace an empty folder without a word
            fail(f"{clone} appeared during the fetch and stays as it is; the fetched clone is deleted")
        os.rename(building, clone)
    finally:
        shutil.rmtree(scratch)
    return f"{name}: made {clone}, a clipped clone that ends at {last}, the last state of the development stretch"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Make the clipped clone of the GETTSIM core: it ends at the last state of the development stretch.")
    parser.add_argument("--repositories", type=Path, default=REPOSITORIES,
                        help="the folder that receives the clone (default: repositories/ of this repository)")
    arguments = parser.parse_args(argv)
    print(fetch(arguments.repositories), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
