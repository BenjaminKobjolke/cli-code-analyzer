"""SQLite-based violation cache for fast scoped analyzer queries."""

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from analyzer_fingerprint import compute_analyzer_hash
from cache_inputs import CacheInputs, capture_source_inputs, hash_file
from cache_stage_timing import CacheOutcome, CachePhase, CacheStageTiming, cache_stage
from exception_baseline import filter_violations_by_files
from logger import Logger
from models import Violation
from violation_cache_helpers import (
    VIOLATION_COLUMNS,
    VIOLATION_DEFINITIONS,
    VIOLATION_PLACEHOLDERS,
    CachedResults,
    violation_values,
)
from violation_cache_metadata import AnalysisResultSizes, CacheMetadata, CacheQuery

CACHE_HIT_MESSAGE = "Using cached results (no fresh analysis)"


class ViolationCache:
    """Read/write violation cache backed by SQLite."""

    def __init__(
        self, db_path: Path, logger: Logger | None = None, *, timing: CacheStageTiming | None = None,
    ) -> None:
        self.db_path = db_path
        self.logger = logger or Logger()
        self._timing = timing

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        if read_only:
            return sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        connection = sqlite3.connect(self.db_path, timeout=5)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def load_analysis(
        self, inputs: CacheInputs | None, max_age_minutes: int, query: CacheQuery,
    ) -> CachedResults | None:
        """Validate and read one SQLite snapshot, or return a cache miss."""
        if inputs is None or not inputs.is_complete:
            self.logger.info("Cache inputs unavailable, will run full analysis")
            return None
        if not self.db_path.exists():
            self.logger.info("Cache not found, will run full analysis")
            return None
        try:
            with closing(self._connect(read_only=True)) as connection, connection:
                # Pin the population across metadata and both result table reads.
                connection.execute("BEGIN")
                metadata = CacheMetadata.read(connection)
                if not (
                    metadata.is_fresh(max_age_minutes, self.logger)
                    and metadata.matches_analysis(inputs, self.logger)
                    and metadata.covers(query.files, self.logger)
                    and metadata.supports_replay(query, self.logger)
                ):
                    return None
                results = self._read_results(connection, metadata)
                if query.files is not None and not query.files.issubset(
                    path.replace("\\", "/") for path in results.file_paths
                ):
                    self.logger.info("Cache does not cover the requested file(s), will run fresh analysis")
                    return None
                return results
        except (sqlite3.Error, OSError, ValueError, OverflowError):
            self.logger.info("Cache metadata or results missing or unreadable, will run full analysis")
            return None

    def is_valid(
        self, max_age_minutes: int, rules_hash: str, current_files: list[Path] | None = None,
        base_path: str | None = None,
    ) -> bool:
        """Check age, rules and analyzer code for low-level callers."""
        if not self.db_path.exists():
            self.logger.info("Cache not found, will run full analysis")
            return False
        sources = None
        if current_files is not None:
            sources = capture_source_inputs(Path(base_path) if base_path else None, current_files)
            if sources is None:
                self.logger.info("Source fingerprint unavailable, will run full analysis")
                return False
        try:
            with closing(self._connect(read_only=True)) as connection:
                metadata = CacheMetadata.read(connection)
            return metadata.is_fresh(max_age_minutes, self.logger) and metadata.matches_legacy(
                rules_hash, compute_analyzer_hash(), sources, self.logger,
            )
        except (sqlite3.Error, OSError, ValueError):
            self.logger.info("Cache read error, will run full analysis")
            return False

    def covers(self, requested_files: Iterable[str] | None) -> bool:
        """Return whether this cache analyzed every requested file."""
        try:
            with closing(self._connect(read_only=True)) as connection:
                return CacheMetadata.read(connection).covers(requested_files, self.logger)
        except (sqlite3.Error, OSError, ValueError):
            self.logger.info("Cache scope unknown, will run fresh analysis")
            return False

    def save_analysis(
        self, inputs: CacheInputs, results: CachedResults, query: CacheQuery, sizes: AnalysisResultSizes,
    ) -> None:
        """Persist a versioned cache population from verified analysis inputs."""
        if not inputs.is_complete:
            raise ValueError("Cache inputs are incomplete")
        self._save(CacheMetadata.for_analysis(inputs, query, sizes), results)

    def save(
        self, violations: list[Violation], rules_hash: str, languages: list[str], base_path: str,
        file_paths: list[str] | None = None, scope_files: Iterable[str] | None = None,
    ) -> None:
        """Persist violations for low-level callers that do not capture CLI inputs."""
        base = Path(base_path)
        sources = None
        if file_paths is not None:
            sources = capture_source_inputs(base, (base / path for path in file_paths))
        metadata = CacheMetadata.for_legacy_save(
            rules_hash, compute_analyzer_hash(), languages, base_path, sources, scope_files,
        )
        self._save(metadata, CachedResults(violations, file_paths or []))

    def _save(self, metadata: CacheMetadata, results: CachedResults) -> None:
        metadata = metadata.with_row_counts(len(results.violations), len(results.file_paths))
        with (
            cache_stage(self._timing, CachePhase.SQLITE_SAVE, CacheOutcome.SAVED),
            closing(self._connect()) as connection,
            connection,
        ):
            # SQLite otherwise runs DDL outside the implicit transaction started by inserts.
            connection.execute("BEGIN IMMEDIATE")
            self._create_tables(connection)
            metadata.write(connection)
            connection.executemany(
                f"INSERT INTO violations ({VIOLATION_COLUMNS}) VALUES ({VIOLATION_PLACEHOLDERS})",
                (violation_values(violation) for violation in results.violations),
            )
            connection.executemany(
                "INSERT INTO file_paths (file_path) VALUES (?)", ((path,) for path in results.file_paths),
            )
        self.logger.info(f"Cache saved to: {self.db_path} ({len(results.violations)} violation(s))")

    @staticmethod
    def _create_tables(connection: sqlite3.Connection) -> None:
        connection.execute("DROP TABLE IF EXISTS violations")
        connection.execute("DROP TABLE IF EXISTS file_paths")
        connection.execute("DROP TABLE IF EXISTS cache_meta")
        connection.execute("CREATE TABLE cache_meta (key TEXT PRIMARY KEY, value TEXT)")
        connection.execute(f"""
            CREATE TABLE violations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                {VIOLATION_DEFINITIONS}
            )
        """)
        connection.execute("CREATE TABLE file_paths (file_path TEXT NOT NULL)")

    def load_for_files(self, file_paths: Iterable[str]) -> list[Violation]:
        """Load violations whose file_path matches any of the requested paths."""
        requested = set(file_paths)
        if not requested:
            return []
        violations, _ = self.load_all_with_paths()
        return filter_violations_by_files(violations, requested)

    def load_all_with_paths(self) -> tuple[list[Violation], list[str]]:
        """Load all violations and analyzed file paths from the cache."""
        try:
            with closing(self._connect(read_only=True)) as connection, connection:
                connection.execute("BEGIN")
                results = self._read_results(connection, CacheMetadata.read(connection))
            return results.violations, results.file_paths
        except (sqlite3.Error, OSError, ValueError):
            return [], []

    @staticmethod
    def _read_results(connection: sqlite3.Connection, metadata: CacheMetadata) -> CachedResults:
        results = CachedResults.read(connection)
        metadata.validate_row_counts(len(results.violations), len(results.file_paths))
        return results

    @staticmethod
    def compute_rules_hash(rules_file: str) -> str:
        """Compute SHA-256 hash of a rules file."""
        return hash_file(Path(rules_file))

