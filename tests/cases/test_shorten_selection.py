"""Tests of the script that shortens all elements of a case, ``cases/shorten_selection.py``.

The search is tested on sets without a core first, then on the small core and the walks of
``test_check_selection.py``, whose history is described there.
"""
from __future__ import annotations

import importlib.util
import json
from itertools import combinations
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("shorten_base", Path(__file__).with_name("test_check_selection.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
small = base.small  # the fixture with the walks and the list of the small core
check_selection = base.check_selection
shorten_selection = base.load("shorten_selection", base.CASES / "shorten_selection.py")


def singles(selected):
    return [[element] for element in selected]


def searched(elements, reproduces, levels=(singles,), needs=None):
    """What the search selects, and the sets it asked for. ``needs`` names per element the one it applies on."""
    asked = []

    def reduce(kept):
        for element in list(kept):  # in the order of the history, so one pass drops every misfit
            if (needs or {}).get(element, element) not in kept:
                kept = [other for other in kept if other != element]
        asked.append(kept)
        return kept if kept and reproduces(set(kept)) else None

    return shorten_selection.shorten(list(elements), list(levels), reduce), asked


@pytest.mark.parametrize("wanted", [set(pair) for pair in combinations(range(7), 2)] + [{3}, set(range(7))])
def test_the_search_finds_the_elements_that_are_needed(wanted):
    assert searched(range(7), lambda kept: wanted <= kept)[0] == sorted(wanted)


def test_a_change_and_its_reversal_go_together():
    """Without 1 alone, 4 does not apply; without 4 alone, the change of 1 stays. They share no identifier."""
    selected, _ = searched(range(6), lambda kept: 2 in kept and (1 in kept) == (4 in kept), needs={4: 1})
    assert selected == [2]


def test_a_group_goes_when_no_single_element_can():
    def groups(selected):
        return [group for group in ([e for e in selected if e in (0, 5)], *singles([1, 2, 3, 4])) if
                set(group) <= set(selected) and group]

    def reproduces(kept):
        return 3 in kept and (0 in kept) == (5 in kept)

    assert searched(range(6), reproduces)[0] == [0, 3, 5]
    assert searched(range(6), reproduces, (singles, groups))[0] == [3]


def test_no_unit_of_the_result_can_go():
    """A condition that is not monotone: more elements need not reproduce what fewer do."""
    def reproduces(kept):
        return {2, 5} <= kept and (7 not in kept or 8 in kept) and (1 not in kept or 6 in kept)

    selected, asked = searched(range(10), reproduces)
    assert reproduces(set(selected))
    for element in selected:
        rest = [other for other in selected if other != element]
        assert rest in asked and not reproduces(set(rest))


def test_the_places_of_a_rename_go_though_a_common_word_joins_them_to_the_cause():
    """Elements 0, 2 and 3 rename a parameter; 1 and 4 are the cause; 2 changes a word of the cause too."""
    tokens = {0: {"name"}, 1: {"rate", "word"}, 2: {"name", "word"}, 3: {"name"}, 4: {"rate"}}
    search = object.__new__(shorten_selection.Search)
    search.tokens = {str(element): changed for element, changed in tokens.items()}

    def reproduces(kept):
        return {"1", "4"} <= kept and len({"0", "2", "3"} & kept) in (0, 3)

    assert len(search.by_identifier(list("01234"))) == 1
    assert search.by_one_identifier(list("01234")) == [["0", "2", "3"], ["1", "2"], ["1", "4"]]
    levels = [search.by_identifier, search.one_by_one]
    assert searched("01234", reproduces, levels)[0] == list("01234")
    assert searched("01234", reproduces, [*levels, search.by_one_identifier])[0] == ["1", "4"]


@pytest.fixture
def shorten(small, tmp_path, capsys):
    states = json.loads((small / "states.json").read_text())

    def call(stage: str, quantity: str = "", **options):
        target = f"small/development/{stage}/section-1" + (f"/{quantity}" if quantity else "")
        walks, output = small / "walks" / stage, tmp_path / "out"
        arguments = {"older": walks / "first" / "run-record.json",
                     "newer": walks / "last" / "run" / "run-record.json", "output": output, **options}
        common = [*base.ENGINE, "--rule", str(small / "rule.toml"), "--repositories", str(small / "clones")]
        for name, value in arguments.items():
            common += [f"--{name}", str(value)]
        status = shorten_selection.main([str(small / "list.json"), target, *common])
        printed = capsys.readouterr()
        path = output / "shorten.result.json"
        call.common = common
        return status, json.loads(path.read_text()) if path.exists() else None, printed

    call.states, call.output, call.list = states, tmp_path / "out", small / "list.json"
    return call


def selected_states(shorten, result) -> list[int]:
    return [shorten.states.index(element.split(":")[0]) for element in result["selected"]]


@pytest.mark.parametrize("stage, quantity, expected", [
    ("alpha", "", [1, 2, 3]), ("alpha", "claims", [1, 3]), ("alpha", "premium", [2]),
    ("beta", "", [1, 2]), ("gamma", "", [3, 5])])
def test_the_selection_of_the_small_core(shorten, tmp_path, stage, quantity, expected):
    status, result, _ = shorten(stage, quantity)
    assert status == 0 and selected_states(shorten, result) == expected
    assert result["minimality"] == "not_checked"
    # the input data the walk holds is named and never run
    assert [element.split(":")[1] for element in result["held"]] == ["points.csv"]
    assert not any(element in entry["elements"] for entry in result["runs"] for element in result["held"])
    # every set ran once, and every one applied
    sets = [frozenset(entry["elements"]) for entry in result["runs"]]
    assert len(set(sets)) == len(sets) and "rejected" not in result["counts"]
    # the checker, which shares no search with the script, says the same
    common = list(shorten.common)
    common[common.index("--output") + 1] = str(tmp_path / "checked")
    assert check_selection.main([str(shorten.list), str(shorten.output / "selection.json"), *common]) == 0


def test_the_folder_keeps_the_documents_of_a_run_and_not_its_values(shorten):
    _, result, _ = shorten("alpha", "claims")
    folders = sorted(path.name for path in shorten.output.glob("run-*"))
    assert folders == [f"run-{entry['run']:03d}" for entry in result["runs"]]
    assert {path.name for path in (shorten.output / "run-001").iterdir()} == {
        "elements.json", "request.json", "response.json", "run-record.json"}
    assert len((shorten.output / "wall-times.csv").read_text().splitlines()) == len(result["runs"]) + 1


def test_all_elements_that_do_not_reproduce_end_the_search(shorten, monkeypatch):
    monkeypatch.setattr(check_selection, "judge", lambda opened, run: {"reproduces": False})
    status, result, printed = shorten("alpha")
    assert (status, result["selected"], len(result["runs"])) == (1, None, 1)
    assert "all elements together do not reproduce" in printed.out
    assert not (shorten.output / "selection.json").exists()


def test_no_verdict_leaves_no_folder(shorten, monkeypatch):
    status, result, printed = shorten("alpha", newer=shorten.list.parent / "walks/alpha/first/run-record.json")
    assert (status, result) == (2, None) and "the newer record is no run of" in printed.err

    def broken(opened, run):
        raise KeyError("left")

    monkeypatch.setattr(check_selection, "judge", broken)
    status, result, printed = shorten("alpha")
    assert (status, result) == (2, None) and "error: no verdict, KeyError" in printed.err
    assert not shorten.output.exists()
