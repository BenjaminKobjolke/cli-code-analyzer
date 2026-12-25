"""Validation and aggregation of dart_code_linter metric reports."""

import json
from pathlib import Path

import pytest

from rules.dart_code_linter_report import load_metrics_records, merge_metrics_records


def _record(path: str, value: int = 4) -> dict:
    return {"path": path, "fileMetrics": [{"metricsId": "cyclomatic-complexity", "value": value}],
            "classes": {}, "functions": {}}


def test_loads_valid_report_and_normalizes_windows_path(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"records": [_record("lib\\a.dart")]}), encoding="utf-8")

    records = load_metrics_records(report)

    assert records[0].path == "lib/a.dart"
    assert records[0].file_metrics[0].value == 4


@pytest.mark.parametrize("data", [
    {}, {"records": None}, {"records": [{}]}, {"records": [{"path": "a.dart", "fileMetrics": "bad"}]},
    {"records": [_record("a.dart", "nan")]}, {"records": [_record("a.dart", float("inf"))]},
    {"records": ["a.dart"]}, {"records": [_record(" ")]}, {"records": [_record("a.dart", True)]},
])
def test_rejects_malformed_or_untrustworthy_report_shapes(tmp_path: Path, data: dict) -> None:
    report = tmp_path / "report.json"
    report.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ValueError):
        load_metrics_records(report)


def test_rejects_blank_and_invalid_json_reports(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    for contents in ("", "not json"):
        report.write_text(contents, encoding="utf-8")
        with pytest.raises(ValueError):
            load_metrics_records(report)


def test_aggregation_deduplicates_records_by_canonical_file_identity(tmp_path: Path) -> None:
    package = tmp_path / "package"
    first_report = tmp_path / "first.json"
    second_report = tmp_path / "second.json"
    first_report.write_text(json.dumps({"records": [_record("lib/a.dart", 4)]}), encoding="utf-8")
    second_report.write_text(
        json.dumps({"records": [_record(str(package / "lib" / "a.dart"), 4)]}), encoding="utf-8")

    merged = merge_metrics_records([load_metrics_records(first_report), load_metrics_records(second_report)], package)

    assert len(merged) == 1



