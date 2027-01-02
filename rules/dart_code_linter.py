"""
Dart Code Linter (DCM) rule for Flutter/Dart code metrics analysis
"""

import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Any, ClassVar

import yaml

from models import RuleResult, Severity, Violation
from rules.context import RuleContext
from rules.dart_code_linter_execution import METRICS_EXIT_CODES, DartLinterExecution
from rules.dart_code_linter_report import (
    MetricsRecord,
    load_metrics_records,
    merge_metrics_records,
    write_metrics_csv,
)
from rules.dart_code_linter_scope import (
    DartAnalysisScope,
    canonical_report_path,
    select_analysis_scope,
)
from rules.dart_package_rule import DartPackageRule


class DartCodeLinterRule(DartPackageRule):
    """Rule to analyze Dart/Flutter code metrics using dart_code_linter"""

    rule_name = 'dart_code_linter'

    def __init__(self, ctx: RuleContext):
        super().__init__(ctx)
        self.project_root = None

    def _run_package(self, _file_path: Path) -> RuleResult:
        self.logger.info("\nChecking dart_code_linter metrics...")

        working_dir = self._find_pubspec() or self.base_path
        if working_dir is None:
            return self._failed("Dart package path is not available")
        analyze_path = self.config.get('analyze_path', 'lib')
        scope = select_analysis_scope(self._filtered_paths(('.dart',)), analyze_path, working_dir)
        if scope.filtered and not scope.directories:
            return self._ok([])

        dart_cmd = self._get_dart_command()
        if not dart_cmd:
            return self._failed("Dart executable not found")

        if not self._check_dart_code_linter_installed():
            if self.config.get('auto_install', False):
                if not self._install_dart_code_linter(dart_cmd):
                    return self._failed("could not install dart_code_linter")
            else:
                self.logger.warning("Warning: dart_code_linter is not installed. Run: dart pub add --dev dart_code_linter")
                return self._failed("dart_code_linter is not installed (run: dart pub add --dev dart_code_linter)")

        return self._run_dart_code_linter(dart_cmd, scope)

    def _check_dart_code_linter_installed(self) -> bool:
        """Check if dart_code_linter is in dev_dependencies of pubspec.yaml."""
        self.project_root = self._find_pubspec()
        if not self.project_root:
            self.logger.warning(f"Warning: pubspec.yaml not found in {self.base_path} or parent directory")
            return False

        try:
            with open(self.project_root / 'pubspec.yaml', encoding='utf-8') as f:
                pubspec_data = yaml.safe_load(f)
            dev_deps = pubspec_data.get('dev_dependencies', {}) if pubspec_data else {}
            return 'dart_code_linter' in dev_deps
        except Exception as e:
            self.logger.error(f"Error reading pubspec.yaml: {e}")
            return False

    def _install_dart_code_linter(self, dart_cmd: list[str]) -> bool:
        """Install dart_code_linter using dart pub add."""
        self.logger.info("dart_code_linter not found. Installing...")
        install_dir = self.project_root or self.base_path
        try:
            result = self._run_subprocess([*dart_cmd, 'pub', 'add', '--dev', 'dart_code_linter'], install_dir)
            if result.returncode == 0:
                self.logger.info("dart_code_linter installed successfully\n")
                return True
            self.logger.error(f"Failed to install dart_code_linter: {result.stderr}")
            return False
        except Exception as e:
            self.logger.error(f"Error installing dart_code_linter: {e}")
            return False

    def _run_dart_code_linter(self, dart_cmd: list[str], scope: DartAnalysisScope) -> RuleResult:
        """Execute dart_code_linter and return parsed violations."""
        analyze_path = self.config.get('analyze_path', 'lib')
        working_dir = self.project_root or self.base_path
        if working_dir is None:
            return self._failed("Dart package path is not available")
        package_root = working_dir.resolve()
        command_paths = scope.command_paths(package_root)
        narrowed = scope.filtered and command_paths != (analyze_path,)
        selected = set(scope.files) if scope.filtered and scope.files is not None else None
        execution = DartLinterExecution(
            analysis_root=(self.base_path or package_root).resolve(),
            package_root=package_root,
            selected_count=len(selected) if selected is not None else None,
        )
        base_output = self.output_folder or package_root
        report_parent = (base_output / 'code_analysis').resolve()
        try:
            report_parent.mkdir(parents=True, exist_ok=True)
            records = merge_metrics_records(
                self._collect_batches(dart_cmd, command_paths, report_parent, execution, allow_blank=narrowed),
                package_root,
            )
            reported = {canonical_report_path(record.path, package_root) for record in records}
            missing = (selected or set()) - reported
            if narrowed and missing:
                # The linter also exits 0 when it found no files, so only a full run proves an exclusion.
                self.logger.info("Selected files are missing from the folder report. Retrying the configured directory.")
                records = merge_metrics_records(
                    self._collect_batches(dart_cmd, (analyze_path,), report_parent, replace(execution, fallback=True)),
                    package_root,
                )
            violations = self._filter_violations_by_log_level(
                self._records_to_violations(records, package_root, selected)
            )
            self.logger.info(f"Dart Code Linter found {len(violations)} metric violation(s)" if violations
                  else "Dart Code Linter: No metric violations found")

            if self.output_folder and violations:
                write_metrics_csv(self.output_folder / 'dart_code_linter.csv', violations, self.max_errors)

            return self._ok(violations)
        except Exception as e:
            self.logger.error(f"Error running dart_code_linter: {e}")
            return self._failed(f"error running dart_code_linter: {e}")
        finally:
            if not self.config.get('keep_report', False):
                try:
                    report_parent.rmdir()
                except OSError:
                    pass

    def _collect_batches(self, dart_cmd: list[str], command_paths: tuple[str, ...], report_parent: Path,
                         execution: DartLinterExecution, *, allow_blank: bool = False) -> list[list[MetricsRecord]]:
        """Run the linter per command batch, each with a fresh report; raise on untrusted output."""
        working_dir = self.project_root or self.base_path
        collected = []
        template_report = report_parent / 'dart-code-linter-template' / 'report'
        template_cmd = [
            *dart_cmd, 'run', 'dart_code_linter:metrics', 'analyze',
            '--fatal-warnings', '--fatal-style', '--reporter=json',
            f'--json-path={template_report}',
        ]
        batches = self._file_commands(template_cmd, list(command_paths))
        for index, batch in enumerate(batches):
            report_dir = Path(tempfile.mkdtemp(prefix=f'dart-code-linter-{index}-', dir=report_parent))
            report_json = report_dir / 'report.json'
            targets = batch[len(template_cmd):]
            cmd = [*template_cmd[:-1], f'--json-path={report_dir / "report"}', *targets]
            try:
                self.logger.info(execution.format_batch(index + 1, len(batches), targets))
                returncode = None
                report_file_count = None
                start = perf_counter()
                try:
                    try:
                        result = self._run_subprocess(cmd, working_dir)
                    finally:
                        elapsed = perf_counter() - start
                    returncode = result.returncode
                    if returncode not in METRICS_EXIT_CODES:
                        raise ValueError(
                            f"dart_code_linter failed (exit {returncode}): "
                            f"{(result.stderr or '').strip()[:300]}"
                        )
                    if not report_json.is_file():
                        raise ValueError(f"dart_code_linter did not generate a fresh report.json (exit {returncode})")
                    blank_success = returncode == 0 and report_json.stat().st_size == 0
                    if allow_blank and blank_success:
                        continue  # its JSON reporter writes nothing when there are no records
                    records = load_metrics_records(report_json)
                    if returncode == 3 and not records:
                        raise ValueError("dart_code_linter returned diagnostics without metrics records")
                    report_file_count = len(merge_metrics_records([records], execution.package_root))
                    collected.append(records)
                finally:
                    self.logger.info(execution.format_batch(
                        index + 1, len(batches), targets, elapsed=elapsed,
                        returncode=returncode, report_file_count=report_file_count,
                    ))
            finally:
                if not self.config.get('keep_report', False) and report_dir.exists():
                    try:
                        shutil.rmtree(report_dir)
                    except OSError as cleanup_error:
                        self.logger.warning(f"Warning: Could not delete report directory {report_dir}: {cleanup_error}")
        return collected

    def _parse_metrics_json(self, report_path: Path,
                            selected_files: set[Path] | None = None) -> list[Violation]:
        """Parse validated metrics, filtering records before baseline observation."""
        package_root = (self.project_root or self.base_path or report_path.parent).resolve()
        records = merge_metrics_records([load_metrics_records(report_path)], package_root)
        return self._records_to_violations(records, package_root, selected_files)

    def _records_to_violations(self, records, package_root: Path,
                               selected_files: set[Path] | None) -> list[Violation]:
        violations = []
        thresholds = self.config.get('metrics', {})
        for record in records:
            file_path = canonical_report_path(record.path, package_root)
            if selected_files is not None and file_path not in selected_files:
                continue
            metrics_sources = [
                (record.file_metrics, 'file'),
                *((metrics, f'class {name}') for name, metrics in record.classes),
                *((metrics, f'function {name}') for name, metrics in record.functions),
            ]
            for metrics, context in metrics_sources:
                for metric in metrics:
                    metric_data = {'metricsId': metric.metric_id, 'value': metric.value}
                    if violation := self._check_metric_threshold(
                        str(file_path), metric_data, thresholds, context
                    ):
                        violations.append(violation)
        return violations

    INVERSE_METRICS: ClassVar[set[str]] = {'maintainability-index', 'weight-of-class'}

    def _check_metric_threshold(self, file_path: str, metric: dict[str, Any],
                                 thresholds: dict[str, dict[str, int]], context: str = '') -> Violation | None:
        """Check if metric exceeds thresholds, return Violation or None."""
        metric_id = metric.get('metricsId', 'unknown')
        value = metric.get('value', 0)
        try:
            value = float(value)
        except (ValueError, TypeError):
            value = 0

        if metric_id not in thresholds:
            return None

        applicable = [e for e in self.config.get('exceptions', [])
                      if e.get('metric') in (None, metric_id)]  # no metric key => applies to all metrics
        # Exceptions may also be nested under metrics.<metric>.exceptions, where the
        # metric scope is implied by the placement.
        applicable += thresholds[metric_id].get('exceptions', [])
        tc = {**thresholds[metric_id], 'exceptions': applicable}
        workspace_path = self._workspace_relative(file_path)
        threshold_path = Path(file_path)
        if workspace_path:
            threshold_root = self.base_path or self._package_root
            if threshold_root is not None:
                threshold_path = threshold_root / workspace_path
        eff = self._get_threshold_for_file(threshold_path, tc, metric_id)
        if metric_id not in self.INVERSE_METRICS:
            function = context.removeprefix("function ") if context.startswith("function ") else None
            self._track_exception_growth(threshold_path, tc, metric_id, value, function=function)
        err_th, warn_th = eff.get('error'), eff.get('warning')
        if err_th == 0 and warn_th == 0:
            return None

        is_inverse = metric_id in self.INVERSE_METRICS
        compare = (lambda v, t: v <= t) if is_inverse else (lambda v, t: v >= t)

        severity, threshold_value = None, None
        if err_th is not None and compare(value, err_th):
            severity, threshold_value = Severity.ERROR, err_th
        elif warn_th is not None and compare(value, warn_th):
            severity, threshold_value = Severity.WARNING, warn_th

        if severity is None:
            return None

        try:
            rel_path = workspace_path or self._get_relative_path(Path(file_path))
        except Exception:
            rel_path = file_path

        op = "<=" if is_inverse else ">="
        ctx = f" in {context}" if context else ""
        return Violation(file_path=rel_path, rule_name='dart_code_linter', severity=severity,
                         message=f"{metric_id} = {value} {op} {threshold_value} (threshold){ctx}")
