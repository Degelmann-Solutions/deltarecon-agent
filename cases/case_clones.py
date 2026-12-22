"""Make a clone for each end state of the cases of a case list.

    uv run python cases/case_clones.py <case list> [--clones FOLDER] [--repositories FOLDER] [--rule FILE]

The agent reads the history of a core on a clone that ends at the last state of its case: a later
revision can name the cause in its message or its diff. A clipped clone under ``repositories/`` ends
at the last state of the development stretch and would show such revisions to a case that ends
earlier. The end states come from the case list and not from the cut rule alone, since a boundary
whose state does not run moves and merged sections end later. Cases that end at the same state share
its clone, because nobody writes to it; the history before the older state stays in it, as it does in
a real analysis.

For every state at which a case of the list ends, one over merged sections included, the script makes
the clone ``<FOLDER>/<core>/<full hash>``, with the functions of ``clip_clones.py`` and under the same
rules: it holds that state and its ancestors with every file, nothing later, no remote and no
alternates, and its one branch is ``case``. A right clone that exists is accepted; any other folder in
its place stays as it is and stops the script. No step uses the network: a clone is fetched from the
clone of the core at hand, which passes the checks of ``cut_rule.py`` first. That is the clipped clone
for a list of a development stretch and the full clone for a held-back one.

For a development stretch the clones go to ``case-clones/`` of this repository, which Git ignores, and
the clipped clone is read from ``repositories/``. For a held-back stretch both folders have to be named,
the script refuses a list and clones inside the working tree, and it prints the number of clones alone.

An error goes to standard error as a line that starts with ``error:``, and the exit status is not 0. It
can name a case or a state, of a held-back stretch as well.
The script uses the standard library, the ``git`` command and the scripts beside it, and imports
nothing from ``cores/``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import clip_clones
import cut_rule
from cut_rule import fail

CASE = clip_clones.Kind("case clone", "refs/heads/case", "the end state of its cases")


def read_list(path: Path) -> tuple[str, str, list[tuple[str, int, str]]]:
    """The core and the stretch of the case list at ``path``, and per case its id and its newer end state."""
    try:
        document = json.loads(path.read_bytes())
        if document["document"] != "case_list":
            raise ValueError(f"its document type is {document['document']!r}")
        ends = [(case["id"], case["newer"]["state"], case["newer"]["commit"])
                for case in (*document["cases"], *document["merged"])]
        return document["core"], document["stretch"], ends
    except OSError as problem:
        fail(f"the case list {path} cannot be read: {problem.strerror or problem}")
    except (ValueError, KeyError, TypeError) as problem:
        fail(f"{path} is no case list: {type(problem).__name__}: {problem}")


def end_states(ends: list[tuple[str, int, str]], states: list[str]) -> list[int]:
    """The states at which the cases end, each once, oldest first. ``states`` are those of the stretch."""
    for case, number, commit in ends:
        if number not in range(len(states)) or states[number] != commit:
            fail(f"the case {case} ends at {commit}, which is not state {number} of the stretch in the rule")
    return sorted({number for _, number, _ in ends})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make a clone for each end state of the cases of a case list.")
    parser.add_argument("list", type=Path, metavar="case list", help="a list that cases/case_list.py wrote")
    parser.add_argument("--clones", type=Path, metavar="FOLDER",
                        help="the folder that receives <core>/<full hash> per end state (default for a development "
                             "stretch: case-clones/ of this repository)")
    parser.add_argument("--repositories", type=Path, metavar="FOLDER",
                        help="the folder that holds the clone of the core (default for a development stretch: "
                             "repositories/ of this repository)")
    parser.add_argument("--rule", type=Path, default=cut_rule.RULE,
                        help="the rule (default: cut_rule.toml beside this script)")
    arguments = parser.parse_args(argv)
    name, stretch, ends = read_list(arguments.list)
    cores = cut_rule.load_rule(arguments.rule)
    if name not in cores or stretch not in cut_rule.STRETCHES:
        fail(f"the rule names no stretch {stretch} of a core {name}")
    clones, repositories, development = arguments.clones, arguments.repositories, stretch == "development"
    if development:
        clones = clones or cut_rule.WORKING_TREE / "case-clones"
        repositories = repositories or cut_rule.REPOSITORIES
    elif None in (clones, repositories):
        fail(f"the {stretch} stretch is held back and has no default folders; name --clones and --repositories")
    else:
        for path, what in ((arguments.list, "the case list"), (clones, "the clones")):
            if cut_rule.inside(path, cut_rule.WORKING_TREE):
                fail(f"{path} lies inside the working tree; {what} of a held-back stretch must lie outside it")
    source = cut_rule.open_clone(name, cores[name], arguments.rule, repositories, development)
    if cut_rule.inside(clones / name, source):
        fail(f"{clones / name} lies inside the clone of {name} the case clones are made from; name another folder")
    states = cut_rule.chain(source, name, stretch, cores[name][stretch])
    numbers = end_states(ends, states)
    for number in numbers:
        clone = clones / name / states[number]
        there = clip_clones.is_there(clone, name, states[number], CASE)
        if not there:
            clip_clones.make(clone, name, states[number], str(source.resolve()), CASE)
        if development:
            print(f"{'accepted' if there else 'made'} {clone}, which ends at state {number}", flush=True)
    print(f"case clones: {len(numbers)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
