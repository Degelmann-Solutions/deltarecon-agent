"""Check whether a selection of elements reproduces the deviation of a case.

    uv run python cases/check_selection.py <case list> <selection> --older RECORD --newer RECORD
        --output FOLDER --engine MODULE:CLASS [--engine-path FOLDER] [--workers N]
        [--repositories FOLDER] [--rule FILE]

This is the first of the two conditions an explanation has to meet, see "What counts as an
explanation" in the README: applied to the older end of the case, the selected elements alone must
give the newer end. The second one, that no proper subset does so, is not checked here. A selection
that fails is refuted; one that passes is not confirmed yet, and the result says so.

The selection is a JSON document that whoever searched writes, an agent or a program:

    {"document": "selection", "target": "<id of a case or of a group>", "elements": ["<element ID>", ...]}

The target is an id of the list, over merged sections included. For a case its one quantity has to be
reproduced, for a group every quantity of its cases by the same selection. An element ID is the one
DeltaRecon's ``elements`` and ``isolate`` give; it starts with the revision. The order does not matter.

``--older`` and ``--newer`` name the run records of the two ends of the case. Both must be full runs
of the states the list names, without enabled changes, on the input data of the first state of the
stretch where the adapter can hold input data, and under the present version of the adapter. They are
compared first: their difference has to be the one the list states, with the same sums and counts, so
that no verdict rests on other results than those of the walk.

The script then splits every revision between the two ends into its elements, as ``elements --older
--newer`` does, runs the selected ones in the order of the history on the older end, on all model
points, and compares the run with the newer end under the tolerance of the list. The selection
reproduces the target when no coordinate of a target quantity deviates, a model point in one period,
and no coordinate is added or removed. Sums decide nothing. A run that is rejected because the
elements do not apply without one that is left out (``elements_not_applicable``), or in which the core
fails, reproduces nothing. A run that ends with an error is repeated once; two different errors stop the
script. Any other rejection is no verdict on the selection and stops the script.

An element of a class whose input data the walk holds, or one that is none of the case, is refused
before any run. Quantities of the stage outside the target that deviate are named in the result; they
do not count against the selection, because the case does not ask for them.

The output folder must not exist. It gets the run in ``run/`` and ``check.result.json``: the target,
the selection, the outcome of the run, ``reproduces``, per target quantity what is left of the
deviation, and ``minimality`` as ``not_checked``. The exit status is 0 when the selection reproduces
the target, 1 when it does not, and 2 when there is no verdict, with a line that starts with ``error:``.

Only the list of a development stretch is accepted so far. The script uses the standard library, the
``git`` command, ``cut_rule.py`` beside it and DeltaRecon, some of whose functions are internal, so a
new pin of DeltaRecon can break it. It imports nothing from ``cores/``.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import cut_rule
from cut_rule import fail, plural
from degelmann.deltarecon.derive import SpanResult, derive_span
from degelmann.deltarecon.documents import artifact_reference, document_bytes, same_release, sha256_file, write_new
from degelmann.deltarecon.engine_selection import engine_class
from degelmann.deltarecon.protocol import Engine, Rejection, UsageError
from degelmann.deltarecon.regression import read_regression_input
from degelmann.deltarecon.replay import RecordedRun
from degelmann.deltarecon.run import RunResult, run_request, run_request_document
from degelmann.deltarecon.walk import as_checked, compare_in_memory, exact_sums, flags
from degelmann.deltarecon.compare import CheckedRun

RESULT_NAME = "check.result.json"
NOT_APPLICABLE = "elements_not_applicable"


def read_json(path: Path, document: str) -> dict:
    try:
        content = json.loads(path.read_bytes())
    except (OSError, ValueError) as error:
        fail(f"{path} cannot be read as a {document}: {error}")
    if not isinstance(content, dict) or content.get("document") != document:
        fail(f"{path} is no {document}")
    return content


def read_selection(path: Path) -> tuple[str, list[str]]:
    """The target and the element IDs of a selection."""
    selection = read_json(path, "selection")
    target, elements = selection.get("target"), selection.get("elements")
    if set(selection) != {"document", "target", "elements"} or not isinstance(target, str):
        fail(f"{path} must have the members document, target and elements, and no other")
    if not isinstance(elements, list) or not elements or not all(isinstance(entry, str) for entry in elements):
        fail(f"{path} must name at least one element ID; the older end alone never reproduces a case")
    if len(set(elements)) != len(elements):
        fail(f"{path} names an element ID more than once")
    return target, elements


def target_cases(case_list: dict, target: str) -> list[dict]:
    """The case with the id ``target``, or the cases of the group with that id."""
    cases = [*case_list["cases"], *case_list["merged"]]
    found = [case for case in cases if case["id"] == target] or [case for case in cases if case["group"] == target]
    if not found:
        fail(f"the list holds neither a case nor a group {target}")
    return found


def measure(stage: str, tolerance: dict, left: CheckedRun, right: CheckedRun) -> dict[str, dict]:
    """Per quantity of the stage how ``right`` differs from ``left``, counted as in the case list."""
    compared, rows = compare_in_memory(stage, "check", tolerance, left, right)
    if compared["outcome"] != "compared":
        fail(f"two runs of {stage} cannot be compared: {compared['diagnostics'][0]['message']}")
    names = [quantity["name"] for quantity in left.response["quantities"]]
    added, removed = (sum(entry["last_period"] - entry["first_period"] + 1 for entry in compared[side])
                      for side in ("added", "removed"))
    points: dict[str, list[str]] = {name: [] for name in names}
    for row in rows:
        points[row["quantity"]].append(row["model_point_id"])
    return {name: {"deviates": deviates, "sum": total, "absolute_sum": size,
                   "deviating_model_points": len(set(points[name])), "deviating_coordinates": len(points[name]),
                   "added_coordinates": added, "removed_coordinates": removed}
            for name, deviates, total, size in zip(names, flags(compared, rows, names),
                                                   *exact_sums(left, right, names))}


def read_end(path: Path, side: str, case: dict, first: str, engine: Engine, repositories: Path) -> RecordedRun:
    """The recorded run of one end of the case, once it is a full run of the state the list names."""
    recorded = read_regression_input(path, engine.stages)
    stage, commit, release = case["stage"], case[side]["commit"], recorded.request["release"]
    if recorded.record["stage"] != stage:
        fail(f"the {side} record is of the stage {recorded.record['stage']}, the case of {stage}")
    if recorded.request["selection"]["mode"] != "full":
        fail(f"the {side} record must hold a run of all model points")
    expected = engine.describe(stage, release["label"], commit, {}, repositories, first)
    if not same_release(release, expected):
        fail(f"the {side} record is no run of {commit}, the {side} end of the case, on the input data of the first "
             "state of the stretch and under the present version of the adapter")
    return recorded


def check_ends(cases: list[dict], tolerance: dict, older: RecordedRun, newer: RecordedRun) -> None:
    """The two runs differ as the list says, in each quantity of the target."""
    measured = measure(cases[0]["stage"], tolerance, as_checked(older), as_checked(newer))
    for case in cases:
        found = measured[case["quantity"]]
        wrong = [name for name in found if name != "deviates" and found[name] != case[name]]
        if wrong:
            fail(f"the two recorded runs do not differ as the list says for {case['id']}: {wrong[0]} is "
                 f"{found[wrong[0]]}, in the list {case[wrong[0]]}")


@dataclass
class Opened:
    """A case or a group once its two recorded ends passed every check, and the engine to run on it."""

    target: str
    cases: list[dict] = field(repr=False)
    tolerance: dict = field(repr=False)
    engine: Engine = field(repr=False)
    repositories: Path
    older: RecordedRun = field(repr=False)
    newer: RecordedRun = field(repr=False)

    @property
    def case(self) -> dict:
        """One case of the target; the stage and the two ends are the same in all of them."""
        return self.cases[0]

    def head(self, case_list: Path) -> dict:
        """The members that say in a result what it is about."""
        return {"case_list_sha256": sha256_file(case_list), "target": self.target, "stage": self.case["stage"],
                "older": self.case["older"], "newer": self.case["newer"], "tolerance": self.tolerance}


def open_target(arguments: argparse.Namespace, target: str) -> Opened:
    """The target in the list, its clone, its adapter and its two recorded ends, each checked."""
    case_list = read_json(arguments.case_list, "case_list")
    if case_list["stretch"] != "development":
        fail(f"the list is of the {case_list['stretch']} stretch; only a development stretch can be checked so far")
    cases = target_cases(case_list, target)
    case, name = cases[0], case_list["core"]
    (tolerance,) = [stage["tolerance"] for stage in case_list["stages"] if stage["stage"] == case["stage"]]
    cores = cut_rule.load_rule(arguments.rule)
    if name not in cores:
        fail(f"the rule names no core {name}")
    given = arguments.repositories or cut_rule.REPOSITORIES
    cut_rule.open_clone(name, cores[name], arguments.rule, given, True)
    cls = engine_class(arguments.engine, arguments.engine_path)
    engine = cls() if arguments.workers is None else cls(arguments.workers)
    repositories = engine.repositories_folder(given)
    first = case_list["first"]["commit"]
    older, newer = (read_end(path, side, case, first, engine, repositories)
                    for path, side in ((arguments.older, "older"), (arguments.newer, "newer")))
    check_ends(cases, tolerance, older, newer)
    return Opened(target, cases, tolerance, engine, repositories, older, newer)


def split_case(opened: Opened, path: Path) -> SpanResult:
    """The elements of every revision between the two ends, their manifest written to ``path``."""
    case = opened.case
    return derive_span(opened.engine, path, stage=case["stage"], label=opened.older.request["release"]["label"],
                       older=case["older"]["commit"], newer=case["newer"]["commit"],
                       repositories=opened.repositories)


def held_classes(engine: Engine) -> set[str]:
    """The classes of the input data, which the walks hold where the adapter can."""
    return set().union(*engine.holdable.values())


def run_elements(opened: Opened, folder: Path, manifest: Path, run_id: str, enabled: list[str]) -> RunResult:
    """Run ``enabled``, in the order of the history, on the older end and all model points, in ``folder``, which
    holds the manifest.

    The outcome ``error`` does not say whether the selected elements break the state or the computer failed, for
    example when memory ran out. Such a run is repeated once, in a folder beside the first. What the second one
    gives counts, and an error only when it is the same one; two different ones are no verdict."""
    run = run_once(opened, folder, manifest, run_id, enabled)
    if run.outcome != "error":
        return run
    again = folder.with_name(f"{folder.name}-repeated")
    again.mkdir()
    write_new(again / manifest.name, manifest.read_bytes())
    repeated = run_once(opened, again, again / manifest.name, run_id, enabled)
    if repeated.outcome == "error" and repeated.response["diagnostics"] != run.response["diagnostics"]:
        fail(f"two runs of the same selection end with different errors: {run.response['diagnostics'][0]['message']} "
             f"/ {repeated.response['diagnostics'][0]['message']}")
    return repeated


def run_once(opened: Opened, folder: Path, manifest: Path, run_id: str, enabled: list[str]) -> RunResult:
    request = run_request_document(
        opened.case["stage"], run_id, opened.older.request["release"],
        {"enabled": enabled, "manifest": artifact_reference(folder, manifest)},
        opened.older.request["selection"], f"the request of {run_id}")
    write_new(folder / "request.json", document_bytes(request))
    return run_request(folder / "request.json", opened.engine, opened.repositories)


def judge(opened: Opened, run: RunResult) -> dict:
    """Whether a run of selected elements reproduces the target, and what is left where the run succeeded."""
    codes = [diagnostic["code"] for diagnostic in run.response.get("diagnostics", [])]
    if run.outcome == "rejected" and codes != [NOT_APPLICABLE]:
        fail(f"the run of the selection was rejected: {run.response['diagnostics'][0]['message']}")
    if run.outcome != "succeeded":
        return {"reproduces": False}
    left = measure(opened.case["stage"], opened.tolerance, CheckedRun(run.response, run.values),
                   as_checked(opened.newer))
    wanted = [case["quantity"] for case in opened.cases]
    return {"reproduces": not any(left[quantity]["deviates"] for quantity in wanted),
            "left": {quantity: left[quantity] for quantity in wanted},
            "other_quantities": [quantity for quantity, entry in left.items()
                                 if entry["deviates"] and quantity not in wanted]}


def run_selection(opened: Opened, elements: list[str], output: Path) -> tuple[list[str], RunResult]:
    """Run ``elements`` on the older end, in ``output/run``."""
    folder = output / "run"
    folder.mkdir()
    manifest = split_case(opened, folder / "elements.json")
    changes = manifest.manifest["changes"]
    classes = {change["id"]: change["class"] for change in changes}
    unknown = [element for element in elements if element not in classes]
    if unknown:
        fail(f"{unknown[0]} is no element of a revision between the two ends of the case")
    held = held_classes(opened.engine)
    wrong = [element for element in elements if classes[element] in held]
    if wrong:
        fail(f"{wrong[0]} changes the input data, which the walk holds; no selection can name it")
    chosen = set(elements)
    enabled = [change["id"] for change in changes if change["id"] in chosen]  # in the order of the history
    return enabled, run_elements(opened, folder, manifest.manifest_path, "selection", enabled)


@contextmanager
def new_output(path: Path) -> Iterator[Path]:
    """A new output folder, which goes again when there is no verdict, so that it does not block the next attempt."""
    output = path.resolve()
    output.mkdir(parents=True)
    try:
        yield output
    except BaseException:
        shutil.rmtree(output, ignore_errors=True)
        raise


def check(arguments: argparse.Namespace) -> dict:
    target, elements = read_selection(arguments.selection)
    opened = open_target(arguments, target)
    with new_output(arguments.output) as output:
        enabled, run = run_selection(opened, elements, output)
        verdict = judge(opened, run)
        result = {"document": "selection_check", **opened.head(arguments.case_list), "elements": enabled,
                  "run": {"outcome": run.outcome, "response": artifact_reference(output, run.response_path)}}
        if run.outcome != "succeeded":
            result["run"]["diagnostics"] = run.response.get("diagnostics", [])
            result["run"]["failed_model_points"] = len(run.response.get("failed_model_points", []))
        result |= verdict | {"minimality": "not_checked"}
        write_new(output / RESULT_NAME, document_bytes(result))
    return result


def report(result: dict) -> list[str]:
    lines = [f"{result['target']}: {plural(len(result['elements']), 'element')}, run {result['run']['outcome']}"]
    for diagnostic in result["run"].get("diagnostics", []):
        lines.append(f"  {diagnostic['code']}: {diagnostic['message']}")
    if result["run"].get("failed_model_points"):
        lines.append(f"  {plural(result['run']['failed_model_points'], 'model point')} failed")
    for name, entry in result.get("left", {}).items():
        if entry["deviates"]:
            lines.append(f"  {name} still deviates: {plural(entry['deviating_coordinates'], 'coordinate')} of "
                         f"{plural(entry['deviating_model_points'], 'model point')}, {entry['added_coordinates']} "
                         f"added, {entry['removed_coordinates']} removed")
    if result.get("other_quantities"):
        lines.append(f"  outside the target, these deviate: {', '.join(result['other_quantities'])}")
    return lines + ["reproduces the target; that no smaller selection does is not checked" if result["reproduces"]
                    else "does not reproduce the target"]


def add_options(parser: argparse.ArgumentParser) -> None:
    """The options of every script that runs selections of a case."""
    parser.add_argument("--older", type=Path, required=True, metavar="RECORD", help="the run record of the older end")
    parser.add_argument("--newer", type=Path, required=True, metavar="RECORD", help="the run record of the newer end")
    parser.add_argument("--output", type=Path, required=True, metavar="FOLDER", help="the folder to write")
    parser.add_argument("--engine", metavar="MODULE:CLASS", help="the adapter, as on the commands of DeltaRecon")
    parser.add_argument("--engine-path", metavar="FOLDER", help="the folder that holds the module of the adapter")
    parser.add_argument("--workers", type=int, metavar="N", help="as on the commands of DeltaRecon")
    parser.add_argument("--repositories", type=Path, metavar="FOLDER",
                        help="the folder that holds the clipped clone (default: repositories/ of this repository)")
    parser.add_argument("--rule", type=Path, default=cut_rule.RULE, help="the cut rule")


def verdict_of(call: Callable[[argparse.Namespace], dict], arguments: argparse.Namespace) -> dict | None:
    """The result of ``call``, or ``None`` once the reason why there is no verdict is printed."""
    try:
        if arguments.output.exists():
            fail(f"{arguments.output} exists already; no file is overwritten")
        return call(arguments)
    except (Rejection, UsageError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
    except SystemExit as stop:  # fail(): status 1 would read as a verdict
        print(stop.code, file=sys.stderr)
    except Exception as error:  # noqa: BLE001  (a list without a member, a fault of an adapter: no verdict either)
        traceback.print_exc()
        print(f"error: no verdict, {type(error).__name__}: {error}", file=sys.stderr)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check whether a selection of elements reproduces a case.")
    parser.add_argument("case_list", type=Path, help="the case list of a development stretch")
    parser.add_argument("selection", type=Path, help="the selection, a JSON document")
    add_options(parser)
    arguments = parser.parse_args(argv)
    result = verdict_of(check, arguments)
    if result is None:
        return 2
    print("\n".join(report(result)))
    return 0 if result["reproduces"] else 1


if __name__ == "__main__":
    sys.exit(main())
