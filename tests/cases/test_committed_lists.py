"""Tests of the committed case lists, ``cases/<core>/development.json``.

A list is held against the committed cut rule and against itself. That it follows from its walks
cannot be tested here, because no walk folder is committed: calling ``cases/case_list.py`` again
where the walks lie shows it, and the tests on a real core walk one stage and compare. No test
here reads a clone or uses the network.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "cases"
LISTS = sorted(CASES.rglob("*.json"))


def load(name: str, path: Path):
    """The module at ``path``, under ``name``; neither ``cases/`` nor ``cores/<core>/`` is a package."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cut_rule = load("cut_rule", CASES / "cut_rule.py")
case_list = load("case_list", CASES / "case_list.py")


@pytest.fixture(params=LISTS, ids=lambda path: path.relative_to(CASES).as_posix())
def committed(request) -> tuple[Path, dict]:
    return request.param, json.loads(request.param.read_bytes())


def test_the_lists_of_the_development_stretches_alone_are_committed(committed):
    """The list of a held-back stretch lies outside the working tree; only its hash is committed."""
    path, document = committed
    assert (document["document"], document["stretch"]) == ("case_list", "development")
    assert path == CASES / document["core"] / "development.json"


def test_a_list_has_the_stretch_and_the_sections_of_the_rule(committed):
    """The boundaries of a stretch never change. The sections follow from the target length the list names,
    which the rule may adjust once: a list made before that stays as it is until it is made again."""
    _, document = committed
    core = cut_rule.load_rule(cut_rule.RULE)[document["core"]]
    stretch = core["development"]
    assert document["repository"] == core["repository"]
    assert document["first"] == {"state": 0, "commit": stretch["first"]}
    assert document["last"] == {"state": stretch["revisions"], "commit": stretch["last"]}
    assert [tuple(span) for span in document["sections"]] == cut_rule.sections(stretch["revisions"],
                                                                               document["target_length"])


def test_every_case_deviates_between_its_two_end_states(committed):
    _, document = committed
    stages = {entry["stage"]: entry for entry in document["stages"]}
    count = len(document["sections"])
    spans = {"cases": {(number, number) for number in range(1, count + 1)},
             "merged": set(case_list.merged_sections(count))}
    for kind, allowed in spans.items():
        for case in document[kind]:
            assert tuple(case["sections"]) in allowed and case["stage"] in stages
            assert case["group"] == "/".join((document["core"], "development", case["stage"],
                                              case_list.section_name(*case["sections"])))
            assert case["id"] == f"{case['group']}/{case['quantity']}"
            assert 0 <= case["older"]["state"] < case["newer"]["state"] <= document["last"]["state"]
            assert abs(case["sum"]) <= case["absolute_sum"]
            if case["deviating_coordinates"]:
                assert case["absolute_sum"] > 0 and 0 < case["deviating_model_points"] <= case["deviating_coordinates"]
            else:
                assert case["added_coordinates"] or case["removed_coordinates"]
    ids = [case["id"] for case in (*document["cases"], *document["merged"])]
    assert len(ids) == len(set(ids))


def test_a_search_can_select_elements_in_every_contributing_step(committed):
    """A step changes a result while the inputs are held, so a revision of it has an element that is not held."""
    _, document = committed
    for case in (*document["cases"], *document["merged"]):
        elements = {entry["revision"]: entry["elements"] for entry in case["features"]["contributing_revisions"]}
        for step in case["contributing_steps"]:
            assert sum(elements[revision] for revision in step["revisions"]) > 0


def test_the_numbers_of_a_list_are_those_of_its_cases(committed):
    _, document = committed
    assert document["counts"] == case_list.counts(document["cases"], document["merged"])
    for entry in document["stages"]:
        assert entry["counts"] == case_list.counts(
            *([case for case in document[kind] if case["stage"] == entry["stage"]] for kind in ("cases", "merged")))
    # The order is that of the stages, so the same walks give the same bytes.
    names = [entry["stage"] for entry in document["stages"]]
    assert names == sorted(set(names))
    for kind in ("cases", "merged"):
        listed = [names.index(case["stage"]) for case in document[kind]]
        assert listed == sorted(listed)


def test_a_list_names_commits_and_hashes_in_full(committed):
    _, document = committed
    commits = [document["deltarecon_agent_commit"], document["deltarecon_commit"]]
    hashes = [document["cut_rule_sha256"], *(entry["walk_result_sha256"] for entry in document["stages"])]
    assert all(re.fullmatch("[0-9a-f]{40}", commit) for commit in commits)
    assert all(re.fullmatch("[0-9a-f]{64}", digest) for digest in hashes)


def test_the_list_of_gettsim_holds_every_stage_of_its_adapter():
    """All 16 stages ran from the first state to the last without a move or a dropped section."""
    stages = load("gettsim_stages_of_the_list", ROOT / "cores" / "gettsim" / "gettsim_stages.py").STAGES
    document = json.loads((CASES / "gettsim" / "development.json").read_bytes())
    assert len(stages) == 16
    assert [entry["stage"] for entry in document["stages"]] == sorted(stages)
    for entry in document["stages"]:
        assert entry["walked"] == {"first": document["first"], "last": document["last"]}
        assert entry["did_not_run"] == entry["moves"] == entry["dropped"] == []


def test_gettsim_has_one_case_and_the_same_deviation_over_the_merged_sections():
    document = json.loads((CASES / "gettsim" / "development.json").read_bytes())
    (case,), (merged,) = document["cases"], document["merged"]
    assert case["sections"] == [1, 1] and merged["sections"] == [1, 2]
    assert case["newer"]["state"] == 17 and merged["newer"] == document["last"]
    for entry in (case, merged):
        assert entry["older"] == document["first"]
        assert (entry["stage"], entry["quantity"]) == ("gettsim_kiz", "kinderzuschlag_m_vorläufig")
        assert entry["deviating_model_points"] == entry["deviating_coordinates"] == 5
        assert entry["added_coordinates"] == entry["removed_coordinates"] == 0
    assert case["contributing_steps"] == merged["contributing_steps"]


def test_the_list_of_oasislmf_holds_every_stage_of_its_adapter():
    """All nine stages ran from the first state to the last without a move or a dropped section."""
    stages = load("oasislmf_stages_of_the_list", ROOT / "cores" / "oasislmf" / "oasislmf_stages.py").STAGES
    document = json.loads((CASES / "oasislmf" / "development.json").read_bytes())
    assert len(stages) == 9
    assert [entry["stage"] for entry in document["stages"]] == sorted(stages)
    for entry in document["stages"]:
        assert entry["walked"] == {"first": document["first"], "last": document["last"]}
        assert entry["did_not_run"] == entry["moves"] == entry["dropped"] == []


def test_oasislmf_has_three_cases_with_one_contributing_revision_each():
    document = json.loads((CASES / "oasislmf" / "development.json").read_bytes())
    assert [(case["stage"], case["sections"], case["quantity"], case["deviating_model_points"],
             [step["revisions"] for step in case["contributing_steps"]]) for case in document["cases"]] == [
        ("oasislmf_insurance", [2, 2], "loss_il", 2, [["ea63c2a81bc8e43764670c6c1c9cc8b5a9bf56b9"]]),
        ("oasislmf_insurance", [4, 4], "loss_il", 21, [["41bbe4a422abaa1b0d4e6a981199d1d24e150632"]]),
        ("oasislmf_insurance_conditions", [1, 1], "loss_il", 9, [["49fddab92f483f679891cb3c80b753b62ddada24"]])]


def test_the_two_revisions_of_oasislmf_insurance_partly_cancel_over_the_whole_stretch():
    """The later revision takes back at one model point what the earlier one changed, so over all sections
    fewer model points deviate than in the fourth section alone."""
    document = json.loads((CASES / "oasislmf" / "development.json").read_bytes())
    (whole,) = [case for case in document["merged"]
                if case["stage"] == "oasislmf_insurance" and case["sections"] == [1, 5]]
    assert whole["deviating_model_points"] == 20 and len(whole["contributing_steps"]) == 2
    assert whole["absolute_sum"] < whole["features"]["steps_absolute_sum"]


def test_the_list_of_delib_testbed_holds_every_stage_of_its_adapter():
    """All ten stages ran from the first state to the last without a move or a dropped section."""
    stages = load("delib_testbed_stages_of_the_list",
                  ROOT / "cores" / "delib_testbed" / "delib_testbed_stages.py").STAGES
    document = json.loads((CASES / "delib-testbed" / "development.json").read_bytes())
    assert len(stages) == 10
    assert [entry["stage"] for entry in document["stages"]] == sorted(stages)
    for entry in document["stages"]:
        assert entry["walked"] == {"first": document["first"], "last": document["last"]}
        assert entry["did_not_run"] == entry["moves"] == entry["dropped"] == []


def test_delib_testbed_has_fifteen_groups_and_four_with_several_contributing_revisions():
    """Per stage and section: the cases, the model points that deviate at most, and the revisions that
    contribute. The annuity paid at once (``testbed_sofortrente``) has no case."""
    document = json.loads((CASES / "delib-testbed" / "development.json").read_bytes())
    groups = {}
    for case in document["cases"]:
        groups.setdefault((case["stage"].removeprefix("testbed_"), case["sections"][0]), []).append(case)
    assert {group: (len(cases), max(case["deviating_model_points"] for case in cases),
                    len({revision for case in cases for step in case["contributing_steps"]
                         for revision in step["revisions"]}))
            for group, cases in groups.items()} == {
        ("basisrente", 3): (6, 124, 1),
        ("berufsunfaehigkeit", 3): (3, 184, 1),
        ("fondsgebundene_rentenversicherung", 2): (14, 111, 1),
        ("indexpolice", 3): (5, 154, 1),
        ("kapitallebensversicherung", 2): (13, 221, 5),
        ("kapitallebensversicherung", 3): (4, 5, 1),
        ("kapitallebensversicherung", 5): (10, 1643, 4),
        ("kapitallebensversicherung", 6): (10, 1643, 19),
        ("kapitallebensversicherung", 7): (11, 843, 18),
        ("klassische_rentenversicherung", 2): (9, 195, 1),
        ("klassische_rentenversicherung", 3): (2, 46, 1),
        ("pflegerentenversicherung", 3): (3, 159, 1),
        ("riester_rente", 2): (13, 231, 1),
        ("risikolebensversicherung", 3): (4, 162, 1),
        ("risikolebensversicherung", 5): (2, 1919, 1)}
