"""Capture cache inputs for a CLI request and publish stable analysis results."""

import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from analyzer_fingerprint import ANALYZER_ROOT
from analyzer_support import discovery_exclude_patterns
from cache_inputs import CacheInputs, FlutterCacheInputs, capture_cache_inputs
from cache_stage_timing import (
    CacheOutcome,
    CachePhase,
    CacheStageTiming,
    PublicationSkip,
    cache_stage,
)
from config import Config
from file_discovery import FileDiscovery
from flutter_cache_inputs import capture_flutter_inputs
from flutter_sdk_identity import capture_flutter_sdk_identity
from logger import Logger
from project_wide_rules import FILTER_INCAPABLE, PROJECT_WIDE_ANALYZERS
from rules.context import ToolPathResolver
from violation_cache_helpers import CachedResults
from violation_cache_metadata import AnalysisResultSizes, CacheQuery

if TYPE_CHECKING:
    from analyzer import AnalyzerConfig, CodeAnalyzer
    from violation_cache import ViolationCache


_SCOPE_DEPENDENT_RULES = {"pmd_duplicates", "pmd_similar_code", "autohotkey_analyze"}
_SCOPABLE_PROJECT_RULES = {name for name, _ in PROJECT_WIDE_ANALYZERS} - FILTER_INCAPABLE


def capture_analysis_inputs(
    config: Config, analysis: "AnalyzerConfig", *,
    timing: CacheStageTiming | None = None, phase: CachePhase = CachePhase.INITIAL_INPUT_CAPTURE,
) -> CacheInputs | None:
    """Capture the full discovered set plus Flutter-specific inputs when applicable."""
    with cache_stage(timing, phase) as capture:
        inputs = _capture_inputs(config, analysis)
        if inputs is None:
            capture.outcome = CacheOutcome.UNAVAILABLE
        return inputs


def _capture_inputs(config: Config, analysis: "AnalyzerConfig") -> CacheInputs | None:
    base = Path(analysis.path).resolve()
    languages = [analysis.languages] if isinstance(analysis.languages, str) else analysis.languages
    files = analysis.discovered_files
    if files is None:
        return None
    inputs = capture_cache_inputs(config, base, languages, files, analysis.cli_log_level)
    if inputs is None or not inputs.includes_flutter:
        return inputs

    package_hash = capture_flutter_inputs(base, files)
    if package_hash is None:
        return None
    from settings import Settings

    tools = ToolPathResolver(base, None, analysis.logger or Logger(), Settings, ANALYZER_ROOT)
    sdk_hash = capture_flutter_sdk_identity(config, tools)
    if sdk_hash is None:
        return None
    return replace(inputs, flutter=FlutterCacheInputs(package_hash, sdk_hash))


def publish_analysis_cache(
    cache: "ViolationCache", before: CacheInputs | None, analyzer: "CodeAnalyzer", analysis: "AnalyzerConfig",
    query: CacheQuery, *, timing: CacheStageTiming | None = None,
) -> bool:
    """Save results only when their inputs match the ones available before analysis."""
    if before is None:
        log_publication_skip(analyzer.logger, timing, PublicationSkip.INPUTS_UNAVAILABLE, "analysis inputs unavailable")
        return False
    try:
        after = _recapture_inputs(analyzer, analysis, timing)
        if after is None or not _matches_finalized_inputs(before, after, analyzer):
            reason = PublicationSkip.INPUTS_UNAVAILABLE if after is None else PublicationSkip.INPUTS_CHANGED
            log_publication_skip(analyzer.logger, timing, reason, "analysis inputs changed or became unavailable")
            return False
        results = CachedResults(analyzer.get_violations(), analyzer.get_analyzed_file_paths())
        cache.save_analysis(after, results, query, _result_sizes(analyzer))
    except (OSError, RuntimeError, sqlite3.Error, ValueError) as error:
        log_publication_skip(analyzer.logger, timing, PublicationSkip.PUBLICATION_FAILED, str(error))
        return False
    return True


def log_publication_skip(
    logger: Logger, timing: CacheStageTiming | None, reason: PublicationSkip, message: str,
) -> None:
    """Keep the original diagnostic alongside the bounded timing record."""
    if timing is not None:
        timing.skip_publication(reason)
    logger.info(f"Skipping violation cache: {message}")


def _result_sizes(analyzer: "CodeAnalyzer") -> AnalysisResultSizes:
    scoped_max = 0
    full_only_max = 0
    scope_sensitive = False
    for result in analyzer.results:
        rule = result.rule_name
        count = len(result.violations)
        if rule in FILTER_INCAPABLE:
            full_only_max = max(full_only_max, count)
            continue
        scoped_max = max(scoped_max, count)
        rule_config = analyzer.config.get_rule(rule)
        # PMD compares selected files in changed-file mode. AutoHotkey selects script roots.
        # Scoped tool arguments can also apply exclusions the full command did not apply.
        if rule in _SCOPE_DEPENDENT_RULES or (
            rule in _SCOPABLE_PROJECT_RULES and (rule_config.get("exclude_paths") or rule_config.get("exclude_patterns"))
        ):
            scope_sensitive = True
    return AnalysisResultSizes(scoped_max, full_only_max, scope_sensitive)


def _recapture_inputs(
    analyzer: "CodeAnalyzer", analysis: "AnalyzerConfig", timing: CacheStageTiming | None,
) -> CacheInputs | None:
    # Rediscovery catches additions and removals while tools were running.
    discovery = FileDiscovery(
        analyzer.languages, str(analyzer.base_path), discovery_exclude_patterns(analyzer.config, analyzer.languages),
    )
    with cache_stage(timing, CachePhase.POST_RUN_DISCOVERY):
        files = discovery.discover()
    return capture_analysis_inputs(
        analyzer.config, replace(analysis, discovered_files=files), timing=timing, phase=CachePhase.POST_RUN_INPUT_CAPTURE,
    )


def _matches_finalized_inputs(before: CacheInputs, after: CacheInputs, analyzer: "CodeAnalyzer") -> bool:
    baseline = analyzer.exception_baseline_lifecycle.baseline
    if baseline is None:
        return before == after
    if before.baseline is None or before.baseline.digest != baseline.loaded_digest:
        return False
    finalized = replace(before.baseline, digest=baseline.digest)
    return replace(before, baseline=finalized) == after
