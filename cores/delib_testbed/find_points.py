"""Find the model points of the stock that a stretch cannot use.

    uv run python cores/delib_testbed/find_points.py [--first COMMIT --last COMMIT --output FILE]
        [--repositories FOLDER] [--runs N] [--workers N]

A run of DeltaRecon in which one model point fails has no result. So a stretch computes the points of the
stock that run at every state at which the model of their product can be read (``delib_testbed_points``).
This script finds the others before any walk. It computes every product at every state of the stretch
on the whole stock, with the worker and in the environment of the adapter, and keeps nothing but the
failures: no value is written or read. States that hold the same files of a product are computed once.

Without options it writes ``points/development.json``, from which ``build_environment.py`` builds the
points of the development stretch: build the environment again afterwards. A held-back stretch needs all
three options of the first line and the full clone; its file belongs outside the working tree until the
stretch is opened.

The file is a JSON document:

- ``first``, ``last`` and ``states``: the end states of the stretch and the number of its states, which are
  counted from 0;
- ``versions``: Python and the modules of the environment;
- ``stock``: the SHA-256 of the stock of each product;
- ``products``: per product the points left out, each with ``state``, the first state at which it fails,
  ``states``, how many of the states it fails at, and ``message``, the failure at that first state;
- ``failing``: per product the pairs of a state and the number of points that fail there, for state 0 and
  every state at which that number changes;
- ``not_read``: per product the states that give no result for any point, with the reason. They leave no
  point out.

On standard output it says per product how many points stay, and the most points a single state costs:
those that fail there and nowhere else. ``--runs`` runs take place at a time, each with ``--workers``
processes. The development stretch takes about half an hour on 24 threads.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.append(str(HERE))

import delib_testbed_adapter
import delib_testbed_points
import fetch
from delib_testbed_stages import PRODUCTS, STAGES

CORE = delib_testbed_adapter.CORE


def chain(git_dir: Path, first: str, last: str) -> list[str]:
    """The states of a stretch: the first-parent chain from ``first`` to ``last``, both included."""
    listed = CORE.git(git_dir, "rev-list", "--first-parent", "--reverse", last).stdout.decode("ascii").split()
    if first not in listed:
        raise SystemExit(f"error: {first} does not lie on the first-parent chain of {last}")
    return listed[listed.index(first):]


def failures(adapter, environment, git_dir: Path, stage: str, state) -> dict[int, str] | str:
    """The message of each point of the stock that fails at ``state``, or why no point has a result."""
    with tempfile.TemporaryDirectory(prefix="delib-testbed-points-") as scratch:
        try:
            session = adapter.session(git_dir, stage, state, environment, Path(scratch), {})
            outcomes = session.run(session.model_point_ids(), values=False)
        except RuntimeError as error:
            return str(error)
    return {int(point): outcome for point, outcome in outcomes.items() if isinstance(outcome, str)}


def product_entry(found: list[dict[int, str] | str]) -> dict:
    """What the document says of a product, from the failures at each state."""
    entry = {"products": {}, "failing": [], "not_read": []}
    for number, failed in enumerate(found):
        if isinstance(failed, str):
            entry["not_read"].append({"state": number, "message": failed})
            continue
        for point, message in failed.items():
            entry["products"].setdefault(point, {"point": point, "state": number, "states": 0, "message": message})
            entry["products"][point]["states"] += 1
        if not entry["failing"] or entry["failing"][-1][1] != len(failed):
            entry["failing"].append([number, len(failed)])
    return entry | {"products": [entry["products"][point] for point in sorted(entry["products"])]}


def written(document: dict) -> str:
    """The document as JSON, with one line per entry of a list."""
    parts = []
    for name, value in document.items():
        if isinstance(value, dict):
            inner = []
            for key, entries in value.items():
                text = json.dumps(entries, ensure_ascii=False)
                if isinstance(entries, list) and entries:
                    text = "[\n" + ",\n".join(f"   {json.dumps(e, ensure_ascii=False)}" for e in entries) + "\n  ]"
                inner.append(f"  {json.dumps(key)}: {text}")
            parts.append(f" {json.dumps(name)}: {{\n" + ",\n".join(inner) + "\n }")
        else:
            parts.append(f" {json.dumps(name)}: {json.dumps(value)}")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Find the model points of the stock that a stretch cannot use.")
    parser.add_argument("--first", default=fetch.FIRST_STATE, help="the first state (default: development)")
    parser.add_argument("--last", default=fetch.LAST_STATE, help="the last state (default: development)")
    parser.add_argument("--output", type=Path, default=delib_testbed_points.POINTS / "development.json")
    parser.add_argument("--repositories", type=Path, default=delib_testbed_adapter.REPOSITORIES)
    parser.add_argument("--runs", type=int, default=9, help="how many runs at a time (default: 9)")
    parser.add_argument("--workers", type=int, default=4, help="processes per run (default: 4)")
    arguments = parser.parse_args(argv)

    adapter = delib_testbed_adapter.DelibTestbedAdapter(arguments.workers)
    git_dir = CORE.clone(arguments.repositories)
    CORE.refuse_cut_off(git_dir, arguments.repositories)
    states = chain(git_dir, arguments.first, arguments.last)
    stock = {product.folder: delib_testbed_points.stock(product.folder) for product in PRODUCTS}
    environment = adapter.environment()
    document = {"first": arguments.first, "last": arguments.last, "states": len(states),
                "versions": environment.versions,
                "stock": {name: hashlib.sha256(content).hexdigest() for name, content in stock.items()},
                "products": {}, "failing": {}, "not_read": {}}
    with tempfile.TemporaryDirectory(prefix="delib-testbed-stock-") as folder:
        (Path(folder) / delib_testbed_adapter.POINTS).mkdir()
        for name, content in stock.items():
            (Path(folder) / delib_testbed_adapter.POINTS / f"{name}.csv").write_bytes(content)
        whole = replace(environment, folder=Path(folder))  # the same interpreter, with the whole stock
        with ThreadPoolExecutor(arguments.runs) as pool:
            running = {}
            for stage in STAGES:
                located = [adapter.locate(git_dir, stage, state, state) for state in states]
                keys = [(stage, *sorted(state.files.items()), *state.links) for state in located]
                for key, state in zip(keys, located):
                    if key not in running:
                        running[key] = pool.submit(failures, adapter, whole, git_dir, stage, state)
                running[stage] = keys
            for stage, product in STAGES.items():
                found = [running[key].result() for key in running[stage]]
                entry = product_entry(found)
                for member in ("products", "failing", "not_read"):
                    document[member][product.folder] = entry[member]
                points = len(stock[product.folder].splitlines()) - 1
                alone = [0] * len(states)
                for left in entry["products"]:
                    if left["states"] == 1:
                        alone[left["state"]] += 1
                print(f"{product.folder}: {points - len(entry['products'])} of {points} points stay; the most points "
                      f"one state alone costs: {max(alone)}; states without a result: {len(entry['not_read'])}",
                      flush=True)
    arguments.output.write_text(written(document), "utf-8")
    print(f"written: {arguments.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
