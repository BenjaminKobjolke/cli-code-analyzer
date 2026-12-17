"""Intelephense analyze rule for PHP code analysis using LSP."""

import csv
import fnmatch
import inspect
from pathlib import Path

from models import RuleResult, Severity, Violation
from rules.php_cs_fixer_analyze import GENERATED_FIXER_CONFIG
from rules.project_wide_rule import ProjectWideRule


def resolve_include_paths(base_path: Path, configured: object) -> list[str]:
    """Resolve configured Intelephense symbol-index paths relative to the analysis root."""
    if configured is None:
        return []
    if not isinstance(configured, list):
        raise ValueError("intelephense_analyze.include_paths must be a list of directory paths")

    resolved = []
    for entry in configured:
        if not isinstance(entry, str) or not entry.strip():
            raise ValueError(
                f"intelephense_analyze.include_paths entry {entry!r} must be a non-empty string"
            )
        path = Path(entry)
        if not path.is_absolute():
            path = base_path / path
        if not path.is_dir():
            raise ValueError(
                f"intelephense_analyze.include_paths directory does not exist: {entry!r}"
            )
        resolved.append(str(path.resolve()))
    return resolved


class IntelephenseAnalyzeRule(ProjectWideRule):
    """Rule to analyze PHP code using Intelephense LSP."""

    rule_name = 'intelephense_analyze'

    def _map_severity(self, intelephense_severity: str) -> Severity:
        """Map Intelephense severity to cli-code-analyzer Severity.

        Args:
            intelephense_severity: Severity from Intelephense ("error", "warning", "info", "hint")

        Returns:
            Mapped Severity enum value.
        """
        severity_map = {
            "error": Severity.ERROR,
            "warning": Severity.WARNING,
            "info": Severity.INFO,
            "hint": Severity.INFO,  # Map hint to INFO
        }
        return severity_map.get(intelephense_severity.lower(), Severity.WARNING)

    def _run(self, _file_path: Path) -> RuleResult:
        self.logger.info("\nRunning Intelephense check...")

        try:
            from intelephense_watcher.api import get_diagnostics
        except ImportError as e:
            self.logger.error(f"Error: Could not import intelephense_watcher: {e}")
            self.logger.error("Please run: pip install -r requirements.txt")
            return self._failed(f"could not import intelephense_watcher: {e}")

        return self._run_intelephense_check(get_diagnostics)

    def _run_intelephense_check(self, get_diagnostics_func) -> RuleResult:
        """Execute Intelephense check and parse results.

        Args:
            get_diagnostics_func: The get_diagnostics function from intelephense_watcher.api

        Returns:
            List of Violation objects.
        """
        # Get configuration
        min_severity = self.config.get("min_severity", "warning")
        timeout = self.config.get("timeout", 5.0)
        ignore_unused_underscore = self.config.get("ignore_unused_underscore", True)
        exclude_patterns = self.config.get("exclude_patterns", ["vendor/**", "node_modules/**"])

        try:
            try:
                include_paths = resolve_include_paths(
                    self.base_path, self.config.get("include_paths")
                )
            except ValueError as error:
                self.logger.error(str(error))
                return self._failed(str(error))

            if self.filter_files is not None:
                scoped_paths = self._filtered_paths(
                    ('.php',),
                    exclude=lambda path: any(
                        fnmatch.fnmatch(path.relative_to(self.base_path).as_posix(), pattern)
                        for pattern in exclude_patterns
                    ),
                )
                if not scoped_paths:
                    self.logger.info(
                        "Skipping Intelephense: no changed PHP files outside exclude_patterns"
                    )
                    return self._ok([])

            kwargs = {
                "project_path": str(self.base_path),
                "min_severity": min_severity,
                "ignore_unused_underscore": ignore_unused_underscore,
                "ignore_patterns": exclude_patterns,
                "timeout": timeout,
            }
            if include_paths:
                parameters = inspect.signature(get_diagnostics_func).parameters.values()
                accepts_paths = any(
                    parameter.name == "include_paths"
                    or parameter.kind == inspect.Parameter.VAR_KEYWORD
                    for parameter in parameters
                )
                if not accepts_paths:
                    return self._failed(
                        "Intelephense helper does not support include_paths; upgrade with "
                        "pip install --upgrade --force-reinstall -r requirements.txt"
                    )
                kwargs["include_paths"] = include_paths
            return self._report_diagnostics(get_diagnostics_func(**kwargs))

        except RuntimeError as e:
            self.logger.error(f"Error: {e}")
            return self._failed(f"error running Intelephense check: {e}")
        except Exception as e:
            self.logger.error(f"Error running Intelephense check: {e}")
            return self._failed(f"error running Intelephense check: {e}")

    def _report_diagnostics(self, diagnostics: list) -> RuleResult:
        """Turn the in-scope diagnostics into violations and the CSV report."""
        # Included dependency folders must never reach the reports.
        diagnostics = [
            diag
            for diag in diagnostics
            if not Path(diag.file_path).is_absolute()
            and not diag.file_path.replace("\\", "/").startswith("../")
        ]
        # This generated file references PHP-CS-Fixer classes available only to the analyzer.
        diagnostics = [
            diag for diag in diagnostics if Path(diag.file_path).name != GENERATED_FIXER_CONFIG
        ]
        if self.filter_files is not None:
            diagnostics = [
                diag
                for diag in diagnostics
                if diag.file_path.replace('\\', '/') in self.filter_files
            ]

        violations = []
        for diag in diagnostics:
            severity = self._map_severity(diag.severity)
            message = f"{diag.message} at line {diag.line}:{diag.column}"

            violation = Violation(
                file_path=diag.file_path,
                rule_name="intelephense_analyze",
                severity=severity,
                message=message,
            )
            violations.append(violation)

        violations = self._filter_violations_by_log_level(violations)

        if self.max_errors and len(violations) > self.max_errors:
            violations = violations[: self.max_errors]

        if violations:
            self.logger.info(f"Intelephense found {len(violations)} issue(s)")
        else:
            self.logger.info("Intelephense: No issues found")

        if self.output_folder and violations:
            output_file = self.output_folder / "intelephense_analyze.csv"
            self._write_csv_output(output_file, diagnostics)

        return self._ok(violations)

    def _write_csv_output(self, output_file: Path, diagnostics: list) -> bool:
        """Write Intelephense results to CSV file.

        Args:
            output_file: Path to output CSV file.
            diagnostics: List of Diagnostic objects from intelephense_watcher.

        Returns:
            True if CSV was written successfully, False otherwise.
        """
        if not diagnostics:
            return False

        try:
            # Apply max_errors limit
            limited_diagnostics = diagnostics
            if self.max_errors and len(limited_diagnostics) > self.max_errors:
                limited_diagnostics = limited_diagnostics[: self.max_errors]

            with open(output_file, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["file", "line", "column", "severity", "message"])

                for diag in limited_diagnostics:
                    writer.writerow(
                        [diag.file_path, diag.line, diag.column, diag.severity, diag.message]
                    )

            self.logger.info(f"Intelephense report saved to: {output_file}")
            return True

        except Exception as e:
            self.logger.error(f"Error writing Intelephense CSV file: {e}")
            return False
