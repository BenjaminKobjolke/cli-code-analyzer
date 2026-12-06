"""
Main code analyzer
"""

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from analyzer_registry import get_analyzers_for_language
from analyzer_support import discovery_exclude_patterns, resolve_log_level
from config import Config
from exception_baseline import ExceptionBaselineLifecycle
from file_discovery import FileDiscovery
from logger import Logger
from models import LogLevel, RuleResult, RuleStatus, Severity, Violation
from path_utils import to_relative_posix
from project_wide_rules import FILTER_INCAPABLE, PROJECT_WIDE_ANALYZERS
from rules import (
    ContractEnumsRule,
    KotlinComplexityRule,
    MaxLinesRule,
    PHPFunctionQualityRule,
    PMDDuplicatesRule,
    PMDSimilarCodeRule,
)
from rules.context import RuleContext

PHP_DEFAULT_ANALYZERS = frozenset({
    'phpmd_analyze',
    'php_function_quality',
    'semgrep_analyze',
    'php_unused_dependencies',
})
CONTRACT_DEFAULT_ANALYZERS = frozenset({'contract_enums'})


@dataclass(frozen=True)
class ChangedAnalysisTimings:
    """Timings for changed-file selection performed before CodeAnalyzer starts."""

    changed_file_selection_seconds: float
    candidate_discovery_seconds: float


@dataclass(frozen=True)
class AnalyzerConfig:
    languages: str | list[str]
    path: str
    rules_file: str
    output_folder: Path | None = None
    cli_log_level: LogLevel | None = None
    max_errors: int | None = None
    filter_files: set[str] | None = None
    filter_mode: str | None = None
    discovered_files: list[Path] | None = None
    changed_analysis_timings: ChangedAnalysisTimings | None = None
    logger: Logger | None = None
    only_analyzers: set[str] | None = None


class CodeAnalyzer:
    """Main analyzer that orchestrates the analysis workflow"""

    _PROJECT_WIDE_ANALYZERS = PROJECT_WIDE_ANALYZERS
    _FILTER_INCAPABLE = FILTER_INCAPABLE

    def __init__(self, cfg: AnalyzerConfig):
        languages = cfg.languages
        if isinstance(languages, str):
            languages = [languages]
        self.languages = languages
        self.path = cfg.path
        self.base_path = Path(cfg.path).resolve()
        self.config = Config(cfg.rules_file)
        self.rules_file = self.config.rules_file
        self.exception_baseline_lifecycle = ExceptionBaselineLifecycle(
            self.rules_file,
            self.config.is_exception_growth_enabled(),
        )
        self.violations: list[Violation] = []
        self.results: list[RuleResult] = []
        self.files: list[Path] = []
        self.output_folder = cfg.output_folder
        self.cli_log_level = cfg.cli_log_level
        self.max_errors = cfg.max_errors
        self.filter_files: set[str] | None = (
            {p.replace('\\', '/') for p in cfg.filter_files} if cfg.filter_files else None
        )
        self.filter_mode = cfg.filter_mode
        self.discovered_files = cfg.discovered_files
        self.changed_analysis_timings = cfg.changed_analysis_timings
        self.logger = cfg.logger or Logger()
        self._enabled_analyzers = self._get_enabled_analyzers()
        self.only_analyzers = cfg.only_analyzers
        if self.only_analyzers is not None:
            unknown = self.only_analyzers - self._enabled_analyzers
            for name in sorted(unknown):
                self.logger.warning(
                    f"Warning: --only-analyzer '{name}' is not a valid analyzer for "
                    f"language(s) {', '.join(self.languages)}"
                )
        self._multi_language = len(self.languages) > 1
        self._last_language_header = None

    def _get_enabled_analyzers(self) -> set[str]:
        """Get the set of analyzer names valid for the requested languages."""
        analyzers = set()
        for lang in self.languages:
            for name, _desc, _req in get_analyzers_for_language(lang):
                analyzers.add(name)
        return analyzers

    def _should_run(self, analyzer_name: str) -> bool:
        """Check language registration, rule enablement, and requested filtering.

        When only_analyzers is set (--only-analyzer), it further narrows the set —
        it never re-enables an analyzer disabled in rules.json. A small set of
        PHP analyzers defaults on only when its rule entry is absent.
        """
        if self.only_analyzers is not None and analyzer_name not in self.only_analyzers:
            return False
        php_default = analyzer_name in PHP_DEFAULT_ANALYZERS and 'php' in self.languages
        contract_default = analyzer_name in CONTRACT_DEFAULT_ANALYZERS and 'contract' in self.languages
        return analyzer_name in self._enabled_analyzers and self.config.is_rule_enabled(
            analyzer_name,
            default_enabled=php_default or contract_default,
        )

    def _get_languages_for_analyzer(self, analyzer_name: str) -> list[str]:
        """Get which of the requested languages have a given analyzer registered."""
        langs = []
        for lang in self.languages:
            for name, _desc, _req in get_analyzers_for_language(lang):
                if name == analyzer_name:
                    langs.append(lang)
                    break
        return langs

    def _print_language_header(self, analyzer_name: str) -> None:
        """Print a language context header when running multiple languages.

        Only prints when the language differs from the last printed header.
        """
        if not self._multi_language:
            return
        langs = self._get_languages_for_analyzer(analyzer_name)
        lang_key = ', '.join(langs)
        if langs and lang_key != self._last_language_header:
            self._last_language_header = lang_key
            self.logger.info(f"\n--- {lang_key} ---")

    def analyze(self):
        """Run the analysis"""
        # Reuse the CLI's candidate set for --only-changed instead of walking the tree again.
        self.logger.info("\nDiscovering files...")
        if self.discovered_files is None:
            exclude_patterns = discovery_exclude_patterns(self.config, self.languages)
            discovery = FileDiscovery(self.languages, self.path, exclude_patterns)
            self.files = discovery.discover()
        else:
            self.files = self.discovered_files
        self.logger.info(f"Found {len(self.files)} file(s)")

        if not self.files:
            self.logger.info(f"No files found to analyze in '{self.path}'")
            return

        # INVARIANT: self.files is non-empty beyond this point.
        # Project-wide analyzers receive self.files[0] as a dummy argument
        # (they ignore it and analyze the entire base_path instead).

        project_checks_started = perf_counter()

        # Run PMD duplicates check (once per language that has it registered)
        if self._should_run('pmd_duplicates'):
            rule_config = self.config.get_rule('pmd_duplicates')
            pmd_languages = self._get_languages_for_analyzer('pmd_duplicates')
            for pmd_lang in pmd_languages:
                if self._multi_language:
                    self._last_language_header = pmd_lang
                    self.logger.info(f"\n--- {pmd_lang} ---")
                pmd_rule = PMDDuplicatesRule(self._make_ctx(rule_config, language=pmd_lang))
                self._run_and_record(pmd_rule, self.files[0])

        # Run PMD similar code check (once per language that has it registered)
        if self._should_run('pmd_similar_code'):
            rule_config = self.config.get_rule('pmd_similar_code')
            pmd_languages = self._get_languages_for_analyzer('pmd_similar_code')
            for pmd_lang in pmd_languages:
                if self._multi_language:
                    self._last_language_header = pmd_lang
                    self.logger.info(f"\n--- {pmd_lang} ---")
                pmd_rule = PMDSimilarCodeRule(self._make_ctx(rule_config, language=pmd_lang))
                self._run_and_record(pmd_rule, self.files[0])

        # Run project-wide analyzers (each runs once, not per file)
        for analyzer_name, RuleClass in self._PROJECT_WIDE_ANALYZERS:
            if self._should_run(analyzer_name):
                # Skip whole-project-only analyzers when filtering to a file subset.
                if self.filter_files is not None and analyzer_name in self._FILTER_INCAPABLE:
                    continue
                self._print_language_header(analyzer_name)
                rule_config = self.config.get_rule(analyzer_name)
                if analyzer_name == 'semgrep_analyze':
                    rule_config = {**rule_config, '_selected_languages': self.languages}
                rule = RuleClass(self._make_ctx(rule_config))
                self._run_and_record(rule, self.files[0])

        project_checks_seconds = perf_counter() - project_checks_started
        per_file_checks_started = perf_counter()

        # Run per-file rules on each file (skip files not in filter, if set)
        for file_path in self.files:
            if self.filter_files is not None:
                rel = to_relative_posix(file_path, self.base_path)
                if rel not in self.filter_files:
                    continue
            self._check_file(file_path)

        per_file_checks_seconds = perf_counter() - per_file_checks_started

        # Filter project-wide tool violations to the requested file set
        baseline_started = perf_counter()
        self.exception_baseline_lifecycle.finish(self.results, self.filter_files, self.violations)
        baseline_seconds = perf_counter() - baseline_started
        if self.changed_analysis_timings is not None:
            self._log_changed_analysis_timings(
                project_checks_seconds,
                per_file_checks_seconds,
                baseline_seconds,
            )

    def _log_changed_analysis_timings(
        self,
        project_checks_seconds: float,
        per_file_checks_seconds: float,
        baseline_seconds: float,
    ) -> None:
        """Report timings only when the CLI requested an uncached full changed-file run."""
        timings = self.changed_analysis_timings
        if timings is None:
            return
        stages = (
            ("Changed-file selection", timings.changed_file_selection_seconds),
            ("Candidate discovery", timings.candidate_discovery_seconds),
            ("Project-wide checks", project_checks_seconds),
            ("Per-file checks", per_file_checks_seconds),
            ("Exception-baseline finalization", baseline_seconds),
        )
        for name, elapsed_seconds in stages:
            self.logger.info(f"Stage timing: {name}: {elapsed_seconds:.3f}s")

    def get_analyzed_file_paths(self) -> list[str]:
        """Get relative paths of all analyzed files."""
        paths = []
        for file_path in self.files:
            relative = file_path.relative_to(self.base_path) if file_path.is_relative_to(self.base_path) else file_path
            paths.append(str(relative))
        return paths

    def _make_ctx(self, rule_config: dict, language: str | None = None) -> RuleContext:
        return self.exception_baseline_lifecycle.make_context(
            config=rule_config,
            base_path=self.base_path,
            output_folder=self.output_folder,
            log_level=LogLevel.ALL,
            max_errors=self.max_errors,
            rules_file_path=self.rules_file,
            logger=self.logger,
            language=language,
            filter_files=self.filter_files,
            filter_mode=self.filter_mode,
        )

    def _check_file(self, file_path: Path):
        """Check a single file against all enabled rules"""
        if self._should_run('max_lines_per_file'):
            rule_config = self.config.get_rule('max_lines_per_file')
            rule = MaxLinesRule(self._make_ctx(rule_config))
            self._run_and_record(rule, file_path)

        if self._should_run('kotlin_complexity'):
            rule_config = self.config.get_rule('kotlin_complexity')
            rule = KotlinComplexityRule(self._make_ctx(rule_config))
            self._run_and_record(rule, file_path)

        if self._should_run('php_function_quality'):
            rule_config = self.config.get_rule('php_function_quality')
            rule = PHPFunctionQualityRule(self._make_ctx(rule_config))
            self._run_and_record(rule, file_path)

        if self._should_run('contract_enums'):
            rule_config = self.config.get_rule('contract_enums')
            rule = ContractEnumsRule(self._make_ctx(rule_config))
            self._run_and_record(rule, file_path)

    def _run_and_record(self, rule, file_path: Path) -> None:
        """Run a rule and record its typed result.

        Any unexpected exception is converted to a FAILED result so a broken
        rule fails loudly instead of crashing the run or silently vanishing.
        """
        try:
            result = rule.check(file_path)
        except Exception as e:
            name = getattr(rule, 'rule_name', '') or rule.__class__.__name__
            self.logger.error(f"Error running {name}: {e}")
            result = RuleResult(rule_name=name, status=RuleStatus.FAILED, message=f"unexpected error: {e}")
        self._record(result)

    def _record(self, result: RuleResult) -> None:
        """Aggregate a rule result: collect its violations and surface failures.

        A FAILED result is mirrored as an ERROR violation so existing
        error-counting and exit-code paths treat an unrunnable/untrustworthy
        tool as a hard failure rather than a clean pass.
        """
        self.results.append(result)
        self.violations.extend(result.violations)
        if result.status == RuleStatus.FAILED:
            self.violations.append(Violation(
                file_path="",
                rule_name=f"{result.rule_name} (tool failure)",
                severity=Severity.ERROR,
                message=result.message or "tool failed to run",
            ))

    def get_failures(self) -> list[RuleResult]:
        """Return rule results whose tool failed to run or produced untrusted output."""
        return [r for r in self.results if r.status == RuleStatus.FAILED]

    def get_violations(self) -> list[Violation]:
        """Get all violations found"""
        return self.violations

    def get_file_count(self) -> int:
        """Get number of files analyzed"""
        return len(self.files)

    def _resolve_log_level(self, rule_name: str) -> LogLevel:
        """Resolve log level for a rule using the configured precedence."""
        return resolve_log_level(self.cli_log_level, self.config, self.logger, rule_name)
