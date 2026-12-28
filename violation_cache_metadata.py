"""SQLite metadata shared by cache validation and publication."""

import json
import math
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

from cache_inputs import CacheInputs, SourceInputs
from logger import Logger

# Fields a versioned population stores beside its analysis inputs.
_RUN_KEYS = frozenset({"created_at", "scope", "filter_mode", "max_errors", "result_sizes", "row_counts"})


@dataclass(frozen=True)
class CacheQuery:
    """Request scope and the settings that can affect the findings produced."""

    files: set[str] | None
    filter_mode: str | None
    max_errors: int | None


@dataclass(frozen=True)
class AnalysisResultSizes:
    """Largest rule results before the final file filter, grouped by rule scope."""

    scoped: int
    full_only: int
    scope_sensitive: bool


@dataclass(frozen=True)
class CacheMetadata:
    """Encode and check the age, inputs, and scope of one cache population."""

    _entries: dict[str, str]

    @classmethod
    def read(cls, connection: sqlite3.Connection) -> "CacheMetadata":
        rows = connection.execute("SELECT key, value FROM cache_meta").fetchall()
        entries = dict(rows)
        if len(entries) != len(rows) or any(
            not isinstance(key, str) or not isinstance(value, str) for key, value in entries.items()
        ):
            raise ValueError("Malformed cache metadata")
        return cls(entries)

    @classmethod
    def for_analysis(cls, inputs: CacheInputs, query: CacheQuery, sizes: AnalysisResultSizes) -> "CacheMetadata":
        return cls({
            **_analysis_fields(inputs),
            **_run_fields(query.files),
            "filter_mode": json.dumps(query.filter_mode),
            "max_errors": json.dumps(query.max_errors or None),
            "result_sizes": json.dumps(asdict(sizes)),
        })

    @classmethod
    def for_legacy_save(
        cls, rules_hash: str, analyzer_hash: str, languages: list[str], base_path: str,
        sources: SourceInputs | None, scope: Iterable[str] | None,
    ) -> "CacheMetadata":
        return cls({
            "rules_hash": rules_hash,
            "analyzer_hash": analyzer_hash,
            "languages": ",".join(languages),
            "base_path": base_path,
            **(_source_fields(sources) if sources is not None else {}),
            **_run_fields(scope),
        })

    def write(self, connection: sqlite3.Connection) -> None:
        connection.executemany("INSERT INTO cache_meta VALUES (?, ?)", self._entries.items())

    def with_row_counts(self, violations: int, files: int) -> "CacheMetadata":
        """Associate the stored population with its expected row counts."""
        return CacheMetadata({**self._entries, "row_counts": json.dumps([violations, files])})

    def validate_row_counts(self, violations: int, files: int) -> None:
        if self._entries.get("row_counts") != json.dumps([violations, files]):
            raise ValueError("Cache result rows missing or inconsistent with metadata")

    def is_fresh(self, max_age_minutes: int, logger: Logger) -> bool:
        created_at = datetime.fromisoformat(self._entries.get("created_at", ""))
        age_minutes = (datetime.now(timezone.utc) - _require_utc(created_at)).total_seconds() / 60
        if age_minutes < 0:
            raise ValueError("Cache creation time is in the future")
        if age_minutes > max_age_minutes:
            logger.info(f"Cache is {age_minutes:.0f} min old (max: {max_age_minutes}), will run full analysis")
            return False
        return True

    def matches_analysis(self, inputs: CacheInputs, logger: Logger) -> bool:
        expected_fields = _analysis_fields(inputs)
        for key, expected in expected_fields.items():
            if self._entries.get(key) != expected:
                logger.info(f"Cache input changed or missing ({key}), will run full analysis")
                return False
        if self._entries.keys() != expected_fields.keys() | _RUN_KEYS:
            logger.info("Cache metadata has unknown or missing fields, will run full analysis")
            return False
        return True

    def matches_legacy(
        self, rules_hash: str, analyzer_hash: str, sources: SourceInputs | None, logger: Logger,
    ) -> bool:
        if self._entries.get("rules_hash") != rules_hash:
            logger.info("Cache rules hash mismatch, will run full analysis")
            return False
        if self._entries.get("analyzer_hash") != analyzer_hash:
            logger.info("Cache analyzer hash mismatch, will run full analysis")
            return False
        if sources is None:
            return True
        newest_mtime = float(self._entries.get("newest_mtime", "nan"))
        if not math.isfinite(newest_mtime) or sources.newest_mtime > newest_mtime:
            logger.info("Source files modified since cache, will run full analysis")
            return False
        if self._entries.get("source_hash") == sources.digest:
            return True
        logger.info("Cache source fingerprint changed or missing, will run full analysis")
        return False

    def covers(self, requested_files: Iterable[str] | None, logger: Logger) -> bool:
        scope = self._scope()
        if scope is None:
            return True
        if requested_files is None:
            return False
        uncovered = _normalized_paths(requested_files) - scope
        if uncovered:
            logger.info(f"Cache did not analyze {len(uncovered)} requested file(s), will run fresh analysis")
        return not uncovered

    def supports_replay(self, query: CacheQuery, logger: Logger) -> bool:
        """Reject projections that could change which findings a rule emits."""
        stored = self._saved_query()
        sizes = _read_result_sizes(self._entries.get("result_sizes", ""))
        scope = _normalized_paths(query.files) if query.files is not None else None
        requested_limit = query.max_errors or None
        if stored.files == scope and stored.max_errors == requested_limit and (
            not sizes.scope_sensitive or stored.filter_mode == query.filter_mode
        ):
            return True

        # A rule may have truncated results before the final file filter.
        largest = sizes.scoped if scope is not None else max(sizes.scoped, sizes.full_only)
        if sizes.scope_sensitive or (stored.max_errors is not None and largest >= stored.max_errors) or (
            requested_limit is not None and largest > requested_limit
        ):
            logger.info("Cache scope or error limit could change findings, will run fresh analysis")
            return False
        return True

    def _saved_query(self) -> CacheQuery:
        scope = self._scope()
        mode = json.loads(self._entries.get("filter_mode", ""))
        limit = json.loads(self._entries.get("max_errors", ""))
        if mode not in (None, "file", "only_changed") or (limit is not None and type(limit) is not int):
            raise ValueError("Malformed cache run settings")
        if (scope is None) != (mode is None) or (scope is not None and not scope):
            raise ValueError("Cache scope does not match the recorded run mode")
        if mode == "file" and len(scope or ()) != 1:
            raise ValueError("Single-file cache must record one requested path")
        return CacheQuery(scope, mode, limit)

    def _scope(self) -> set[str] | None:
        scope = json.loads(self._entries.get("scope", ""))
        if scope is None:
            return None
        if not isinstance(scope, list) or not all(isinstance(path, str) and path for path in scope):
            raise ValueError("Malformed cache scope")
        return _normalized_paths(scope)


def _read_result_sizes(raw: str) -> AnalysisResultSizes:
    sizes = json.loads(raw)
    if not isinstance(sizes, dict) or set(sizes) != {"scoped", "full_only", "scope_sensitive"}:
        raise ValueError("Malformed cache result sizes")
    scoped, full_only, sensitive = sizes["scoped"], sizes["full_only"], sizes["scope_sensitive"]
    if type(scoped) is not int or type(full_only) is not int or min(scoped, full_only) < 0:
        raise ValueError("Malformed cache result sizes")
    if not isinstance(sensitive, bool):
        raise ValueError("Malformed cache scope sensitivity")
    return AnalysisResultSizes(scoped, full_only, sensitive)


def _require_utc(created_at: datetime) -> datetime:
    if created_at.utcoffset() != timedelta(0):
        raise ValueError("Cache creation time must be in UTC")
    return created_at


def _analysis_fields(inputs: CacheInputs) -> dict[str, str]:
    baseline = asdict(inputs.baseline) if inputs.baseline is not None else None
    return {
        "inputs_version": str(inputs.version),
        "base_path": inputs.base_path,
        "languages": ",".join(inputs.languages),
        "rules_path": inputs.rules_path,
        "rules_hash": inputs.rules_hash,
        "analyzer_hash": inputs.analyzer_hash,
        "cli_log_level": json.dumps(inputs.cli_log_level.value if inputs.cli_log_level is not None else None),
        "baseline": json.dumps(baseline, sort_keys=True),
        "flutter_package_hash": inputs.flutter.package_hash if inputs.flutter is not None else "",
        "flutter_sdk_hash": inputs.flutter.sdk_hash if inputs.flutter is not None else "",
        **_source_fields(inputs.sources),
    }


def _source_fields(sources: SourceInputs) -> dict[str, str]:
    return {"source_hash": sources.digest, "newest_mtime": repr(sources.newest_mtime)}


def _normalized_paths(paths: Iterable[str]) -> set[str]:
    return {path.replace("\\", "/") for path in paths}


def _run_fields(scope: Iterable[str] | None) -> dict[str, str]:
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": json.dumps(sorted(_normalized_paths(scope)) if scope is not None else None),
    }
