"""Check the cut rule against the clones of the cores and print the sections it gives.

    uv run python cases/cut_rule.py [core ...] [--development] [--rule FILE] [--repositories FOLDER]

The rule, ``cut_rule.toml`` beside this script, names per core a repository, a target length and
three stretches, each by its first state, its last state and its number of revisions; its header
says what these terms mean. For every core this script reads the clone ``<FOLDER>/<core>`` and
checks, stopping at the first error:

- the clone is there, has a Git folder of its own, holds the whole history (no shallow clone)
  and holds every state the rule names;
- the first state of each stretch lies on the first-parent chain of its last state, and the
  chain from the one to the other has the number of revisions the rule expects;
- the stretches of a core follow one another: the first state of a stretch is the last state of
  the one before or descends from it, so no revision lies in two stretches;
- the sections of each stretch, derived from its number of revisions and the target length,
  cover every revision exactly once, each next to the one before, and their lengths differ by
  at most one.

It then prints, per stretch, every section with its revisions, its first and its last state,
and then every state, oldest first, numbered by the revisions before it. Hashes are printed in
full. With core names as arguments only these cores are checked.

The full check needs the full clones, which lie outside the working tree, in the folder
``deltarecon-cores-clones`` beside this repository: name it with ``--repositories``. The folder
``repositories/`` of this repository, the default, holds clipped clones only (see
``clip_clones.py``): each ends at the last state of the development stretch. On them
``--development`` checks the development stretch alone, its chain and its sections, and prints
it; the clone must be clipped, that is, hold no commit that is neither the last development
state nor one of its ancestors, reachable or not, its alternates included.

An error goes to standard error as a line that starts with ``error:``, and the exit status is
not 0. The script uses no network: Git runs with lazy fetching switched off. A missing clone, a
shallow one or a missing commit is reported with its remedy: for the full check a full clone
outside the working tree, for ``--development`` the clip script. No remedy makes a partial
clone or brings later history into ``repositories/``. A folder without a Git folder of its own
is refused before Git runs in it, and Git never looks above the folder of the clone, so it never
acts on the repository above. The script uses the standard library and the ``git`` command and
imports nothing from ``cores/``.
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import NoReturn

HERE = Path(__file__).resolve().parent
WORKING_TREE = HERE.parent
RULE = HERE / "cut_rule.toml"
REPOSITORIES = WORKING_TREE / "repositories"
FULL_CLONES = WORKING_TREE.parent / "deltarecon-cores-clones"  # beside the repository
CLIP_HINT = "uv run python cases/clip_clones.py"
STRETCHES = ("development", "measurement", "acceptance")
FULL_HASH = re.compile(r"[0-9a-f]{40}")
CORE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# Variables that point Git to a repository other than the one it finds in the clone.
LOCATING = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_DISCOVERY_ACROSS_FILESYSTEM")


def fail(message: str) -> NoReturn:
    raise SystemExit(f"error: {message}")


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


# The rule


def require_keys(table: object, keys: tuple[str, ...], where: str) -> dict:
    if not isinstance(table, dict):
        fail(f"{where} is no table")
    for key in keys:
        if key not in table:
            fail(f"{where} has no key {key}")
    for key in table:
        if key not in keys:
            fail(f"{where} has a key {key} the rule does not know")
    return table


def require_positive(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        fail(f"{where} is {value!r}, not a whole number from 1 up")
    return value


def load_rule(path: Path) -> dict[str, dict]:
    """The cores of the rule at ``path``, in the order of the rule, after a check of its form."""
    try:
        with path.open("rb") as stream:
            rule = tomllib.load(stream)
    except OSError as problem:
        fail(f"the rule {path} cannot be read: {problem.strerror or problem}")
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as problem:
        fail(f"the rule {path} is no valid TOML: {problem}")
    require_keys(rule, ("reservation", "cores"), f"the rule {path}")
    if not isinstance(rule["reservation"], str) or not rule["reservation"].strip():
        fail(f"the rule {path} states no reservation")
    cores = rule["cores"]
    if not isinstance(cores, dict) or not cores:
        fail(f"the rule {path} names no core")
    for name, core in cores.items():
        where = f"the core {name} of the rule"
        if not CORE_NAME.fullmatch(name):
            fail(f"{where} has a name that is no folder name")
        require_keys(core, ("repository", "target_length", *STRETCHES), where)
        if not isinstance(core["repository"], str) or not core["repository"].strip():
            fail(f"{where} names no repository")
        require_positive(core["target_length"], f"the target length of {name}")
        for stretch in STRETCHES:
            entry = require_keys(core[stretch], ("first", "last", "revisions"), f"the {stretch} stretch of {name}")
            for key in ("first", "last"):
                if not isinstance(entry[key], str) or not FULL_HASH.fullmatch(entry[key]):
                    fail(f"the {key} state of the {stretch} stretch of {name} is {entry[key]!r}, not a full hash")
            require_positive(entry["revisions"], f"the number of revisions of the {stretch} stretch of {name}")
    return cores


# The sections


def section_count(revisions: int, target_length: int) -> int:
    """n = max(1, floor(N / L + 1/2)), in whole numbers."""
    return max(1, (2 * revisions + target_length) // (2 * target_length))


def sections(revisions: int, target_length: int) -> list[tuple[int, int]]:
    """The first and the last revision of each section, counted from the first state."""
    count = section_count(revisions, target_length)
    return [((k - 1) * revisions // count + 1, k * revisions // count) for k in range(1, count + 1)]


def check_sections(spans: list[tuple[int, int]], revisions: int, where: str) -> None:
    """Every revision in exactly one section, each section next to the one before, so that its
    first state is the last state of the one before, and lengths that differ by at most one."""
    following = 1
    for number, (first, last) in enumerate(spans, 1):
        if first != following or last < first:
            fail(f"{where}: section {number} covers the revisions {first} to {last}; "
                 f"it should start at revision {following} and cover at least one")
        following = last + 1
    if not spans or following != revisions + 1:
        fail(f"{where}: the sections cover the revisions 1 to {following - 1}, not 1 to {revisions}")
    lengths = [last - first + 1 for first, last in spans]
    if max(lengths) - min(lengths) > 1:
        fail(f"{where}: the sections are {min(lengths)} to {max(lengths)} revisions long; "
             f"they should differ by at most one")


# The clones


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


def require_own_git_folder(clone: Path) -> None:
    """Refuse a folder that is no repository of its own, before any command that reads it."""
    if (clone / ".git").exists():
        own = clone / ".git"
    elif (clone / "HEAD").is_file() and (clone / "objects").is_dir():
        own = clone
    else:
        fail(f"{clone} exists and has no Git folder of its own; it is no clone")
    found = git(clone, "rev-parse", "--absolute-git-dir", check=False)
    if found.returncode:
        fail(f"the Git folder of {clone} cannot be read; Git says:\n{found.stderr.decode('utf-8', 'replace').strip()}")
    if Path(found.stdout.decode("utf-8", "replace").strip()).resolve() != own.resolve():
        fail(f"{clone} exists and has no Git folder of its own; it is no clone")


def has_commit(clone: Path, state: str) -> bool:
    return git(clone, "cat-file", "-e", f"{state}^{{commit}}", check=False).returncode == 0


def later_commits(clone: Path, last: str) -> int:
    """The number of commits in the object store of ``clone`` that are neither ``last`` nor one
    of its ancestors: reachable or not, those of its alternates included, replace references not
    followed. A clone holds no history after ``last`` exactly when there is none. The test names
    no later state, since a later stretch may start at ``last``."""
    listed = git(clone, "--no-replace-objects", "cat-file", "--batch-all-objects", "--unordered",
                 "--batch-check=%(objecttype) %(objectname)").stdout.decode("ascii").splitlines()
    commits = {line.partition(" ")[2] for line in listed if line.startswith("commit ")}
    ancestors = git(clone, "--no-replace-objects", "rev-list", last).stdout.decode("ascii").split()
    return len(commits.difference(ancestors))


def inside(folder: Path, other: Path) -> bool:
    return folder.resolve().is_relative_to(other.resolve())


def full_remedy(name: str, core: dict, clone: Path, repositories: Path) -> str:
    """How to get a full clone, outside the working tree, with every file, never under
    ``repositories/``; or, when there is one already, how to check it."""
    folder = FULL_CLONES if inside(repositories, WORKING_TREE) else repositories
    target = folder / name
    if target != clone and os.path.lexists(target):
        how = f"check the one at {shlex.quote(str(target))} with --repositories {shlex.quote(str(folder))}"
    else:
        first = f"move {shlex.quote(str(clone))} away, then " if target == clone and os.path.lexists(clone) else ""
        how = (f"{first}make one with: git clone --no-checkout {shlex.quote(core['repository'])} "
               f"{shlex.quote(str(target))} and check it with --repositories {shlex.quote(str(folder))}")
    return f"the full check reads a full clone outside the working tree; {how}; a clipped clone is checked with --development"


def clip_remedy(name: str, clone: Path, rule: Path, repositories: Path) -> str:
    """How to get a clipped clone: with the clip script, after the folder in the way is moved."""
    options = []
    if rule.resolve() != Path(RULE).resolve():
        options += ["--rule", str(rule)]
    if repositories.resolve() != Path(REPOSITORIES).resolve():
        options += ["--repositories", str(repositories)]
    first = f"move {shlex.quote(str(clone))} away, then " if os.path.lexists(clone) else ""
    return f"{first}make a clipped clone with: {CLIP_HINT} {shlex.join([*options, name])}"


def open_clone(name: str, core: dict, rule: Path, repositories: Path, development: bool) -> Path:
    """The clone of the core, after the checks that need no chain. With ``development`` only the
    states of the development stretch are needed, and the clone must hold no later history."""
    clone = repositories / name

    def remedy() -> str:
        return clip_remedy(name, clone, rule, repositories) if development else \
            full_remedy(name, core, clone, repositories)

    if not os.path.lexists(clone):
        fail(f"there is no clone of {name}: {clone} does not exist; {remedy()}")
    require_own_git_folder(clone)
    if git(clone, "rev-parse", "--is-shallow-repository").stdout.strip() != b"false":
        fail(f"the history of {clone} is cut off (a shallow clone); {remedy()}")
    for stretch in ("development",) if development else STRETCHES:
        for key in ("first", "last"):
            state = core[stretch][key]
            if not has_commit(clone, state):
                fail(f"{clone} holds no commit {state}, the {key} state of the {stretch} stretch of {name}; "
                     f"{remedy()}")
    if development:
        last = core["development"]["last"]
        later = later_commits(clone, last)
        if later:
            fail(f"{clone} holds history after the last development state {last}: "
                 f"{plural(later, 'commit')} that {'is' if later == 1 else 'are'} neither that state nor one of "
                 f"its ancestors; {remedy()}")
    return clone


def chain(clone: Path, name: str, stretch: str, entry: dict) -> list[str]:
    """The states of the stretch, oldest first: the first-parent chain of its last state back to
    its first state."""
    first, last, expected = entry["first"], entry["last"], entry["revisions"]
    line = git(clone, "rev-list", "--first-parent", last).stdout.decode("ascii").split()
    if first not in line:
        fail(f"{name}, {stretch}: the first state {first} is not on the first-parent chain of the last state {last}")
    states = line[:line.index(first) + 1][::-1]
    if len(states) - 1 != expected:
        fail(f"{name}, {stretch}: the first-parent chain from {first} to {last} has "
             f"{plural(len(states) - 1, 'revision')}, the rule expects {expected}")
    return states


def check_core(name: str, core: dict, rule: Path, repositories: Path, development: bool = False) -> list[str]:
    """Check the rule of one core against its clone; the lines that report it. With
    ``development`` only the development stretch is checked."""
    clone = open_clone(name, core, rule, repositories, development)
    stretches = ("development",) if development else STRETCHES
    chains = {stretch: chain(clone, name, stretch, core[stretch]) for stretch in stretches}
    # A stretch that starts on another line beside the one before can hold the same changes as other
    # commits, so comparing hashes is not enough; descent also rules out a shared revision.
    for earlier, later in zip(stretches, stretches[1:]):
        last, first = core[earlier]["last"], core[later]["first"]
        if git(clone, "merge-base", "--is-ancestor", last, first, check=False).returncode:
            fail(f"{name}: the {later} stretch does not follow the {earlier} stretch: its first state {first} "
                 f"neither is nor descends from the last state {last}")
    length = core["target_length"]
    lines = [f"{name}  {core['repository']}  target length {length}"]
    width = max(len(stretch) for stretch in STRETCHES)
    for stretch in stretches:
        states = chains[stretch]
        revisions = len(states) - 1
        spans = sections(revisions, length)
        check_sections(spans, revisions, f"{name}, {stretch}")
        lines.append(f"  {stretch:<{width}}  {plural(revisions, 'revision')}, {plural(len(spans), 'section')}")
        labels = [f"section {number}" for number in range(1, len(spans) + 1)]
        ranges = [f"revisions {first} to {last}" for first, last in spans]
        label_width, range_width = max(map(len, labels)), max(map(len, ranges))
        for label, text, (first, last) in zip(labels, ranges, spans):
            lines.append(f"    {label:<{label_width}}  {text:<{range_width}}  {states[first - 1]} {states[last]}")
        state_width = len(f"state {revisions}")
        lines += [f"    {'state ' + str(number):<{state_width}}  {state}" for number, state in enumerate(states)]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the cut rule against the clones of the cores and print the sections it gives.")
    parser.add_argument("cores", nargs="*", metavar="core", help="check only these cores (default: every core of the rule)")
    parser.add_argument("--development", action="store_true",
                        help="check the development stretch alone, on clipped clones")
    parser.add_argument("--rule", type=Path, default=RULE, help="the rule (default: cut_rule.toml beside this script)")
    parser.add_argument("--repositories", type=Path, default=REPOSITORIES,
                        help="the folder that holds a clone per core (default: repositories/ of this repository, "
                             "which holds clipped clones; the full clones lie in deltarecon-cores-clones beside it)")
    arguments = parser.parse_args(argv)
    cores = load_rule(arguments.rule)
    names = list(dict.fromkeys(arguments.cores)) or list(cores)
    for name in names:
        if name not in cores:
            fail(f"the rule names no core {name}; it names {', '.join(cores)}")
    for position, name in enumerate(names):
        if position:
            print()
        print("\n".join(check_core(name, cores[name], arguments.rule, arguments.repositories, arguments.development)),
              flush=True)
    if arguments.development:
        print(f"\nthe rule holds for the development stretch of {', '.join(names)}; "
              "the other stretches were not checked")
    else:
        print(f"\nthe rule holds for {', '.join(names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
