"""Shorten all elements of a case to a selection that still reproduces its deviation.

    uv run python cases/shorten_selection.py <case list> <target> --older RECORD --newer RECORD
        --output FOLDER --engine MODULE:CLASS [--engine-path FOLDER] [--workers N]
        [--repositories FOLDER] [--rule FILE]

``isolate`` searches one revision on the state before it, which holds every earlier change. What it selects
in several revisions need not reproduce the case on the older end: an earlier change that moves no result by
itself, and that a later one needs, is in no selection. This script searches the whole case at once.

The target, the two records and the options are those of ``cases/check_selection.py``, with the same checks
before the first run. The search starts with every element of every revision between the two ends, without
those of the input data the walks hold. They run first: when they do not reproduce the target together, no
selection is searched. Then units of elements are left out as long as the rest reproduces the target, a unit being

1. the elements of one revision,
2. a group of elements, over all files and revisions, that share a changed identifier, as in ``isolate``,
3. one element,
4. the elements that change one same identifier.

The fourth is finer than the second: one common word can join a renamed parameter to the cause of the
deviation in one group, which then cannot go, while the places of the rename alone can. A level of units that
share no element tries halves of its units first, then ever smaller parts down to single units; the fourth
tries one unit at a time. The latest in the history come first. A later element may not apply once an earlier one is left out. It is then left out with it, as is
every further one that needs it; finding them takes no run. The levels repeat until all four in a
row leave nothing out.

What is left reproduces the target and no longer does without any one of these units,
each taken with the elements that do not apply without it. That refutes many smaller selections and not
every one: the second condition of "What counts as an explanation" in the README stays open, and the result
says so. Another order may end in another selection.

The output folder must not exist. It gets ``selection.json``, which ``cases/check_selection.py`` reads,
``shorten.result.json`` with every run and its verdict, ``wall-times.csv`` with the seconds of each run, and
a folder per run with its request, manifest, response and run record. The exported values of a run are deleted
once it is judged, because they fill the disk; the response keeps their hash. Without a verdict the folder is
removed.

Exit status 0 when a selection was found, 1 when all elements together do not reproduce the target, 2 when
there is no verdict.
"""
import argparse
import sys
import time
from collections.abc import Callable
from pathlib import Path

import check_selection
from check_selection import NOT_APPLICABLE, Opened
from cut_rule import fail, plural
from degelmann.deltarecon.derive import SpanResult
from degelmann.deltarecon.documents import artifact_reference, document_bytes, write_new
from degelmann.deltarecon.elements import changed_lines, subset_contents
from degelmann.deltarecon.isolate import changed_tokens, identifier_groups
from degelmann.deltarecon.protocol import Rejection

RESULT_NAME = "shorten.result.json"
SELECTION_NAME = "selection.json"
WALL_TIMES_NAME = "wall-times.csv"

Reduce = Callable[[list[str]], "list[str] | None"]
Units = Callable[[list[str]], list[list[str]]]


def leave_out(selected: list[str], units: Units, reduce: Reduce) -> list[str]:
    """``selected`` without as many of its units as can go, until none can go alone.

    ``reduce`` gets the elements to keep. It returns those of them that reproduce, which may be fewer, or ``None``."""
    parts = units(selected)
    disjoint = sum(map(len, parts)) == len(set().union(*parts))
    size = max(1, len(parts) // 2) if disjoint else 1
    while True:
        parts = units(selected)
        found = False
        for end in range(len(parts), 0, -size):  # the latest units first
            out = {element for unit in parts[max(0, end - size):end] for element in unit}
            kept = [element for element in selected if element not in out]
            if len(kept) < len(selected) and (rest := reduce(kept)) is not None:
                selected, found = rest, True
        if size > 1:
            size //= 2
        elif not found:
            return selected


def shorten(elements: list[str], levels: list[Units], reduce: Reduce) -> list[str]:
    """Leave units of ``elements`` out, level by level, until every level in a row leaves nothing out."""
    selected = elements
    while True:
        before = selected
        for units in levels:
            selected = leave_out(selected, units, reduce)
        if selected == before:
            return selected


class Search:
    """The runs of selections of one case, each set of elements at most once."""

    def __init__(self, opened: Opened, span: SpanResult, output: Path):
        self.opened, self.span, self.output = opened, span, output
        self.manifest = span.manifest_path.read_bytes()
        held = check_selection.held_classes(opened.engine)
        changes = span.manifest["changes"]
        self.held = [change["id"] for change in changes if change["class"] in held]
        self.changes = {change["id"]: change for change in changes if change["class"] not in held}
        if not self.changes:
            fail("every element between the two ends changes the input data, which the walk holds")
        self.files = {files.revision: files for files in span.revisions}
        self.older: dict[str, bytes | None] = {}
        for files in span.revisions:
            for file in files.files:
                self.older.setdefault(file.path, file.before)
        self.tokens = {element: changed_tokens(*lines) for files in span.revisions
                       for element, lines in changed_lines(files).items() if element in self.changes}
        # The two ends deviate, so the empty selection, which is the older end, reproduces nothing.
        self.known: dict[frozenset[str], bool] = {frozenset(): False}
        self.runs: list[dict] = []
        self.seconds: list[float] = []

    def by_revision(self, selected: list[str]) -> list[list[str]]:
        units: dict[str, list[str]] = {}
        for element in selected:
            units.setdefault(self.changes[element]["realisation"]["revision"], []).append(element)
        return list(units.values())

    def by_identifier(self, selected: list[str]) -> list[list[str]]:
        return identifier_groups(selected, self.tokens)

    def by_one_identifier(self, selected: list[str]) -> list[list[str]]:
        """Per identifier that several elements change these elements, each set once."""
        sharing: dict[str, list[str]] = {}
        for element in selected:
            for token in sorted(self.tokens[element]):
                sharing.setdefault(token, []).append(element)
        place = {element: number for number, element in enumerate(selected)}
        sets = {tuple(unit) for unit in sharing.values() if len(unit) > 1}
        return [list(unit) for unit in sorted(sets, key=lambda unit: [place[element] for element in unit])]

    @staticmethod
    def one_by_one(selected: list[str]) -> list[list[str]]:
        return [[element] for element in selected]

    def applicable(self, elements: list[str]) -> list[str]:
        """``elements`` without those that do not apply because one they need is missing: a prerequisite the
        manifest names, or an earlier change of the same lines."""
        elements = list(elements)
        while elements:
            kept = set(elements)
            fitting = [element for element in elements if kept.issuperset(self.changes[element]["prerequisites"])]
            if len(fitting) < len(elements):
                elements = fitting
                continue
            try:
                subset_contents([self.changes[element] for element in elements], self.span.span["source"],
                                self.files.__getitem__, self.older.get)
                break
            except Rejection as rejection:
                if rejection.code != NOT_APPLICABLE:
                    raise
                misfits = set(rejection.change_ids)
                elements = [element for element in elements if element not in misfits]
        return elements

    def reduce(self, elements: list[str]) -> list[str] | None:
        """The elements of ``elements`` that apply when they reproduce the target, else ``None``."""
        elements = self.applicable(elements)
        chosen = frozenset(elements)
        if chosen not in self.known:
            self.known[chosen] = self.run(elements)
        return elements if self.known[chosen] else None

    def run(self, elements: list[str]) -> bool:
        number = len(self.runs) + 1
        folder = self.output / f"run-{number:03d}"
        folder.mkdir()
        manifest = folder / "elements.json"
        write_new(manifest, self.manifest)
        started = time.monotonic()
        run = check_selection.run_elements(self.opened, folder, manifest, f"shorten-{number}", elements)
        reproduces = check_selection.judge(self.opened, run)["reproduces"]
        self.seconds.append(time.monotonic() - started)
        if run.export_path is not None:
            run.export_path.unlink()
        self.runs.append({"run": number, "elements": elements, "outcome": run.outcome, "reproduces": reproduces,
                          "response": artifact_reference(self.output, run.response_path)})
        print(f"run {number}: {plural(len(elements), 'element')}, {run.outcome}, "
              f"{'reproduces' if reproduces else 'does not reproduce'}, {self.seconds[-1]:.0f} s",
              file=sys.stderr, flush=True)
        return reproduces


def search(arguments: argparse.Namespace) -> dict:
    opened = check_selection.open_target(arguments, arguments.target)
    with check_selection.new_output(arguments.output) as output:
        runs = Search(opened, check_selection.split_case(opened, output / "elements.json"), output)
        every = runs.reduce(list(runs.changes))
        if runs.runs[0]["outcome"] == "error":  # they give the newer end, which ran for its record
            fail("the run of all elements ended with an error; see what the adapter needs to run")
        selected = None if every is None else shorten(
            every, [runs.by_revision, runs.by_identifier, runs.one_by_one, runs.by_one_identifier], runs.reduce)
        outcomes = [entry["outcome"] for entry in runs.runs]
        result = {"document": "selection_shortening", **opened.head(arguments.case_list),
                  "searched": list(runs.changes), "held": runs.held, "selected": selected,
                  "runs": runs.runs, "counts": {outcome: outcomes.count(outcome) for outcome in sorted(set(outcomes))},
                  "minimality": "not_checked"}
        if selected is not None:
            write_new(output / SELECTION_NAME, document_bytes(
                {"document": "selection", "target": opened.target, "elements": selected}))
        lines = [f"{number},{seconds:.3f}\n" for number, seconds in enumerate(runs.seconds, start=1)]
        write_new(output / WALL_TIMES_NAME, "".join(["run,seconds\n", *lines]).encode("utf-8"))
        write_new(output / RESULT_NAME, document_bytes(result))
    return result


def report(result: dict) -> list[str]:
    counts = ", ".join(f"{count} {outcome}" for outcome, count in result["counts"].items())
    head = f"{result['target']}: {plural(len(result['searched']), 'element')}, {plural(len(result['runs']), 'run')} " \
           f"({counts})"
    if result["selected"] is None:
        return [head, "all elements together do not reproduce the target"]
    return [head, *(f"  {element}" for element in result["selected"]),
            f"{plural(len(result['selected']), 'element')} selected; that no smaller selection reproduces the "
            "target is not proven"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Shorten all elements of a case to a selection that reproduces it.")
    parser.add_argument("case_list", type=Path, help="the case list of a development stretch")
    parser.add_argument("target", help="the id of a case or of a group of the list")
    check_selection.add_options(parser)
    arguments = parser.parse_args(argv)
    result = check_selection.verdict_of(search, arguments)
    if result is None:
        return 2
    print("\n".join(report(result)))
    return 1 if result["selected"] is None else 0


if __name__ == "__main__":
    sys.exit(main())
