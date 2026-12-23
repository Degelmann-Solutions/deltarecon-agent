"""Make the clipped clone of each core under ``repositories/``.

    uv run python cases/clip_clones.py [core ...] [--rule FILE] [--repositories FOLDER]

A clipped clone ends at the last state of the development stretch of its core, as the cut rule
``cut_rule.toml`` beside this script names it. It holds that state and its ancestors with every
file, nothing later and no remote, so that a session that reads it cannot see the held-back
history by accident, and it loads no commit from the repository of the core when a hash is
named. For every core of the rule, or only for the cores named, the script makes the clone
``<FOLDER>/<core>``: it fetches the last development state from the repository the rule names
into a new empty repository in a temporary folder beside it, without tags, as the one branch
``development``, puts ``HEAD`` on that branch, checks the result and only then renames the
folder. A fetch that fails leaves nothing under the name of the core.

A clipped clone is right when every commit in its object store, reachable or not and those of
its alternates included, is the last development state or one of its ancestors, and when it
has exactly one ref, ``refs/heads/development`` at that state, with ``HEAD`` on it, has no
remote and no alternates, is not shallow, and holds every object of its history without lazy
fetching. A right clone that exists is accepted without network. The fetch script of an adapter,
``cores/<core>/fetch.py``, makes the same clone for its core, and each script accepts the result
of the other. Any other folder under the name of a core is never deleted, replaced or fetched
into: the script names what is wrong with it and stops.

``case_clones.py`` beside this script makes its clones, which end at the last state of a case,
with the functions of this one: a ``Kind`` names what differs. The full clones, which the full
check of the rule reads, are not made here: they lie outside the working tree, see the README.
An error goes to standard error as a line that starts with ``error:``, and the exit status is
not 0. The script uses the standard library, the ``git`` command and ``cut_rule.py`` beside it,
and imports nothing from ``cores/``.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cut_rule

RULE = cut_rule.RULE
REPOSITORIES = cut_rule.REPOSITORIES


@dataclass(frozen=True)
class Kind:
    """A kind of clone that ends at one state: what it is called, its one branch, and what the state
    it ends at is called."""

    name: str
    branch: str
    last: str


CLIPPED = Kind("clipped clone", "refs/heads/development", "the last development state")


def text(done) -> str:
    return done.stdout.decode("utf-8", "replace")


def local_remotes(clone: Path) -> list[str]:
    """The remotes the configuration of the clone itself names."""
    done = cut_rule.git(clone, "config", "--local", "--name-only", "--get-regexp", r"^remote\..+\.", check=False)
    names = [key.removeprefix("remote.").rpartition(".")[0] for key in text(done).splitlines()]
    return list(dict.fromkeys(names))


def promisor_remotes(clone: Path) -> list[str]:
    """The remotes the clone fetches missing objects from: it is a partial clone when there is one."""
    found = []
    listed = cut_rule.git(clone, "config", "--local", "--get-regexp",
                          r"^(extensions\.partialclone|remote\..+\.promisor)$", check=False)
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
    git_dir = Path(text(cut_rule.git(clone, "rev-parse", "--absolute-git-dir")).strip())
    try:
        written = (git_dir / "objects" / "info" / "alternates").read_text("utf-8", "replace")
    except FileNotFoundError:
        return []
    return [line.strip() for line in written.splitlines() if line.strip() and not line.startswith("#")]


def problem(clone: Path, last: str, kind: Kind = CLIPPED) -> str | None:
    """What keeps the folder ``clone`` from being a right clone of ``kind`` that ends at ``last``, or
    None. Reads the clone only, without network."""
    try:
        cut_rule.require_own_git_folder(clone)
    except SystemExit as refused:
        return str(refused.code).removeprefix("error: ")
    git = cut_rule.git
    if git(clone, "rev-parse", "--is-shallow-repository").stdout.strip() != b"false":
        return "its history is cut off (a shallow clone)"
    promisors = promisor_remotes(clone)
    if promisors:
        return f"it is a partial clone, which fetches missing objects from its remote {', '.join(promisors)}"
    alternates = alternate_entries(clone)
    if alternates:
        return f"it borrows objects from {', '.join(alternates)} (alternates)"
    remotes = local_remotes(clone)
    if remotes:
        return f"it has the {'remote' if len(remotes) == 1 else 'remotes'} {', '.join(remotes)}"
    refs = [line.partition(" ") for line in text(git(clone, "for-each-ref", "--format=%(refname) %(objectname)"))
            .splitlines()]
    others = [name for name, _, _ in refs if name != kind.branch]
    if others:
        named = ", ".join(others[:3]) + (f" and {len(others) - 3} more" if len(others) > 3 else "")
        return f"it has the {'ref' if len(others) == 1 else 'refs'} {named} besides {kind.branch}"
    if not refs:
        return f"it has no ref {kind.branch}"
    if refs[0][2] != last:
        return f"its ref {kind.branch} is not at {kind.last} {last}"
    head = git(clone, "symbolic-ref", "--quiet", "HEAD", check=False)
    if head.returncode or text(head).strip() != kind.branch:
        return f"its HEAD is not on {kind.branch}"
    complete = git(clone, "--no-replace-objects", "rev-list", "--objects", "--quiet", last, check=False)
    if complete.returncode:
        return f"it lacks objects of its history; Git says:\n{complete.stderr.decode('utf-8', 'replace').strip()}"
    later = cut_rule.later_commits(clone, last)
    if later:
        return (f"it holds history after {kind.last}: {cut_rule.plural(later, 'commit')} that "
                f"{'is' if later == 1 else 'are'} neither that state nor one of its ancestors")
    return None


def is_there(clone: Path, name: str, last: str, kind: Kind = CLIPPED) -> bool:
    """Whether the clone of the core ``name`` is there and right. Any other folder in its place stays
    as it is and stops the script."""
    if not os.path.lexists(clone):
        return False
    reason = problem(clone, last, kind)
    if reason is not None:
        cut_rule.fail(f"{clone} is no {kind.name} of {name} and stays as it is; move it away and run the script "
                      f"again. What is wrong: {reason}")
    return True


def make(clone: Path, name: str, last: str, repository: str, kind: Kind = CLIPPED) -> None:
    """Make ``clone``, which is not there, from ``repository``: in a temporary folder beside it, renamed
    once it is right."""
    folder = clone.parent
    try:
        folder.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix=f".{clone.name}-", suffix=".clipping", dir=folder))
    except OSError as error:
        cut_rule.fail(f"no folder can be made in {folder}: {error.strerror or error}")
    try:
        building = scratch / clone.name  # made with the permissions a new folder gets, unlike the scratch folder
        building.mkdir()
        # The branch is set as HEAD after the fetch: Git refuses to fetch into the branch HEAD is on.
        cut_rule.git(building, "init", "--quiet", "--initial-branch=main")
        fetched = cut_rule.git(building, "fetch", "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no",
                               "--no-auto-maintenance", repository, f"{last}:{kind.branch}", check=False)
        if fetched.returncode:
            cut_rule.fail(f"{last} cannot be fetched from {repository}; nothing is left at {clone}. Git says:\n"
                          f"{fetched.stderr.decode('utf-8', 'replace').strip()}")
        cut_rule.git(building, "symbolic-ref", "HEAD", kind.branch)
        reason = problem(building, last, kind)
        if reason is not None:
            cut_rule.fail(f"the clone fetched for {name} is no {kind.name}; nothing is left at {clone}. "
                          f"What is wrong: {reason}")
        if os.path.lexists(clone):  # a rename would replace an empty folder without a word
            cut_rule.fail(f"{clone} appeared during the fetch and stays as it is; the fetched clone is deleted")
        os.rename(building, clone)
    finally:
        shutil.rmtree(scratch)


def clip(name: str, core: dict, repositories: Path) -> str:
    """Make the clipped clone of one core, or accept the one that is there; the line that reports it."""
    clone, last, repository = repositories / name, core["development"]["last"], core["repository"]
    if is_there(clone, name, last):
        return f"{name}: {clone} is a clipped clone that ends at {last}; it stays as it is"
    print(f"{name}: fetching {last} and its history from {repository}", flush=True)
    make(clone, name, last, repository)
    return f"{name}: made {clone}, a clipped clone that ends at {last}, the last state of the development stretch"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Make the clipped clone of each core: it ends at the last state of the development stretch.")
    parser.add_argument("cores", nargs="*", metavar="core", help="clip only these cores (default: every core of the rule)")
    parser.add_argument("--rule", type=Path, default=RULE, help="the rule (default: cut_rule.toml beside this script)")
    parser.add_argument("--repositories", type=Path, default=REPOSITORIES,
                        help="the folder that receives a clone per core (default: repositories/ of this repository)")
    arguments = parser.parse_args(argv)
    cores = cut_rule.load_rule(arguments.rule)
    names = list(dict.fromkeys(arguments.cores)) or list(cores)
    for name in names:
        if name not in cores:
            cut_rule.fail(f"the rule names no core {name}; it names {', '.join(cores)}")
    for name in names:
        print(clip(name, cores[name], arguments.repositories), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
