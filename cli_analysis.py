"""Run analysis mode after the CLI entry point validates its arguments."""

import sys
from argparse import Namespace
from contextlib import suppress
from dataclasses import replace
from pathlib import Path

from analyzer import AnalyzerConfig, ChangedAnalysisTimings, CodeAnalyzer
from analyzer_support import discovery_exclude_patterns
from cache_stage_timing import (
    CacheOutcome,
    CachePhase,
    CacheStageTiming,
    PublicationSkip,
    cache_stage,
)
from changed_file_selection import select_changed_files
from cli_analysis_cache import (
    capture_analysis_inputs,
    log_publication_skip,
    publish_analysis_cache,
)
from cli_support import clean_report_files, resolve_reporter_log_level
from config import Config
from exception_baseline import filter_violations_by_files
from file_discovery import FileDiscovery, matches_exclude_pattern
from logger import Logger
from models import LogLevel, OutputLevel
from path_utils import to_relative_posix
from project_wide_rules import FILTER_INCAPABLE
from report_config import ReportConfig
from reporter import Reporter
from violation_cache import CACHE_HIT_MESSAGE, ViolationCache
from violation_cache_helpers import CachedResults
from violation_cache_metadata import CacheQuery


def run_analysis(
    args: Namespace, languages: list[str], logger: Logger, only_analyzers: set[str] | None,
) -> None:
    config = Config(args.rules, logger)
    timing = CacheStageTiming(logger) if args.output and only_analyzers is None else None
    analysis = _analysis_config(args, languages, logger, only_analyzers, config, timing)
    reporter = ReportConfig(
        violations=[],
        file_count=0,
        output_level=OutputLevel(args.verbosity),
        log_level=resolve_reporter_log_level(analysis.cli_log_level, config),
        output_folder=analysis.output_folder,
        max_errors=analysis.max_errors,
        logger=logger,
        fail_on_findings=args.fail_on_findings,
        fail_on_warnings=args.fail_on_warnings,
        fail_on=config.get_global_fail_on(),
    )

    try:
        _run_analysis(args, analysis, config, reporter, logger, timing)
    except ValueError as error:
        logger.error(f"Error: {error}")
        sys.exit(1)
    except Exception as error:
        logger.error(f"Unexpected error: {error}")
        sys.exit(1)


def _analysis_config(
    args: Namespace, languages: list[str], logger: Logger, only_analyzers: set[str] | None, config: Config,
    timing: CacheStageTiming | None,
) -> AnalyzerConfig:
    base = Path(args.path).resolve()
    discovery = FileDiscovery(languages, str(base), discovery_exclude_patterns(config, languages))
    filter_files = None
    filter_mode = None
    files = None
    timings = None

    if args.file:
        relative = to_relative_posix(args.file, base)
        if matches_exclude_pattern(relative, discovery.exclude_patterns):
            print(f"File {relative} is excluded by the configured excludes", file=sys.stderr)
            sys.exit(0)
        filter_files = {relative}
        filter_mode = "file"
    elif args.only_changed:
        selection = select_changed_files(args.path, languages, discovery, timing)
        filter_files = selection.filter_files
        filter_mode = "only_changed"
        files = selection.discovered_files
        if args.format != "json" and only_analyzers is None and not args.build_cache:
            timings = ChangedAnalysisTimings(
                selection.changed_file_selection_seconds, selection.candidate_discovery_seconds,
            )

    output = Path(args.output) if args.output else None
    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
        clean_report_files(output)
        if files is None and only_analyzers is None:
            # Defer discovery failures to fresh analysis so it can report the error.
            with suppress(OSError, ValueError), cache_stage(timing, CachePhase.INITIAL_DISCOVERY):
                files = discovery.discover()

    return AnalyzerConfig(
        languages=languages,
        path=args.path,
        rules_file=args.rules,
        output_folder=output,
        cli_log_level=LogLevel(args.loglevel) if '--loglevel' in sys.argv or '-L' in sys.argv else None,
        max_errors=_max_errors(args, config, filter_files),
        filter_files=filter_files,
        filter_mode=filter_mode,
        discovered_files=files,
        changed_analysis_timings=timings,
        logger=logger,
        only_analyzers=only_analyzers,
    )


def _max_errors(args: Namespace, config: Config, filter_files: set[str] | None) -> int | None:
    if '-m' in sys.argv or '--maxamountoferrors' in sys.argv:
        return args.maxamountoferrors
    configured_limit = config.get_global_max_errors()
    if configured_limit is not None:
        return configured_limit
    return 5 if filter_files is not None else args.maxamountoferrors


def _run_analysis(
    args: Namespace, analysis: AnalyzerConfig, config: Config, report: ReportConfig, logger: Logger,
    timing: CacheStageTiming | None,
) -> None:
    cache = None
    inputs = None
    query = CacheQuery(analysis.filter_files, analysis.filter_mode, analysis.max_errors)
    if analysis.output_folder is not None and analysis.only_analyzers is None:
        cache = ViolationCache(analysis.output_folder / '_violations_cache.db', logger, timing=timing)
        inputs = capture_analysis_inputs(config, analysis, timing=timing)
        with cache_stage(timing, CachePhase.LOOKUP) as lookup:
            cached = cache.load_analysis(inputs, args.cache_max_age, query)
            lookup.outcome = CacheOutcome.MISS if cached is None else CacheOutcome.HIT
        if cached is not None:
            _report_cache_hit(cached, query.files, args, report, logger)

    if not args.build_cache:
        _log_analysis_request(analysis, logger)
    analyzer = CodeAnalyzer(analysis)
    analyzer.analyze()
    failures = analyzer.get_failures()
    violations = analyzer.get_violations()
    file_paths = analyzer.get_analyzed_file_paths()

    stored = False
    if cache is not None:
        if failures:
            log_publication_skip(logger, timing, PublicationSkip.FAILED_TOOLS, f"{len(failures)} tool(s) failed")
        else:
            stored = publish_analysis_cache(cache, inputs, analyzer, analysis, query, timing=timing)

    if args.build_cache and not failures:
        if stored:
            logger.info("Cache built successfully")
        sys.exit(0)

    report = replace(report, violations=violations, file_count=analyzer.get_file_count(), failures=failures)
    failed = _report(report, args.format)
    if not args.build_cache:
        _log_analyzed_files(file_paths, args.list_files, logger)
    sys.exit(1 if failed else 0)


def _report_cache_hit(
    results: CachedResults, files: set[str] | None, args: Namespace, report: ReportConfig, logger: Logger,
) -> None:
    # Stderr stays visible in quiet and JSON modes without polluting JSON stdout.
    Logger(stream=sys.stderr).info(CACHE_HIT_MESSAGE)
    if args.build_cache:
        logger.info("Cache is fresh, skipping rebuild")
        sys.exit(0)
    violations = results.violations
    if files is not None:
        violations = filter_violations_by_files(
            [v for v in violations if (v.origin_rule or v.rule_name) not in FILTER_INCAPABLE], files,
        )
    report = replace(report, violations=violations, file_count=len(results.file_paths))
    failed = _report(report, args.format)
    _log_analyzed_files(results.file_paths, args.list_files, logger)
    sys.exit(1 if failed else 0)


def _report(report: ReportConfig, output_format: str) -> bool:
    reporter = Reporter(report)
    return reporter.report_json() if output_format == 'json' else reporter.report()


def _log_analysis_request(analysis: AnalyzerConfig, logger: Logger) -> None:
    languages = [analysis.languages] if isinstance(analysis.languages, str) else analysis.languages
    extensions = dict.fromkeys(
        ext for language in languages for ext in FileDiscovery.LANGUAGE_EXTENSIONS.get(language.lower(), [])
    )
    logger.info(f"\n{'=' * 60}")
    logger.info("  CLI Code Analyzer")
    logger.info(f"  Path: {analysis.path}")
    if analysis.filter_files:
        if len(analysis.filter_files) == 1:
            logger.info(f"  File filter: {next(iter(analysis.filter_files))}")
        else:
            logger.info(f"  File filter: {len(analysis.filter_files)} file(s) (--only-changed)")
    logger.info(f"  Language: {', '.join(languages)}")
    logger.info(f"  Extensions: {', '.join(extensions) or 'unknown'}")
    logger.info(f"{'=' * 60}")


def _log_analyzed_files(paths: list[str], list_files: bool, logger: Logger) -> None:
    extensions = ", ".join(sorted({Path(path).suffix for path in paths if Path(path).suffix}))
    logger.info(f"\nAnalyzed files ({len(paths)}) [{extensions}]")
    if list_files:
        for path in paths:
            logger.info(f"- {path}")
