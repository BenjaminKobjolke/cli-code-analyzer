"""Load, validate, and combine dart_code_linter JSON reports."""

import csv
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from models import Violation
from rules.dart_code_linter_scope import canonical_report_path


@dataclass(frozen=True)
class MetricMeasurement:
    """One validated metric emitted by dart_code_linter."""

    metric_id: str
    value: int | float


@dataclass(frozen=True)
class MetricsRecord:
    """Validated measurements associated with one Dart source file."""

    path: str
    file_metrics: tuple[MetricMeasurement, ...]
    classes: tuple[tuple[str, tuple[MetricMeasurement, ...]], ...]
    functions: tuple[tuple[str, tuple[MetricMeasurement, ...]], ...]


def load_metrics_records(report_path: Path) -> list[MetricsRecord]:
    """Read a complete report or raise ValueError instead of returning clean output."""
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read metrics report {report_path}: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        raise ValueError(f"invalid metrics report {report_path}: records must be a list")
    return [_parse_record(record, index, report_path) for index, record in enumerate(data["records"])]


def merge_metrics_records(
    batches: list[list[MetricsRecord]], package_root: Path
) -> list[MetricsRecord]:
    """Merge batches in order, retaining the first record for each canonical file."""
    records: dict[Path, MetricsRecord] = {}
    for batch in batches:
        for record in batch:
            identity = canonical_report_path(record.path, package_root)
            records.setdefault(identity, record)
    return list(records.values())


def write_metrics_csv(
    output_file: Path, violations: list[Violation], max_errors: int | None
) -> None:
    """Write the existing Dart metrics CSV format after aggregation and severity filtering."""
    pattern = r"^(.+?) = ([\d.]+) [<>]= ([\d.]+) \(threshold\)(?: in (.+))?$"
    rows = []
    for violation in violations:
        if match := re.match(pattern, violation.message):
            rows.append({
                "file_path": violation.file_path,
                "metric": match.group(1),
                "value": float(match.group(2)),
                "threshold": float(match.group(3)),
                "severity": violation.severity.value,
                "context": match.group(4) or "",
            })
    if max_errors and len(rows) > max_errors:
        severity_order = {"ERROR": 0, "WARNING": 1, "INFO": 2}
        rows.sort(key=lambda row: (severity_order.get(row["severity"], 3), -row["value"]))
        rows = rows[:max_errors]
    if not rows:
        return
    with output_file.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file_path", "metric", "value", "threshold", "severity", "context"])
        for row in rows:
            writer.writerow([row[key] for key in ("file_path", "metric", "value", "threshold", "severity", "context")])


def _parse_record(value: object, index: int, report_path: Path) -> MetricsRecord:
    record = value if isinstance(value, dict) else {}
    path = record.get("path")
    if not isinstance(path, str) or not path.strip():
        raise ValueError(f"invalid record {index} in {report_path}: path must be a non-empty string")
    file_metrics = _parse_metrics(record.get("fileMetrics", []), f"record {index} fileMetrics", report_path)
    classes = _parse_named_metrics(record.get("classes", {}), f"record {index} classes", report_path)
    functions = _parse_named_metrics(record.get("functions", {}), f"record {index} functions", report_path)
    return MetricsRecord(path.replace("\\", "/"), file_metrics, classes, functions)


def _parse_named_metrics(value: object, context: str, report_path: Path) -> tuple[tuple[str, tuple[MetricMeasurement, ...]], ...]:
    if not isinstance(value, dict):
        raise ValueError(f"invalid {context} in {report_path}: expected an object")
    parsed = []
    for name, item in value.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            raise ValueError(f"invalid {context} entry in {report_path}")
        parsed.append((name, _parse_metrics(item.get("metrics", []), f"{context}.{name}.metrics", report_path)))
    return tuple(parsed)


def _parse_metrics(value: object, context: str, report_path: Path) -> tuple[MetricMeasurement, ...]:
    if not isinstance(value, list):
        raise ValueError(f"invalid {context} in {report_path}: expected a list")
    parsed = []
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("metricsId"), str):
            raise ValueError(f"invalid metric in {context} ({report_path})")
        number = item.get("value")
        is_number = isinstance(number, (int, float)) and not isinstance(number, bool)
        if not is_number or not math.isfinite(number):
            raise ValueError(f"invalid numeric value in {context} ({report_path})")
        parsed.append(MetricMeasurement(item["metricsId"], number))
    return tuple(parsed)
