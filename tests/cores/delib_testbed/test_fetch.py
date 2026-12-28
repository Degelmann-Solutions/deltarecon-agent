"""The scripts of the delib-testbed adapter, ``fetch.py``, ``build_environment.py`` and ``find_points.py``,
and the model points they work on, without network.

How a clone is made and checked is tested with the script of GETTSIM and the clip script, how an
environment is built in ``tests/cores/shared/``: the scripts of the cores share that work. Here stands
what this core adds: its addresses and states against the cut rule
(``test_the_clone_ends_where_the_cut_rule_says``), a clone with links the adapter reads
(``test_the_adapter_reads_the_clone_of_the_script``), the lock (``test_the_lock_holds_the_versions_of_its_source``), the
stock and the points left out (``test_the_stock_is_whole``, ``test_the_points_left_out_are_those_of_the_stretch``), the
environment with the points (``test_the_environment_holds_the_points_of_the_stretch``), and the search for the
points that fail (``test_the_points_that_fail_are_found``, ``test_what_the_document_says_of_a_product``). The scripts
are loaded by path under names of their own, because the scripts of another core have the same names.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import lzma
import os
import re
import sys
import tempfile
import tomllib
from pathlib import Path

import pytest

import delib_testbed_adapter
import delib_testbed_points
import delib_testbed_stages
from degelmann.deltarecon.protocol import Rejection

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "cores" / "delib_testbed"
RULE = ROOT / "cases" / "cut_rule.toml"
LATER, DIRECT = "testbed_kapitallebensversicherung", "testbed_sofortrente"


def load(name: str, path: Path, **modules):
    """The module at ``path``, under ``name``; ``modules`` are found under their names while it is loaded."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    before = {other: sys.modules.get(other) for other in modules}
    sys.modules.update(modules)
    try:
        spec.loader.exec_module(module)
    finally:
        for other, loaded in before.items():
            sys.modules.pop(other) if loaded is None else sys.modules.update({other: loaded})
    return module


fetch = load("delib_testbed_fetch", CORE / "fetch.py")
build = load("delib_testbed_build_environment", CORE / "build_environment.py")
find_points = load("delib_testbed_find_points", CORE / "find_points.py", fetch=fetch)
# Before a fixture replaces them.
SCRIPT_FOLDERS = fetch.REPOSITORIES, build.ENVIRONMENTS / "delib-testbed-development"
ADAPTER_FOLDERS = delib_testbed_adapter.REPOSITORIES, delib_testbed_adapter.DEFAULT_ENVIRONMENT


# --- the clone and the lock ----------------------------------------------------------------


def test_the_clone_ends_where_the_cut_rule_says():
    """The development stretch of the committed rule, and the names the adapter reads the clone by."""
    rule = tomllib.loads(RULE.read_text("utf-8"))["cores"][fetch.CLONE_NAME]
    assert rule["repository"] == fetch.REPOSITORY_URL == delib_testbed_adapter.REPOSITORY_URL
    stretch = rule["development"]
    assert (stretch["first"], stretch["last"], stretch["revisions"]) == (fetch.FIRST_STATE, fetch.LAST_STATE, 148)
    assert fetch.CLONE_NAME == delib_testbed_adapter.CORE.clone_name
    assert SCRIPT_FOLDERS == ADAPTER_FOLDERS == (
        ROOT / "repositories", ROOT / "environments" / "delib-testbed-development")
    for hint, script in ((delib_testbed_adapter.CORE.fetch_hint, "fetch.py"),
                         (delib_testbed_adapter.CORE.build_hint, "build_environment.py")):
        assert hint == f"uv run python cores/delib_testbed/{script}" and (CORE / script).is_file()


def test_the_adapter_reads_the_clone_of_the_script(standin, tmp_path, monkeypatch):
    """The clone holds the states up to the last one with their links, and no later one."""
    monkeypatch.setattr(fetch, "REPOSITORY_URL", standin.clone.as_uri())
    monkeypatch.setattr(fetch, "LAST_STATE", standin.revisions["r3"])
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    assert fetch.main(["--repositories", str(tmp_path)]) == 0
    assert fetch.problem(tmp_path / "delib-testbed", standin.revisions["r3"]) is None
    adapter = delib_testbed_adapter.DelibTestbedAdapter()
    history = adapter.history(standin.release("N", "r0"), standin.release("N", "r3"), tmp_path)
    assert [revision.id for revision in history.revisions] == [standin.revisions[name] for name in ("r1", "r2", "r3")]
    adapter.resolve(LATER, standin.release("N", "r3"), tmp_path)
    with pytest.raises(Rejection, match="holds no commit"):
        adapter.resolve(LATER, standin.release("N", "r4"), tmp_path)


def test_the_lock_holds_the_versions_of_its_source():
    """``development.in`` names every distribution with its version, and the lock holds these with their hashes
    and no other. The script installs with the time the lock was compiled with."""
    source = dict(line.split("==") for line in (CORE / "environment" / "development.in").read_text("utf-8").splitlines()
                  if line and not line.startswith("#"))
    lock = build.LOCK.read_text("utf-8")
    entries = re.findall(r"^([a-z0-9-]+)==(\S+) \\\n((?:    --hash=sha256:[0-9a-f]{64}(?: \\)?\n)+)", lock, re.MULTILINE)
    assert {name: version for name, version, _ in entries} == source and len(entries) == 10
    assert len(re.findall(r"^\S+==", lock, re.MULTILINE)) == len(entries)  # none without a hash
    pinned = build.pinned()
    assert f"--exclude-newer {pinned.cut_off} " in lock and f"--python-version {pinned.python} " in lock
    assert set(pinned.modules) == {"modelx", "numpy", "pandas"} <= set(source)


# --- the model points ----------------------------------------------------------------------


def document() -> dict:
    return json.loads((delib_testbed_points.POINTS / "development.json").read_text("utf-8"))


@pytest.mark.parametrize("product", delib_testbed_stages.PRODUCTS, ids=lambda product: product.folder)
def test_the_stock_is_whole(product):
    """2,000 points per product with ids of their own, the content the list of the points was made on, and
    in every column texts DeltaRecon reads as the kind the stage list gives."""
    content = delib_testbed_points.stock(product.folder)
    assert hashlib.sha256(content).hexdigest() == document()["stock"][product.folder]
    header, *rows = csv.reader(io.StringIO(content.decode("utf-8"), newline=""))
    assert [row[0] for row in rows] == [str(number) for number in range(1, 2001)] and content.count(b"\n") == 2001
    assert len(header) == len(set(header)) and all(len(row) == len(header) for row in rows)
    patterns = {"number": r"-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?", "date": r"\d{4}-\d\d-\d\d", "category": r"[^,\"]+",
                "key": r"[^,\"]+"}
    for name, values in zip(header, zip(*rows)):
        kind = delib_testbed_stages.column_kind(name)
        assert all(re.fullmatch(patterns[kind], value) for value in set(values)), name
        if kind == "category" and all(re.fullmatch(patterns["number"], value) for value in values):
            # Of the lists of the core these four hold numbers.
            assert set(values) <= {"0", "1"} or name in {"tariff_generation", "elect_step", "prognosis_m", "au_m_max"}


def test_the_points_left_out_are_those_of_the_stretch():
    """The list names the stretch of the fetch script and the environment of the build script. A point stands
    in it once, with a state of the stretch, and is no point of the stage."""
    listed, points = document(), delib_testbed_points.of_stretch("development")
    assert (listed["first"], listed["last"], listed["states"]) == (fetch.FIRST_STATE, fetch.LAST_STATE, 149)
    assert listed["versions"] == f"Python {build.pinned().python}, modelx 0.33.0, numpy 2.5.4, pandas 3.1.0"
    assert set(points) == {f"{product.folder}.csv" for product in delib_testbed_stages.PRODUCTS}
    for product in delib_testbed_stages.PRODUCTS:
        entries, left = listed["products"][product.folder], listed["failing"][product.folder]
        out = [entry["point"] for entry in entries]
        assert out == sorted(set(out)) and all(0 <= entry["state"] < 149 and entry["message"] for entry in entries)
        assert left[0][0] == 0 and [state for state, _ in left] == sorted({state for state, _ in left})
        ids = [int(line.partition(b",")[0]) for line in points[f"{product.folder}.csv"].splitlines()[1:]]
        assert ids == [number for number in range(1, 2001) if number not in set(out)]


def test_the_domain_text_holds_the_numbers_of_the_points():
    text, listed = (CORE / "DOMAIN.md").read_text("utf-8"), document()
    rows = re.findall(r"^\| `(\w+)` \| ([\d,]+) \| (\d+) \| (\d+)(?: to (\d+))? \|$", text, flags=re.MULTILINE)
    assert {name: [int(number.replace(",", "")) for number in (*numbers, high or numbers[-1])]
            for name, *numbers, high in rows} == {
        product: [2000 - len(entries), len(entries), min(n for _, n in listed["failing"][product]),
                  max(n for _, n in listed["failing"][product])] for product, entries in listed["products"].items()}
    out = sum(len(entries) for entries in listed["products"].values())
    assert f"| together | {20000 - out:,} | {out} | |" in text
    for product, entries in listed["products"].items():
        section = text.split(f"### `deltarecon-agent/testbed_{product}`", 1)[1].split("\n### ", 1)[0]
        assert f"Model points: {2000 - len(entries):,}." in " ".join(section.split())


def test_the_digest_is_that_of_a_list_sha256sum_prints():
    files = {"b.csv": b"2\n", "a.csv": b"1\n"}
    listed = "".join(f"{hashlib.sha256(content).hexdigest()}  {name}\n" for name, content in
                     (("a.csv", b"1\n"), ("b.csv", b"2\n")))
    assert delib_testbed_points.digest(files) == hashlib.sha256(listed.encode()).hexdigest()


def test_the_environment_holds_the_points_of_the_stretch(tmp_path, monkeypatch):
    """The script writes them beside the interpreter, and the adapter names their digest and the one of the
    lock. The commands that install the lock are not run."""
    def commands(*command: str) -> str:
        if command[:2] == ("uv", "venv"):
            (Path(command[-1]) / "bin").mkdir(parents=True)
            (Path(command[-1]) / "bin" / "python").symlink_to(sys.executable)
        elif build.environment_build.QUESTION in command:
            return json.dumps({"python": "3.12.13", "modules": dict.fromkeys(("modelx", "numpy", "pandas"), "1.0")})
        return ""

    monkeypatch.setattr(build.environment_build, "run", commands)
    assert build.main(["--environments", str(tmp_path)]) == 0
    folder, points = tmp_path / "delib-testbed-development", delib_testbed_points.of_stretch("development")
    assert {path.name: path.read_bytes() for path in (folder / "points").iterdir()} == points
    monkeypatch.setenv(delib_testbed_adapter.ENVIRONMENT_VARIABLE, str(folder))
    lock = hashlib.sha256(build.LOCK.read_bytes()).hexdigest()
    assert delib_testbed_adapter.DelibTestbedAdapter(1).environment().engine_version == (
        "delib-testbed-adapter 1, Python 3.12.13, modelx 1.0, numpy 1.0, pandas 1.0, "
        f"lock {lock[:12]}, points {delib_testbed_points.digest(points)[:12]}")


# --- the search for the points that fail ---------------------------------------------------


def test_what_the_document_says_of_a_product():
    """Per state the points that fail there, or why the state gives no result. Such a state leaves no point out."""
    found = [{7: "first", 2: "a"}, "the model cannot be read", {2: "b"}, {2: "b", 9: "late"}]
    assert find_points.product_entry(found) == {
        "products": [{"point": 2, "state": 0, "states": 3, "message": "a"},
                     {"point": 7, "state": 0, "states": 1, "message": "first"},
                     {"point": 9, "state": 3, "states": 1, "message": "late"}],
        "failing": [[0, 2], [2, 1], [3, 2]], "not_read": [{"state": 1, "message": "the model cannot be read"}]}


def test_the_points_that_fail_are_found(standin, failing_stock, tmp_path, monkeypatch, capsys):
    """On the stand-in, from ``r0`` over ``broken`` to ``repaired``: the points that fail at a state that can be
    read, on the whole stock, whatever the environment holds. What it writes gives the points of a stretch."""
    folder = tmp_path / "points"
    folder.mkdir()
    products = tuple(delib_testbed_stages.STAGES[stage] for stage in (LATER, DIRECT))
    for product in products:
        (folder / f"{product.folder}.csv.xz").write_bytes(lzma.compress(failing_stock))
    monkeypatch.setattr(delib_testbed_points, "POINTS", folder)
    monkeypatch.setattr(delib_testbed_points, "PRODUCTS", products)
    monkeypatch.setattr(find_points, "PRODUCTS", products)
    monkeypatch.setattr(find_points, "STAGES", {product.stage: product for product in products})
    output = folder / "small.json"
    assert find_points.main(["--first", standin.revisions["r0"], "--last", standin.revisions["repaired"], "--output",
                             str(output), "--repositories", str(standin.repositories), "--workers", "2"]) == 0
    listed = json.loads(output.read_text("utf-8"))
    assert listed["states"] == 3
    for product in products:
        assert [(entry["point"], entry["state"], entry["states"]) for entry in listed["products"][product.folder]] == [
            (11, 0, 2), (13, 0, 2)]
        assert listed["failing"][product.folder] == [[0, 2]]
        (unread,) = listed["not_read"][product.folder]
        assert unread["state"] == 1 and "cannot" in unread["message"]
    assert tempfile.gettempdir() not in output.read_text("utf-8")
    assert "sofortrente: 2 of 4 points stay; the most points one state alone costs: 0" in capsys.readouterr().out
    assert delib_testbed_points.left_out(output) == {product.folder: {11, 13} for product in products}
    kept = delib_testbed_points.of_stretch("small")["sofortrente.csv"]
    assert [line.split(b",")[0] for line in kept.splitlines()] == [b"point_id", b"1", b"2"]
    with pytest.raises(SystemExit, match="does not lie on the first-parent chain"):
        find_points.main(["--first", standin.revisions["r1"], "--last", standin.revisions["repaired"], "--output",
                          str(output), "--repositories", str(standin.repositories)])
