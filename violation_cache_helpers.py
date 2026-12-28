"""SQLite representation of complete violation cache results."""

import math
import sqlite3
from dataclasses import dataclass, fields
from typing import Literal, get_args, get_origin, get_type_hints

from models import Severity, Violation

_COLUMN_ALIASES = {"column": "column_num"}


@dataclass(frozen=True)
class _ViolationColumn:
    """Derive the SQLite column and decoder from a Violation field."""

    field_name: str
    nullable: bool
    value_types: tuple

    @property
    def name(self) -> str:
        return _COLUMN_ALIASES.get(self.field_name, self.field_name)

    @property
    def definition(self) -> str:
        # BLOB affinity keeps the distinction between integers and integral floats.
        sql_type = {(int,): "INTEGER", (int, float): "BLOB"}.get(self.value_types, "TEXT")
        return f"{self.name} {sql_type}" + ("" if self.nullable else " NOT NULL")

    def decode(self, value: str | int | float | None) -> str | int | float | Severity | None:
        if value is None and self.nullable:
            return None
        if self.value_types == (Severity,) and isinstance(value, str):
            return Severity(value)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"Nonfinite cached violation field: {self.name}")
        if type(value) in self.value_types:
            return value
        if any(get_origin(expected) is Literal and value in get_args(expected) for expected in self.value_types):
            return value
        raise ValueError(f"Invalid cached violation field: {self.name}")


def _column_for(field_name: str, annotation: type, nullable: bool) -> _ViolationColumn:
    value_types = tuple(kind for kind in get_args(annotation) if kind is not type(None)) if nullable else (annotation,)
    return _ViolationColumn(field_name, nullable, value_types)


_FIELD_TYPES = get_type_hints(Violation)
_VIOLATION_COLUMNS = tuple(
    _column_for(field.name, _FIELD_TYPES[field.name], field.default is None) for field in fields(Violation)
)
VIOLATION_COLUMNS = ", ".join(column.name for column in _VIOLATION_COLUMNS)
VIOLATION_DEFINITIONS = ", ".join(column.definition for column in _VIOLATION_COLUMNS)
VIOLATION_PLACEHOLDERS = ", ".join("?" for _ in _VIOLATION_COLUMNS)


def violation_values(violation: Violation) -> tuple[str | int | float | None, ...]:
    """Bind all finding values in the shared SQLite column order."""
    values = []
    for column in _VIOLATION_COLUMNS:
        field_value = getattr(violation, column.field_name)
        value = field_value.value if isinstance(field_value, Severity) else field_value
        column.decode(value)
        values.append(value)
    return tuple(values)


def _row_to_violation(row: tuple) -> Violation:
    fields_by_name = {
        column.field_name: column.decode(value)
        for column, value in zip(_VIOLATION_COLUMNS, row, strict=True)
    }
    return Violation(**fields_by_name)


@dataclass(frozen=True)
class CachedResults:
    """Findings and analyzed paths from one SQLite snapshot."""

    violations: list[Violation]
    file_paths: list[str]

    @classmethod
    def read(cls, connection: sqlite3.Connection) -> "CachedResults":
        rows = connection.execute(f"SELECT {VIOLATION_COLUMNS} FROM violations ORDER BY id")
        violations = [_row_to_violation(row) for row in rows]
        file_paths = [path for (path,) in connection.execute("SELECT file_path FROM file_paths ORDER BY rowid")]
        if not all(isinstance(path, str) and path for path in file_paths):
            raise ValueError("Invalid cached analyzed file path")
        return cls(violations, file_paths)
