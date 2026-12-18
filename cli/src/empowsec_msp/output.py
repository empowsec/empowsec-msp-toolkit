"""Output as an aligned text table, JSON or CSV.

CSV cells that start with ``=``, ``+``, ``-``, ``@``, a tab or a carriage return are prefixed with an
apostrophe, so a spreadsheet or PSA import never runs them as formulas (company and user names come from
many people). Numbers are written as numbers.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, TextIO

FORMATS = ("table", "json", "csv")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

Row = Mapping[str, Any]


def flatten(item: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    """Nested objects become dotted keys: ``{"seats": {"used": 4}}`` -> ``{"seats.used": 4}``."""
    flat: dict[str, Any] = {}
    for key, value in item.items():
        name = f"{prefix}{key}"
        if isinstance(value, Mapping):
            flat.update(flatten(value, f"{name}."))
        else:
            flat[name] = value
    return flat


def text(value: Any) -> str:
    """A cell for the table and CSV output."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(value)
    if isinstance(value, (list, tuple, dict)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def csv_safe(value: Any) -> str:
    cell = text(value)
    if isinstance(value, str) and cell.startswith(_FORMULA_PREFIXES):
        return "'" + cell
    return cell


def _columns(rows: Sequence[Row], columns: Sequence[str] | None) -> list[str]:
    if columns:
        return list(columns)
    seen: dict[str, None] = {}
    for row in rows:
        for key in row:
            seen.setdefault(key, None)
    return list(seen)


def render_rows(rows: Iterable[Row], fmt: str, stream: TextIO, columns: Sequence[str] | None = None) -> None:
    """Write a list of records. ``columns`` picks and orders the columns of table and CSV output."""
    records = list(rows)
    if fmt == "json":
        stream.write(json.dumps([dict(row) for row in records], indent=2) + "\n")
        return
    materialized = [flatten(row) for row in records]
    names = _columns(materialized, columns)
    if fmt == "csv":
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(names)
        for row in materialized:
            writer.writerow([csv_safe(row.get(name)) for name in names])
        return
    _table(names, [[text(row.get(name)) for name in names] for row in materialized], stream)


def render_object(item: Row, fmt: str, stream: TextIO) -> None:
    """Write one record: key/value lines as a table, the object as JSON, one row as CSV."""
    if fmt == "json":
        stream.write(json.dumps(dict(item), indent=2) + "\n")
        return
    flat = flatten(item)
    if fmt == "csv":
        render_rows([flat], "csv", stream)
        return
    _table(["field", "value"], [[key, text(value)] for key, value in flat.items()], stream, header=False)


def _table(names: Sequence[str], cells: Sequence[Sequence[str]], stream: TextIO, *, header: bool = True) -> None:
    if not cells and header:
        stream.write("(no results)\n")
        return
    widths = [len(name) if header else 0 for name in names]
    for row in cells:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines: list[Sequence[str]] = []
    if header:
        lines.append(names)
        lines.append(["-" * width for width in widths])
    lines.extend(cells)
    for line in lines:
        stream.write("  ".join(cell.ljust(widths[index]) for index, cell in enumerate(line)).rstrip() + "\n")
