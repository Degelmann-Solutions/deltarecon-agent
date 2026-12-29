"""What every adapter of this repository does without knowing what its core computes.

An adapter connects one core to DeltaRecon and answers its protocol
(``degelmann.deltarecon.protocol``). The cores are Git repositories, so much of an answer is the
same for each of them, and stands here: reading the clone, the pinned environment by its
descriptor, the release identities, the history, the files of one revision, and the order in
which a state is checked before it is restored. This module names no core and imports none. It
uses the standard library, the protocol module and the elements module of DeltaRecon (which
splits a revision and gives the content of a subset of it), and the ``git`` command.

An adapter stands in ``cores/<core>/``, adds this folder at the end of ``sys.path`` itself,
because ``--engine-path`` names its own folder alone, and hands over two things:

- a :class:`GitCore`: the name of the core in messages, the name and version of the adapter, the
  address of the core, the kinds of its release identity and which of them name the state, the
  folders of a commit a run takes files from, and what the descriptor of its environment names;
- a subclass of :class:`GitAdapter` with what only the adapter knows: the class of a path, the
  files of a state, whether a stage uses a path, the session that computes a state, and the
  model point tables.

What a result means, the names of the stages and every actuarial statement stand in the adapter
and its ``DOMAIN.md``. A change here can change the results of every adapter: the rule for the
version of an adapter covers this folder.

Release identity
----------------
A release is named by one reference per kind, without an artifact. The kinds one revision fixes
have the value ``git:<repository URL>@<full commit hash>``: those of ``state_kinds`` name one
commit, the state commit; ``input_data`` names the commit the input data is taken from, the same
commit or another one when a regression or a walk holds the input data. A core whose input no
revision holds has no reference of that kind: its input data is the same at every state, the
state commit stands wherever a commit of the input data is asked for, and there is nothing to
hold. ``engine_version`` names
the adapter and its version, the versions the descriptor of the pinned environment names, and
the first 12 digits of the SHA-256 of what the environment was built from. No revision
determines it. ``resolve`` and ``open`` take exactly these references and the present
``engine_version``. The other operations read only the references that name a commit they need,
so they take an identity of another ``engine_version``.

The clone
---------
``<repositories>/<clone name>`` is read with ``git``, with the configuration of the user and the
system, replace references and lazy fetching switched off: nothing is written to it and no
network is used. Git honours the switch for lazy fetching (``GIT_NO_LAZY_FETCH``) from version
2.45 on; with an older Git a partial clone would fetch a file it lacks. A clone whose history is
cut off (a shallow clone) is a usage error wherever the history is read.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from degelmann.deltarecon.elements import REVISION_ELEMENT, subset_contents
from degelmann.deltarecon.protocol import (SCRATCH_PREFIX, ChangedFile, History, ModelPointTable, Rejection,
                                           Revision, RevisionFiles, UsageError)

SOURCE = "git"
INPUT_DATA = "input_data"          # the kind that names the commit of the input data
ENGINE_VERSION = "engine_version"  # the kind no revision determines
DESCRIPTOR = "environment.json"
DIGITS = 12  # how much of a SHA-256 of the pinned environment ``engine_version`` names
REVISION_VALUE = re.compile(r"git:(?P<repository>[^@\s]+)@(?P<revision>[0-9a-f]{40})")
FULL_HASH = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
LINK = "120000"  # the mode of a symbolic link in a tree of Git


# --- the pinned environment ----------------------------------------------------------------


def versions(python, modules) -> str:
    """The versions as ``engine_version`` and the messages name them."""
    named = [f"{name} {version if version is not None else 'not importable'}"
             for name, version in (modules or {}).items()]
    return ", ".join([f"Python {python}", *named])


@dataclass(frozen=True)
class Environment:
    """The pinned environment of a core as its descriptor names it."""

    adapter: str              # the name and the version of the adapter
    folder: Path
    interpreter: Path
    python: str
    modules: dict[str, str]
    digests: dict[str, str]   # by name, such as ``lock``: the SHA-256 of what the environment was built from

    @property
    def versions(self) -> str:
        return versions(self.python, self.modules)

    @property
    def engine_version(self) -> str:
        return ", ".join([self.adapter, self.versions,
                          *(f"{name} {digest[:DIGITS]}" for name, digest in self.digests.items())])


# --- the clone and the release identities --------------------------------------------------


def blob_id(content: bytes) -> str:
    """The object id Git gives a file with this content; that of a symbolic link is that of its target."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


@dataclass(frozen=True)
class GitCore:
    """A core in a Git repository, as its adapter names it. The methods read its clone, its
    pinned environment and the release identities of its states."""

    name: str                      # the core in messages
    adapter: str                   # the name and the version of the adapter, the start of ``engine_version``
    repository_url: str
    clone_name: str                # the folder of the clone below the folder of the repositories
    kinds: tuple[str, ...]         # the kinds one revision fixes, in identity order
    # Those of them that name the state commit. The other one is ``input_data``, where the core has it.
    state_kinds: tuple[str, ...]
    folders: tuple[str, ...]       # the folders of a commit whose files a run takes
    environment_variable: str      # names another folder for the pinned environment
    fetch_hint: str                # the command that makes the clone
    build_hint: str                # the command that builds the environment
    # What the environment was built from: its name in ``engine_version`` and the member of the
    # descriptor that holds its SHA-256.
    digests: tuple[tuple[str, str], ...] = (("lock", "lock_sha256"),)
    # The symbolic links a commit may hold: the path of each and the one target it may have, as Git
    # stores it. No path of them has a class, and the adapter makes each of them itself.
    links: Mapping[str, str] = field(default_factory=dict)

    # --- the clone

    def git(self, git_dir: Path, *arguments: str, stdin: bytes | None = None) -> subprocess.CompletedProcess:
        """Run ``git`` on the repository ``git_dir``, reading only: no configuration of the user or
        the system, no replace references, no lazy fetch, no prompt, no lock."""
        environment = {"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1",
                       "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
        try:
            return subprocess.run(["git", f"--git-dir={git_dir}", *arguments], input=stdin, capture_output=True,
                                  env=environment)
        except FileNotFoundError:
            raise UsageError(f"the git command is not found; the {self.name} adapter reads its clone with "
                             "it") from None

    def clone(self, repositories: Path) -> Path:
        """The Git folder of the clone below ``repositories``. It is named explicitly, so that Git
        never looks for a repository in a folder above."""
        clone = Path(repositories).resolve() / self.clone_name
        if (clone / ".git").exists():
            git_dir = clone / ".git"
        elif (clone / "HEAD").is_file() and (clone / "objects").is_dir():
            git_dir = clone
        else:
            raise Rejection("unknown_reference", f"There is no clone of {self.repository_url} at {clone}. "
                            f"Create it with: {self.fetch_hint}")
        if self.git(git_dir, "rev-parse", "--git-dir").returncode:
            raise Rejection("unknown_reference", f"The clone at {clone} cannot be read as a Git repository.")
        return git_dir

    def is_commit(self, git_dir: Path, revision: str) -> bool:
        return bool(FULL_HASH.fullmatch(revision)) and not self.git(git_dir, "cat-file", "-e",
                                                                    f"{revision}^{{commit}}").returncode

    def require_commit(self, git_dir: Path, revision: str) -> None:
        if not self.is_commit(git_dir, revision):
            raise Rejection("unknown_reference", f"The clone of {self.repository_url} holds no commit {revision}.")

    def named_commit(self, git_dir: Path, name: str) -> str:
        """The full hash of the commit ``name`` names, as Git reads a revision."""
        done = self.git(git_dir, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}")
        revision = done.stdout.decode("ascii", "replace").strip()
        if not name or done.returncode or not FULL_HASH.fullmatch(revision):
            raise Rejection("unknown_reference", f"The clone of {self.repository_url} holds no commit named {name!r}.")
        return revision

    def refuse_cut_off(self, git_dir: Path, repositories: Path) -> None:
        """A shallow clone lacks parents, so its main line would end early."""
        if self.git(git_dir, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true":
            raise UsageError(f"the history of the clone of {self.repository_url} is cut off (a shallow clone); the "
                             f"history of revisions is read from a complete clone. Move "
                             f"{Path(repositories).resolve() / self.clone_name} away and make the clone with: "
                             f"{self.fetch_hint}")

    def touched(self, git_dir: Path, parent: str, revision: str) -> dict[str, bool]:
        """The paths that differ between the commit ``revision`` and ``parent``, without rename detection,
        each with whether its content differs: it does not where the mode of the file alone changed."""
        done = self.git(git_dir, "diff-tree", "-r", "--no-renames", "--raw", "--no-abbrev", "-z", parent, revision)
        if done.returncode:
            raise Rejection("unknown_reference", f"The difference of the commit {revision} to its first "
                            "parent cannot be read.")
        # One entry is two fields: ":<mode> <mode> <object id> <object id> <status>" and the path.
        fields = done.stdout.split(b"\0")
        touched = {}
        for head, path in zip(fields[::2], fields[1::2]):
            _old_mode, _new_mode, before, after, _status = head.split(b" ")
            touched[path.decode("utf-8", "replace")] = before != after
        return touched

    def tree(self, git_dir: Path, revision: str, *paths: str) -> dict[str, tuple[str, str]]:
        """Mode and object id of every file of the commit ``revision`` at or below one of ``paths``."""
        done = self.git(git_dir, "ls-tree", "-r", "-z", "--full-tree", revision, "--", *paths)
        if done.returncode:
            raise Rejection("unknown_reference", f"The tree of the commit {revision} cannot be read.")
        files = {}
        for entry in done.stdout.split(b"\0"):
            if entry:
                head, _, name = entry.partition(b"\t")
                mode, _kind, object_id = head.decode("ascii").split(" ")
                files[name.decode("utf-8", "replace")] = (mode, object_id)
        return files

    def require_regular(self, revision: str, files: dict[str, tuple[str, str]]) -> None:
        """Every entry of ``files`` is a regular file a run can restore, or one of ``links`` with its target."""
        for path, (mode, object_id) in files.items():
            if mode == LINK and path in self.links:
                if object_id != blob_id(self.links[path].encode("utf-8")):
                    raise Rejection("unknown_reference", f"The commit {revision} holds the link {path} with another "
                                    f"target than {self.links[path]}, the one the adapter restores.")
                continue
            if mode not in ("100644", "100755") or "\\" in path or any(
                    part in ("", ".", "..", ".git") for part in path.split("/")):
                raise Rejection("unknown_reference", f"The commit {revision} holds {path}, which is not a regular "
                                "file; the adapter restores regular files only.")

    def require_contents(self, git_dir: Path, object_ids, commits: str) -> None:
        """The clone holds the content of every object of ``object_ids``, files of ``commits``."""
        wanted = sorted(set(object_ids))
        answer = self.git(git_dir, "cat-file", "--batch-check",
                          stdin="".join(f"{i}\n" for i in wanted).encode("ascii"))
        absent = [line.split()[0] for line in answer.stdout.decode("ascii", "replace").splitlines()
                  if line.endswith(" missing")]
        if answer.returncode or absent:
            raise Rejection("unknown_reference", f"The clone of {self.repository_url} does not hold the content of "
                            f"{len(absent)} files of the commits {commits}; move it away and make it again with: "
                            f"{self.fetch_hint}")

    def blobs(self, git_dir: Path, object_ids: list[str]) -> list[bytes]:
        """The content of each object, in the given order."""
        done = self.git(git_dir, "cat-file", "--batch", stdin="".join(f"{i}\n" for i in object_ids).encode("ascii"))
        contents, output, position = [], done.stdout, 0
        for object_id in object_ids:
            end = output.find(b"\n", position)
            head = output[position:end].decode("ascii", "replace").split(" ") if end >= 0 else []
            if done.returncode or len(head) != 3 or head[0] != object_id:
                raise RuntimeError(f"the clone of {self.repository_url} does not hold the object {object_id}; "
                                   f"move it away and make it again with: {self.fetch_hint}")
            size = int(head[2])
            contents.append(output[end + 1:end + 1 + size])
            position = end + 1 + size + 1
        return contents

    # --- the pinned environment

    def environment(self, default: Path) -> Environment:
        """The pinned environment: the folder ``environment_variable`` names, else ``default``."""
        # Resolved, because the worker runs in another folder. The interpreter is not: behind the
        # symbolic link of a virtual environment lies a Python without its packages.
        folder = Path(os.environ.get(self.environment_variable) or default).resolve()
        path = folder / DESCRIPTOR
        try:
            document = json.loads(path.read_text("utf-8"))
            interpreter = folder / document["interpreter"]
            python, modules = document["python"], document["modules"]
            digests = {name: document[member] for name, member in self.digests}
            if not isinstance(python, str) or not isinstance(modules, dict) or not all(
                    isinstance(version, str) for version in modules.values()):
                raise ValueError("python is a text and modules a mapping of texts")
            for name, member in self.digests:
                if not isinstance(digests[name], str) or not SHA256.fullmatch(digests[name]):
                    raise ValueError(f"{member} is the SHA-256 of the {name}, 64 lowercase hexadecimal digits")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise UsageError(f"the pinned environment has no readable descriptor {path} "
                             f"({type(error).__name__}: {error}); build it with: {self.build_hint}") from None
        if not interpreter.is_file():
            raise UsageError(f"the pinned environment {folder} names the interpreter {interpreter}, which is no "
                             f"file; build it with: {self.build_hint}")
        return Environment(self.adapter, folder, interpreter, python, dict(modules), digests)

    # --- release identities

    def references(self, revision: str, input_revision: str, engine_version: str) -> list[dict]:
        return [*({"kind": kind, "value": f"{SOURCE}:{self.repository_url}@"
                                          f"{revision if kind in self.state_kinds else input_revision}"}
                  for kind in self.kinds), {"kind": ENGINE_VERSION, "value": engine_version}]

    def named_revision(self, value: str) -> str:
        """The commit hash a reference value names."""
        match = REVISION_VALUE.fullmatch(value)
        if not match:
            raise Rejection("unknown_reference", "A release is named by a value of the form "
                            "git:<repository URL>@<full commit hash>, the hash as 40 lowercase hexadecimal digits.")
        if match["repository"] != self.repository_url:
            raise Rejection("unknown_reference", f"The adapter knows no repository {match['repository']}; "
                            f"it knows {self.repository_url}.")
        return match["revision"]

    @staticmethod
    def values(release: dict, kinds) -> dict[str, str]:
        """The one value of each kind of ``kinds`` in ``release``; none of them names an artifact."""
        named = [reference for reference in release["references"] if reference["kind"] in kinds]
        if sorted(reference["kind"] for reference in named) != sorted(kinds):
            raise Rejection("unknown_reference", "The release identity holds exactly one reference of each kind "
                            f"{', '.join(kinds)}; of these it holds "
                            f"{', '.join(sorted(r['kind'] for r in named)) or 'none'}.")
        if any("artifact" in reference for reference in named):
            raise Rejection("unknown_reference", "A reference of the release identity names an artifact; "
                            "the adapter resolves references without an artifact only.")
        return {reference["kind"]: reference["value"] for reference in named}

    def state_revision(self, release: dict) -> str:
        """The state commit of an identity: the one every kind of ``state_kinds`` names. No other
        reference is read."""
        values = self.values(release, self.state_kinds)
        if len(set(values.values())) > 1:
            raise Rejection("unknown_reference", f"The references of the kinds {' and '.join(self.state_kinds)} "
                            "name more than one revision.")
        return self.named_revision(values[self.state_kinds[0]])

    def recorded(self, release: dict) -> tuple[str, str]:
        """The state commit and the input-data commit of a recorded identity. Only the references
        that name them are read and checked: the identity may name another ``engine_version``, none,
        or a kind the adapter does not record. For a core without ``input_data`` both are the state commit."""
        if INPUT_DATA not in self.kinds:
            return (self.state_revision(release),) * 2
        return self.state_revision(release), self.named_revision(self.values(release, (INPUT_DATA,))[INPUT_DATA])

    def present(self, release: dict, engine_version: str) -> tuple[str, str]:
        """The state commit and the input-data commit of an identity that holds the references of
        ``references`` and nothing else, and names the present ``engine_version``."""
        kinds = sorted(reference["kind"] for reference in release["references"])
        if kinds != sorted([*self.kinds, ENGINE_VERSION]):
            raise Rejection("unknown_reference", "The release identity holds exactly one reference of each kind "
                            f"{', '.join(self.kinds)}, and engine_version; it holds {', '.join(kinds)}.")
        named = self.values(release, (ENGINE_VERSION,))[ENGINE_VERSION]
        if named != engine_version:
            raise Rejection("unknown_reference", f"The release identity names the engine_version {named!r}; "
                            f"this adapter with its pinned environment is {engine_version!r}.")
        return self.recorded(release)

    def refuse_foreign(self, enabled: list[dict]) -> None:
        """A revision of another history source is a change the adapter cannot realise; it is refused
        before anything else is read."""
        foreign = [change["id"] for change in enabled
                   if change["realisation"]["type"] == "revision" and change["realisation"]["source"] != SOURCE]
        if foreign:
            raise Rejection("unsupported_realisation", f"The change {foreign[0]} is a revision of another history "
                            f"source than {SOURCE}, which the {self.name} adapter cannot realise.",
                            change_ids=foreign)


# --- the operations of the protocol ----------------------------------------------------------


class GitAdapter:
    """The operations of DeltaRecon's protocol that are the same for every core in Git.

    An adapter derives from this class, declares ``core``, ``stages`` and ``determines``, and
    gives ``repositories_folder`` and the methods of the first section, which are called with the
    id of a stage. A state is what :meth:`locate` returns: the adapter reads its members itself,
    this class only its method ``object_id(path)``, the object id of the file the run computes
    from at ``path``, ``None`` when there is none."""

    core: GitCore
    realisations = frozenset({"revision", REVISION_ELEMENT})
    # The kind a run can hold, with the class of its paths; an adapter whose core has no ``input_data``
    # declares an empty mapping.
    holdable = {INPUT_DATA: frozenset({"data"})}

    # --- what the adapter gives ------------------------------------------------------------

    def path_class(self, path: str) -> str | None:
        """The class of a path of the repository: ``data``, ``parameter``, ``code``, or none."""
        raise NotImplementedError

    def uses(self, stage: str, path: str) -> bool:
        """Whether a run of ``stage`` uses the path of a revision. Such a path has a class."""
        raise NotImplementedError

    def environment(self) -> Environment:
        """The pinned environment; a ``UsageError`` when it has no readable descriptor."""
        raise NotImplementedError

    def locate(self, git_dir: Path, stage: str, revision: str, input_revision: str):
        """The state of ``stage``: the files of the state commit and of the input-data commit.
        Nothing is restored. Raises ``unknown_reference`` when a commit, a file the run needs, or
        the content of a file is not there."""
        raise NotImplementedError

    def session(self, git_dir: Path, stage: str, state, environment: Environment, scratch: Path,
                changed: dict[str, bytes | None]):
        """The session of ``state`` with the contents ``changed`` laid over it, restored in ``scratch``,
        which exists until the session ends."""
        raise NotImplementedError

    def tables(self, git_dir: Path, stage: str, state,
               changed: dict[str, bytes | None]) -> tuple[ModelPointTable, ...]:
        """The model point tables of ``state`` with the contents ``changed`` laid over it."""
        raise NotImplementedError

    # --- release identities ----------------------------------------------------------------

    def describe(self, stage, label, revision, options, repositories, input_revision=None) -> dict:
        if options:
            raise UsageError(f"the {self.core.name} adapter takes no --engine-option, not {sorted(options)[0]!r}")
        environment = self.environment()
        commit = self.core.named_commit(self.core.clone(repositories), revision)
        return {"label": label,
                "references": self.core.references(commit, input_revision or commit, environment.engine_version)}

    def resolve(self, stage, release, repositories) -> None:
        revision, input_revision = self.core.present(release, self.environment().engine_version)
        self.locate(self.core.clone(repositories), stage, revision, input_revision)

    def input_revision(self, release) -> str:
        return self.core.recorded(release)[1]

    def state_release(self, base, revision, hold, repositories) -> dict:
        state, input_revision = self.core.recorded(base)
        if revision is not None:
            state, input_revision = revision, (input_revision if INPUT_DATA in hold else revision)
        return {"label": base["label"],
                "references": self.core.references(state, input_revision, self.environment().engine_version)}

    # --- the history -----------------------------------------------------------------------

    def _main_line(self, older, newer, repositories) -> tuple[Path, list[str]]:
        """The Git folder of the clone, and the first-parent chain between the state commits of two
        identities, oldest first: the older commit, then every revision up to the newer one."""
        old, new = self.core.state_revision(older), self.core.state_revision(newer)
        git_dir = self.core.clone(repositories)
        self.core.refuse_cut_off(git_dir, repositories)
        for revision in (old, new):
            self.core.require_commit(git_dir, revision)
        listed = self.core.git(git_dir, "rev-list", "--first-parent", new)
        if listed.returncode:
            raise Rejection("unknown_reference", f"The history of the commit {new} cannot be read.")
        line = listed.stdout.decode("ascii").split()
        if old not in line:
            raise Rejection("unrelated_revisions", f"The revision {old} does not lie on the main line of "
                            f"{new}: it is not reached from it by first parents. Name the older "
                            "result first; a revision inside a merged branch is no point of the main line.")
        return git_dir, line[:line.index(old) + 1][::-1]

    def history(self, older, newer, repositories) -> History:
        """The revisions between the state commits of two identities, each with the classes of the
        paths it touches, whatever stage uses them."""
        git_dir, line = self._main_line(older, newer, repositories)
        revisions = []
        for parent, revision, commit in zip(line, line[1:], self.core.blobs(git_dir, line[1:])):
            # The message is everything after the first empty line of the commit object.
            _, separator, message = commit.partition(b"\n\n")
            classes = {self.path_class(path) for path in self.core.touched(git_dir, parent, revision)}
            revisions.append(Revision(revision, message.decode("utf-8", "replace") if separator else "",
                                      frozenset(classes - {None})))
        return History(SOURCE, line[0], line[-1], tuple(revisions))

    def stage_classes(self, stage, older, newer, repositories) -> dict[str, frozenset[str]]:
        """Per revision of ``history`` the classes of the paths whose content it changes and the stage
        uses: those of the files ``revision_files`` gives for it. A revision without one is not named."""
        git_dir, line = self._main_line(older, newer, repositories)
        named = {}
        for parent, revision in zip(line, line[1:]):
            classes = {self.path_class(path) for path, changed in self.core.touched(git_dir, parent, revision).items()
                       if changed and self.uses(stage, path)}
            if classes:
                named[revision] = frozenset(classes)
        return named

    def revision_files(self, stage, revision, repositories) -> RevisionFiles:
        """The files the commit ``revision`` names changes against its first parent, for ``stage``.

        ``revision`` is read as ``describe`` reads it. The files are those ``uses`` accepts for the
        stage. Every other path the commit touches, and a path whose content is the same in both
        commits, is left out. Both trees are checked as a run restores them: below the folders of the
        core every file is a regular one whose content the clone holds."""
        git_dir = self.core.clone(repositories)
        self.core.refuse_cut_off(git_dir, repositories)
        commit = self.core.named_commit(git_dir, revision)
        listed = self.core.git(git_dir, "rev-list", "--first-parent", "--max-count=2", commit)
        line = listed.stdout.decode("ascii", "replace").split()
        if listed.returncode or not line:
            raise Rejection("unknown_reference", f"The history of the commit {commit} cannot be read.")
        if len(line) == 1:
            raise Rejection("unknown_reference", f"The commit {commit} is the first one of the history; there is "
                            "no state before it.")
        parent = line[1]
        trees = {name: self.core.tree(git_dir, name, *self.core.folders) for name in (parent, commit)}
        for name, files in trees.items():
            self.core.require_regular(name, files)
        self.core.require_contents(git_dir, [object_id for files in trees.values() for _, object_id in files.values()],
                                   f"{parent} and {commit}")
        before, after = ({path: object_id for path, (_, object_id) in trees[name].items()} for name in (parent, commit))
        differences = self.core.touched(git_dir, parent, commit)
        touched = sorted(differences)
        used = [path for path in touched if differences[path] and self.uses(stage, path)]

        def contents(ids: dict[str, str]) -> dict[str, bytes]:
            paths = [path for path in used if path in ids]
            return dict(zip(paths, self.core.blobs(git_dir, [ids[path] for path in paths])))

        old, new = contents(before), contents(after)
        return RevisionFiles(SOURCE, parent, commit,
                             tuple(ChangedFile(path, self.path_class(path), old.get(path), new.get(path))
                                   for path in used),
                             tuple(path for path in touched if path not in used))

    # --- a release state -------------------------------------------------------------------

    def _state(self, stage, revision, input_revision, enabled, repositories, hold):
        """The state of ``open`` and ``model_point_tables``, from the state commit and the
        input-data commit of the release: the Git folder of the clone, the files of the state, and
        the content of each file the enabled elements touch, those of one revision or of a span of
        revisions, empty without an element. Raises the rejections that follow the identity, in the
        order of ``open``, and a ``RuntimeError`` when the state after the last enabled revision
        cannot be restored."""
        git_dir = self.core.clone(repositories)
        state = self.locate(git_dir, stage, revision, input_revision)

        def base_content(path: str) -> bytes | None:
            """A file of the release as the run computes from it."""
            object_id = state.object_id(path)
            return None if object_id is None else self.core.blobs(git_dir, [object_id])[0]

        # A set that mixes elements with revisions is refused here, before the revisions.
        changed = subset_contents(enabled, SOURCE, lambda name: self.revision_files(stage, name, repositories),
                                  base_content)
        revisions = [change for change in enabled if change["realisation"]["type"] == "revision"]
        if revisions:  # the state after the last enabled revision; the state of the request is the base
            for change in revisions:
                if not self.core.is_commit(git_dir, change["realisation"]["revision"]):
                    raise Rejection("invalid_manifest", f"The change {change['id']} names the revision "
                                    f"{change['realisation']['revision']!r}, which is no commit of the clone.",
                                    change_ids=[change["id"]])
            last = revisions[-1]["realisation"]["revision"]
            try:
                state = self.locate(git_dir, stage, last, input_revision if INPUT_DATA in hold else last)
            except Rejection as rejection:  # the request is accepted; the state cannot be restored
                raise RuntimeError(rejection.message) from None
        return git_dir, state, changed

    @contextmanager
    def open(self, stage, release, enabled, manifest_dir, repositories, hold=frozenset()):
        self.core.refuse_foreign(enabled)
        environment = self.environment()
        revision, input_revision = self.core.present(release, environment.engine_version)
        git_dir, state, changed = self._state(stage, revision, input_revision, enabled, repositories, hold)
        with tempfile.TemporaryDirectory(prefix=SCRATCH_PREFIX) as scratch:
            yield self.session(git_dir, stage, state, environment, Path(scratch), changed)

    def model_point_tables(self, stage, release, enabled, manifest_dir, repositories,
                           hold=frozenset()) -> tuple[ModelPointTable, ...]:
        """The model point tables of the state ``open`` restores for the same arguments. The identity
        is read as ``state_release`` reads it; no environment is read, no worker is started, and
        nothing is written."""
        self.core.refuse_foreign(enabled)
        revision, input_revision = self.core.recorded(release)
        git_dir, state, changed = self._state(stage, revision, input_revision, enabled, repositories, hold)
        return self.tables(git_dir, stage, state, changed)
