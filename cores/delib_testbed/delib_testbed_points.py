"""The model points of the delib-testbed adapter: the stock, and the points each stretch leaves out.

The core ships a few dozen model points per product. The adapter computes a stock of its own instead,
the same at every state: 2,000 points per product, in ``points/<product>.csv.xz``. A generator drew
them from the columns the core declares and the values it allows; none is a real contract. The stock
was drawn from a later state than those of the development stretch, so some points carry a value an
earlier state refuses or has no rule for.

One model point that cannot be computed ends a run of DeltaRecon without a result. So a stretch
computes the points of the stock that run at every state of it at which the model can be read. The
others stand in ``points/<stretch>.json``, each with the first state at which it fails and the message
of the core there. ``find_points.py`` writes that file, before any walk, from runs that keep nothing but
the failures. ``DOMAIN.md`` says what this rule means for a result.

This module uses the standard library and ``delib_testbed_stages`` beside it.
"""
from __future__ import annotations

import hashlib
import json
import lzma
from pathlib import Path

from delib_testbed_stages import MODEL_POINT_ID, PRODUCTS

POINTS = Path(__file__).resolve().parent / "points"


def stock(product: str) -> bytes:
    """The stock of a product: a CSV file whose first column is the id of the model point. No field holds a
    comma, a quote or a line break, so a line is a model point."""
    content = lzma.decompress((POINTS / f"{product}.csv.xz").read_bytes())
    if not content.startswith(f"{MODEL_POINT_ID},".encode()):
        raise ValueError(f"the stock of {product} does not begin with the column {MODEL_POINT_ID}")
    return content


def without(content: bytes, left_out: set[int]) -> bytes:
    """The table ``content`` without the model points ``left_out``."""
    header, *lines = content.splitlines(keepends=True)
    return header + b"".join(line for line in lines if int(line.partition(b",")[0]) not in left_out)


def left_out(path: Path) -> dict[str, set[int]]:
    """The points a stretch leaves out, by product, from its file ``path``."""
    products = json.loads(path.read_text("utf-8"))["products"]
    return {product: {entry["point"] for entry in entries} for product, entries in products.items()}


def of_stretch(stretch: str) -> dict[str, bytes]:
    """The model points of a stretch, by the name of their file."""
    gone = left_out(POINTS / f"{stretch}.json")
    return {f"{product.folder}.csv": without(stock(product.folder), gone[product.folder]) for product in PRODUCTS}


def digest(files: dict[str, bytes]) -> str:
    """The SHA-256 of the list ``sha256sum`` prints for ``files`` in the order of their names."""
    lines = (f"{hashlib.sha256(content).hexdigest()}  {name}\n" for name, content in sorted(files.items()))
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()
